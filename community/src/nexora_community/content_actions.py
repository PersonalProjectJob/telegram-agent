"""One guarded UI action on a previously verified Community publication."""

from __future__ import annotations

import json
import re
from uuid import UUID


class ContentActionError(RuntimeError):
    """Safe to record in the queue. Never retry an uncertain write automatically."""


class ContentDeferred(RuntimeError):
    """Source paused before any mutation was sent."""


def _id(value):
    try:
        if isinstance(value, str) and str(UUID(value)) == value:
            return value
    except ValueError:
        pass
    raise ContentActionError("invalid_content_id")


def _validate(draft, content_id, operation, text):
    _id(content_id)
    action = draft["action"]
    if action not in ("post", "comment", "reply") or operation not in ("edit", "withdraw"):
        raise ContentActionError("unsupported_content_action")
    if not isinstance(draft["text"], str) or not draft["text"].strip():
        raise ContentActionError("missing_original_text")
    if operation == "withdraw" and text != "":
        raise ContentActionError("invalid_withdraw_text")
    if operation == "edit" and (not isinstance(text, str) or not text or text.strip() != text
                                or text == draft["text"] or len(text) > (950 if action == "post" else 240)):
        raise ContentActionError("invalid_edit_text")
    if action == "post":
        if operation == "edit" and len(text) < 5:
            raise ContentActionError("invalid_edit_text")
        if not isinstance(draft["title"], str) or not draft["title"].strip():
            raise ContentActionError("missing_original_title")
        return content_id
    post_id = _id(draft["target"]["post_id"])
    if content_id == post_id:
        raise ContentActionError("invalid_comment_id")
    if action == "reply":
        reply = draft["reply"]
        if reply["post_id"] != post_id or content_id in (_id(reply["thread_id"]), _id(reply["comment_id"])):
            raise ContentActionError("invalid_reply_target")
    return post_id


def _read(page, endpoint, trigger):
    def matches(response):
        return (response.request.method == "GET" and response.ok
                and response.url.partition("?")[0] == endpoint)

    with page.expect_response(matches, timeout=15000) as received:
        trigger()
    return received.value.json()


def _find_comment(page, region, endpoint, payload, wanted, label):
    for index in range(4):
        matches = [item for item in payload["items"] if item["id"] == wanted]
        if len(matches) == 1:
            return matches[0]
        if matches or not payload.get("nextCursor") or index == 3:
            break
        more = region.get_by_role("button", name=label, exact=True)
        payload = _read(page, endpoint, more.click)
    raise ContentActionError("comment_unavailable")


def _open(page, rotation, account, base, post_id, draft, content_id):
    is_post = draft["action"] == "post"
    path = rotation.conversation.post_path(post_id)
    endpoint = f"{base}/posts/{post_id}" + ("" if is_post else "/comments")
    data = _read(page, endpoint, lambda: page.goto(
        rotation.prod.ORIGIN + path, wait_until="domcontentloaded", timeout=15000))
    region = rotation.publish_region(page, account, post_id)
    article = rotation.find_social_post(region, {"post_id": post_id})
    if article is None:
        raise ContentActionError("post_unavailable")
    if is_post:
        return article, data
    reply = draft.get("reply") if draft["action"] == "reply" else None
    root_id = reply["thread_id"] if reply else content_id
    item = _find_comment(page, article, endpoint, data, root_id, "Show more comments")
    if reply:
        root = rotation.conversation.comment_node(article, root_id).locator("xpath=ancestor::li[1]")
        show = root.get_by_role("button", name=re.compile(r"^View [\d,]+ repl(?:y|ies)$"))
        endpoint = f"{base}/comments/{root_id}/replies"
        replies = _read(page, endpoint, show.click)
        item = _find_comment(page, root, endpoint, replies, content_id, "Show more replies")
    node = rotation.conversation.comment_node(article, content_id)
    node.wait_for()
    return node, item


def _check_owner(item, draft, content_id, authors, operation="edit"):
    general = draft["action"] == "post" and item.get("postType") == "General"  # its title is the first line
    if (item.get("id") != content_id or item.get("isOwner") is not True
            or not authors.fullmatch(item.get("authorDisplayName") or "")
            or item.get("content") != (f"{draft['title']}\n\n{draft['text']}" if general else draft["text"])):
        raise ContentActionError("owner_or_content_changed")
    if draft["action"] == "post" and operation == "withdraw":  # the whole post goes, with its pictures
        if item.get("page") or not general and (item.get("postType") != "Tip" or item.get("title") != draft["title"]):
            raise ContentActionError("unsupported_or_changed_post")
    elif draft["action"] == "post":
        if (item.get("postType") != "Tip" or item.get("title") != draft["title"]
                or not item.get("topicCode") or item.get("images") or item.get("video") or item.get("page")):
            raise ContentActionError("unsupported_or_changed_post")
    else:
        parent = draft["reply"]["comment_id"] if draft["action"] == "reply" else None
        if item.get("parentCommentId") != parent or item.get("attachmentUrl") or item.get("isHidden"):
            raise ContentActionError("unsupported_or_changed_comment")


