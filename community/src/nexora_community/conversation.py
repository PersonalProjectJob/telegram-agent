"""Notification & reply-thread capture helpers for Nexora Community."""

from __future__ import annotations

import re
import string
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import UUID

from playwright.sync_api import TimeoutError as PlaywrightTimeout

from . import runner as prod

API_HOST = "api.nexoratouch.com"
API_BASE = "/api/v1/community"
NOTIFICATION_TYPES = ("CommunityCommentReplied", "CommunityPostCommented")


def read_response(response, path: str) -> bool:
    url = urlsplit(response.url)
    return (
        response.request.method == "GET"
        and url.hostname == API_HOST
        and url.path.casefold() == path.casefold()
        and response.ok
    )


def is_post_comments_response(response) -> bool:
    path = urlsplit(response.url).path
    return bool(re.fullmatch(f"{API_BASE}/posts/[0-9a-f-]+/comments", path, re.I)) and read_response(response, path)


def uuid_text(value) -> str | None:
    try:
        return str(UUID(value))
    except (TypeError, ValueError, AttributeError):
        return None


DIGITS = string.digits + string.ascii_uppercase + string.ascii_lowercase


def post_path(post_id: str) -> str:
    """Nexora's page of a post: its UUID as 22 digits in base 62. The API still takes the UUID."""
    number, short = UUID(post_id).int, ""
    for _ in range(22):
        number, digit = divmod(number, 62)
        short = DIGITS[digit] + short
    return "/p/" + short


def linked_post(href) -> str | None:
    short = re.fullmatch(r"/p/([0-9A-Za-z]{22})", href or "")
    number = 0
    for digit in short[1] if short else "":
        number = number * 62 + DIGITS.index(digit)
    return str(UUID(int=number)) if short and number < 1 << 128 else None


def notification_target(item: dict) -> dict | None:
    if item.get("type") not in NOTIFICATION_TYPES:
        return None
    url = urlsplit(item.get("actionUrl") or "")
    pieces = url.path.strip("/").split("/")
    if url.netloc or url.scheme or len(pieces) != 3 or pieces[:2] != ["community", "posts"]:
        return None
    query = parse_qs(url.query)
    post_id = uuid_text(pieces[2])
    comment_id = uuid_text(query.get("comment", [None])[0])
    thread_id = uuid_text(query.get("thread", [comment_id])[0])
    if post_id and comment_id and thread_id:
        return dict(post_id=post_id, comment_id=comment_id, thread_id=thread_id)
    return None


def reply_key(account: dict, target: dict) -> str:
    return f"{account['dna']}:{target['comment_id']}"


def notifications(page, account: dict, verify_feed) -> list[dict]:
    observed = []
    path = "/api/v1/notifications"

    def remember(response):
        if read_response(response, path):
            observed.append(response)

    page.on("response", remember)
    try:
        with page.expect_response(lambda response: read_response(response, path), timeout=12000) as received:
            page.goto(prod.ORIGIN + prod.account_route(account), wait_until="domcontentloaded", timeout=15000)
            verify_feed(page, account)
            if not observed:
                page.get_by_role("button", name=re.compile(r"^Notifications\b")).first.click(timeout=5000)
        data = received.value.json()
        return data["items"]
    finally:
        page.remove_listener("response", remember)


def comment_node(article, comment_id: str):
    if not comment_id or uuid_text(comment_id) != comment_id:
        raise ValueError("invalid_comment_id")
    return article.locator(f'[data-comment-id="{comment_id}"]')


def comment_text(node) -> str:
    return node.locator("p").nth(1).evaluate(
        "(p) => [...p.childNodes].filter(n => n.nodeName !== 'BUTTON').map(n => n.textContent).join('').trim()"
    )


def comment_author(node) -> str:
    return node.locator("p").first.inner_text(timeout=3500).strip().splitlines()[0]


def open_thread(page, account: dict, target: dict):
    post_id, comment_id, thread_id = (target[key] for key in ("post_id", "comment_id", "thread_id"))
    if any(uuid_text(value) != value for value in (post_id, comment_id, thread_id)):
        raise ValueError("invalid_reply_target")
    path = post_path(post_id)
    url = prod.ORIGIN + path + "?" + urlencode({"comment": comment_id, "thread": thread_id})
    api_path = f"{API_BASE}/comments/{thread_id}/replies"
    with page.expect_response(lambda response: read_response(response, api_path), timeout=12500) as received:
        page.goto(url, wait_until="domcontentloaded", timeout=15000)
        if urlsplit(page.url).path != path:
            raise RuntimeError("thread_route_unavailable")
        article = page.get_by_role("article").first
        article.wait_for(timeout=8500)
        parent = comment_node(article, comment_id)
    payload = received.value.json()
    items = payload["items"]
    if payload.get("nextCursor"):
        root = comment_node(article, thread_id).locator("xpath=ancestor::li[1]")
        for _ in range(3):
            more = root.get_by_role("button", name=re.compile(r"(?:load|show) more replies", re.I))
            with page.expect_response(lambda response: read_response(response, api_path), timeout=6500) as received:
                more.click(timeout=5500)
            payload = received.value.json()
            items.extend(payload["items"])
            if not payload.get("nextCursor"):
                break
        if payload.get("nextCursor"):
            raise RuntimeError("reply_history_incomplete")
    parent.wait_for(timeout=9000)
    return article, parent, items


def replies_from_owner(items: list[dict], comment_id: str) -> list[dict]:
    return [
        item for item in items if item.get("isOwner") is True and uuid_text(item.get("parentCommentId")) == comment_id
    ]


def parent_binding(parent) -> str:
    return prod.fingerprint({"author": comment_author(parent), "text": comment_text(parent)})


def capture_reply(
    account: dict,
    browser,
    storage,
    verify_feed,
    handled: dict,
    known_authors: set[str],
    allowed_target=None,
    record_answered=None,
) -> dict | None:
    with prod.session_context(browser, storage) as context:
        page = context.new_page()
        items = notifications(page, account, verify_feed)
        ordered = sorted(items, key=lambda n: n.get("type") != "CommunityCommentReplied")
        candidates = []
        seen = set()
        for item in ordered:
            target = notification_target(item)
            if not target:
                continue
            key = reply_key(account, target)
            if key in handled or key in seen or (allowed_target and not allowed_target(None, target["post_id"])):
                continue
            seen.add(key)
            title = item.get("title") or ""
            actor = title.split(" replied to your comment")[0].split(" commented on your post")[0]
            if actor.casefold() in known_authors:
                continue
            candidates.append(target)
        for target in candidates[:3]:
            try:
                article, parent, replies = open_thread(page, account, target)
            except PlaywrightTimeout:
                continue
            author = comment_author(parent)
            if author.casefold() in known_authors:
                continue
            if replies_from_owner(replies, target["comment_id"]):
                if record_answered:
                    record_answered(target)
                continue
            headings = article.get_by_role("heading", level=3).all_text_contents()
            title = headings[0] if headings else f"Bài Community {target['post_id'][:8]}"
            if allowed_target and not allowed_target(title, target["post_id"]):
                continue
            body = article.locator("p").all_text_contents()[:8]
            root = comment_node(article, target["thread_id"])
            return dict(
                reply=target,
                binding=parent_binding(parent),
                target=dict(title=title, author=article.locator("p").first.inner_text(timeout=3500), post_id=target["post_id"]),
                context=dict(
                    post_body=" ".join(body)[:1400],
                    author=author,
                    comment=comment_text(parent)[:1200],
                    replies=[item["content"][:400] for item in replies if isinstance(item.get("content"), str)],
                    thread_opening=comment_text(root)[:700] if root.count() else "",
                ),
            )
    return None