def _prepare(page, node, item, is_post, operation, text):
    if is_post:
        node.get_by_role("button", name="More actions", exact=True).click()
    role = "menuitem" if is_post else "button"
    edit = node.get_by_role(role, name="Edit", exact=True)
    # A post owner can delete other people's comments. Only their author can edit.
    edit.wait_for()
    if operation == "withdraw":
        node.get_by_role(role, name="Delete", exact=True).click()
        title = "Delete post" if is_post else "Delete comment"
        label = re.compile(f"^{title}$", re.I)
        confirm = page.locator("h4").filter(has_text=label)
        return confirm.locator("xpath=..").get_by_role("button", name=label)
    edit.click()
    if is_post:
        node = page.get_by_role("dialog", name="Edit post", exact=True)
        if node.locator("#feed-form-title").input_value() != item["title"]:
            raise ContentActionError("post_title_changed")
        editor = node.locator("#feed-form-content")
    else:
        editor = node.get_by_role("textbox", name="Edit your comment", exact=True)
    if editor.input_value() != item["content"]:
        raise ContentActionError("editor_content_changed")
    editor.fill(text)
    return node.get_by_role("button", name="Save", exact=True)


class _WriteGuard:
    """Block writes throughout navigation, then allow one exact save or deletion."""

    def __init__(self):
        self.expected = None
        self.sent = None

    def arm(self, base, item, is_post, operation, text):
        collection = base + ("/posts" if is_post else "/comments")
        target = f"{collection}/{item['id']}"
        if operation == "withdraw":
            self.expected = ("DELETE", target, None)
            return
        check = dict(content=text)
        body = dict(content=text, acknowledgedContentHash=None)
        if is_post:
            check.update(postType="Tip", title=item["title"], marketplaceInfo=None, hasMedia=False)
            body.update(title=item["title"], topicCode=item["topicCode"], serviceCode=None,
                        imageUrls=[], imageRightsConfirmed=False, videoId=None,
                        marketplaceInfo=None, visibility=None, commerceAction=None)
        else:
            body.update(attachmentType=None, attachmentUrl=None)
        self.expected = ("POST", collection + "/precheck", check)
        self.save = ("PUT", target, body)

    def __call__(self, route):
        request = route.request
        if request.method in ("GET", "HEAD", "OPTIONS"):
            route.continue_()
            return
        if self.expected is None or self.expected[:2] != (request.method, request.url):
            route.abort()
            return
        try:
            body = json.loads(request.post_data) if request.post_data else None
        except ValueError:
            route.abort()
            return
        if self.expected[2] != body or (request.method == "DELETE" and request.post_data):
            route.abort()
            return
        self.expected = None
        if request.method != "POST":
            self.sent = request
        # A redirect must never replay the mutation against another endpoint.
        try:
            response = route.fetch(max_redirects=0, timeout=12000)
            if 300 <= response.status < 400:
                route.abort()
                return
            if request.method == "POST" and response.ok and response.json().get("verdict") == "Ok":
                self.expected = self.save
        except Exception:
            # A lost response consumes this attempt, even if the browser retries.
            route.abort()
            return
        route.fulfill(response=response)


def apply_content_action(account, draft, content_id, operation, text) -> None:
    guard = _WriteGuard()
    from . import rotation
    try:
        post_id = _validate(draft, content_id, operation, text)

        base = f"https://{rotation.conversation.API_HOST}{rotation.conversation.API_BASE}"
        is_post = draft["action"] == "post"
        with rotation.chromium() as browser, rotation.prod.session_context(
                browser, rotation.session(account), service_workers="block") as context:
            page = context.new_page()
            page.set_default_timeout(6500)
            page.route("**/*", lambda route: guard(route))
            node, item = _open(page, rotation, account, base, post_id, draft, content_id)
            _check_owner(item, draft, content_id, rotation.name_pattern(rotation.authors(account)), operation)
            submit = _prepare(page, node, item, is_post, operation, text)
            rotation.guard(10)
            guard.arm(base, item, is_post, operation, text)
            with page.expect_response(lambda response: response.request is guard.sent, timeout=26000) as received:
                submit.click()
            response = received.value
            if not response.ok:
                raise ContentActionError(f"nexora_write_http_{response.status}")
            if response.finished():
                raise ContentActionError("nexora_write_response_incomplete")
    except ContentActionError:
        raise
    except rotation.SourcePause:
        if guard.sent is None:
            raise ContentDeferred() from None
        raise ContentActionError("content_write_unconfirmed") from None
    except Exception:
        # Browser errors can include page contents, URLs, and local session paths.
        reason = "content_write_unconfirmed" if guard.sent is not None else "content_action_unavailable"
        raise ContentActionError(reason) from None
