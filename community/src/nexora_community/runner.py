"""Playwright browser helpers and pilot runner for Nexora Community PROD."""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import signal
import sys
import threading
import time
from contextlib import contextmanager
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as PlaywrightError, sync_playwright

from . import guard as guard_mod, paths

BASE = paths.prod_dir()
TZ = ZoneInfo("Asia/Ho_Chi_Minh")
ORIGIN = "https://nexoratouch.com"
ROSTER = paths.roster_path()
SESSIONS = paths.sessions_dir()
JOURNAL = BASE / "state.json"
DRAFTS = BASE / "drafts.json"
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(paths.browsers_dir())
os.umask(0o077)
GUARD_LOCK = threading.Lock()
SESSION_EXPIRED = "Phiên đăng nhập đã hết hạn, cần đăng nhập lại"


class SessionExpired(RuntimeError):
    def __init__(self) -> None:
        super().__init__(SESSION_EXPIRED)


def now() -> dt.datetime:
    return dt.datetime.now(TZ)


def emit(status: str, **fields) -> None:
    print(json.dumps(dict(time=now().isoformat(), status=status, **fields), ensure_ascii=False), flush=True)


def guard(seconds: int) -> str | None:
    with GUARD_LOCK:
        try:
            guard_mod.MAX_SECONDS = seconds
            return guard_mod.busy_reason(now().timestamp())
        except Exception as exc:
            return "source_state_unavailable:" + type(exc).__name__


def watch_source(item: dict) -> None:
    while True:
        time.sleep(1)
        reason = guard(5)
        if reason:
            emit("source_pause", id=item["id"], reason=reason)
            os.kill(os.getpid(), signal.SIGTERM)
            return


def save(path, data) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def fingerprint(data) -> str:
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


def binding(row: dict) -> str:
    return fingerprint({key: row[key] for key in ("id", "account", "title", "author", "anchor", "start", "end")})


def article_snapshot(target, row: dict) -> dict:
    paragraphs = target.locator("p:not(:has(time))").all_text_contents()
    body = " ".join(" ".join(paragraph.split()) for paragraph in paragraphs).strip()
    return {"title": row["title"], "author": row["author"], "body": body[:3500]}


def auth_tokens(state: dict) -> str | None:
    for origin in state.get("origins", []):
        if origin.get("origin") == ORIGIN:
            for item in origin.get("localStorage", []):
                if item["name"].endswith("nexora_auth_tokens") and "refreshToken" in item["value"]:
                    return item["value"]
    return None


def keep_session(context, profile, before: str | None) -> None:
    """Save tokens the site renewed; the old refresh token stops working."""
    try:
        state = context.storage_state()
    except PlaywrightError:
        return
    tokens = auth_tokens(state)
    # A changed file means someone signed in again meanwhile; theirs is newer.
    if tokens and tokens != before and auth_tokens(read_json(profile)) == before:
        save(profile, state)


@contextmanager
def session_context(browser, profile, **options):
    before = auth_tokens(read_json(profile))
    with browser.new_context(storage_state=str(profile), **options) as context:
        try:
            yield context
        finally:
            keep_session(context, profile, before)


def feed(page, account: dict):
    nav = page.get_by_role("navigation", name="Community sections")
    button = nav.get_by_role("button", name="Feed", exact=True)
    sign_in = page.get_by_role("button", name="Sign in with password", exact=True)
    button.or_(sign_in).first.wait_for(timeout=9000)
    if sign_in.is_visible():
        raise SessionExpired()
    button.click(timeout=9000)
    page.get_by_role("heading", name="Recent posts", exact=True).wait_for(timeout=10000)
    side = page.get_by_role("complementary").first.inner_text(timeout=5000)
    if account["type"] == "Personal" and (account["display_name"] not in side or account["staff_id"] not in side):
        raise RuntimeError("unexpected_identity")
    region = page.get_by_role("region", name="Feed", exact=True)
    region.get_by_role("article").first.wait_for(timeout=10000)
    return region


def login(page, account: dict, password: str, profile) -> None:
    route = account_route(account)
    login_url = ORIGIN + "/login?returnPath=" + route.replace("/", "%2F")
    page.goto(login_url, wait_until="domcontentloaded", timeout=15000)
    page.get_by_role("button", name="Sign in with password", exact=True).click(timeout=8000)
    page.get_by_role("textbox", name="Email", exact=True).fill(account["email"])
    page.locator("input[type=password]").fill(password)
    page.get_by_role("button", name="Log in", exact=True).click(timeout=5000)
    page.wait_for_url(re.compile(r"^https://nexoratouch\.com/" + route.split("/")[1] + r"(?:/|$)"), timeout=23000)
    # Community may show another display name for the same staff record, as in rotation.feed_for.
    feed(page, dict(account, display_name=account["staff_id"]) if account["type"] == "Personal" else account)
    save(profile, page.context.storage_state())


def account_route(account: dict) -> str:
    return "/staff/community" if account["type"] == "Personal" else "/dashboard/community"


def find_post(region, item: dict):
    target = region.get_by_role("article").filter(has=region.page.get_by_role("heading", name=item["title"], exact=True))
    for _ in range(3):
        if target.count() or guard(35):
            break
        more = region.get_by_role("button", name="Show more posts", exact=True)
        if not more.is_visible():
            break
        posts = region.get_by_role("article")
        count = posts.count()
        more.click(timeout=4000)
        posts.nth(count).wait_for(timeout=5000)
    if target.count() != 1:
        return None
    if not target.get_by_text(item["author"], exact=True).count():
        return None
    if item.get("anchor") and item["anchor"] not in target.inner_text(timeout=5000):
        return None
    return target


def open_comments(target) -> None:
    button = target.get_by_role("button", name=re.compile(r"^\d+ comments?$"))
    if button.get_attribute("aria-expanded") != "true":
        button.click(timeout=5000)
    target.get_by_role("textbox", name="Write a comment…").wait_for(timeout=7000)


def own_comment(page, target, text: str, name: str):
    exact = page.get_by_text(text, exact=True)
    return target.get_by_role("listitem").filter(has=exact).filter(has_text=name)


def interact(page, region, item: dict, state: dict, account: dict) -> None:
    key = item["id"]
    target = find_post(region, item)
    if target is None:
        emit("target_unavailable", id=key)
        return
    if state.get(key) != "sending" and fingerprint(article_snapshot(target, item)) != item["fingerprint"]:
        state[key] = "ineligible"
        save(JOURNAL, state)
        emit("draft_stale", id=key)
        return
    comment = item.get("comment")
    if comment and account["type"] != "Personal":
        raise ValueError("business_comment_identity_unverified")
    reaction = target.get_by_role("button", name=re.compile(r"^Like · \d+$"))
    if comment:
        open_comments(target)
        target.get_by_text("Loading…", exact=True).wait_for(state="hidden", timeout=7000)
        observed = own_comment(page, target, comment, account["display_name"]).count() == 1
        if not observed and (
            target.get_by_text(comment, exact=True).count()
            or target.get_by_role("button", name="0 comments", exact=True).count() != 1
        ):
            state[key] = "ineligible"
            save(JOURNAL, state)
            emit("thread_changed", id=key)
            return
    else:
        observed = reaction.get_attribute("aria-pressed") == "true"
    if not observed:
        if state.get(key) == "sending":
            emit("reconciliation_required", id=key)
            return
        reason = guard(40)
        if reason:
            emit("source_busy", id=key, reason=reason)
            return
        if comment:
            target.get_by_role("textbox", name="Write a comment…").fill(comment)
        state[key] = "sending"
        save(JOURNAL, state)
        if comment:
            target.get_by_role("button", name="Post", exact=True).click(timeout=6000)
            own_comment(page, target, comment, account["display_name"]).wait_for(timeout=9000)
        else:
            reaction.click(timeout=6000)
            target.locator('button[title="Remove like"][aria-pressed="true"]').wait_for(timeout=9000)

    page.reload(wait_until="domcontentloaded", timeout=12000)
    target = find_post(feed(page, account), item)
    if target is None:
        emit("reconciliation_required", id=key)
        return
    if comment:
        open_comments(target)
        own_comment(page, target, comment, account["display_name"]).wait_for(timeout=10000)
    else:
        target.locator('button[title="Remove like"][aria-pressed="true"]').wait_for(timeout=8000)
    state[key] = "verified"
    save(JOURNAL, state)
    emit("verified", id=key, identity=account["display_name"], action="comment" if comment else "like", title=item["title"], preexisting=observed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--login", metavar="ACCOUNT")
    mode.add_argument("--inspect", metavar="ACCOUNT")
    opts = parser.parse_args(argv)
    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (BASE / "runner.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        state = read_json(JOURNAL)
        roster = {a["email"].split("@")[0]: a for a in json.loads(ROSTER.read_text(encoding="utf-8"))["accounts"]}
        item = None
        if not (opts.login or opts.inspect):
            queue = json.loads((BASE / "queue.json").read_text(encoding="utf-8"))
            instant = now()
            item = next(
                (
                    row
                    for row in queue
                    if dt.datetime.fromisoformat(row["start"]) <= instant < dt.datetime.fromisoformat(row["end"])
                    and state.get(row["id"]) not in {"verified", "ineligible"}
                ),
                None,
            )
            if item is None:
                return 0
        if item is not None:
            draft = read_json(DRAFTS).get(item["id"], {})
            if draft.get("binding") != binding(item) or not draft.get("action"):
                emit("draft_pending", id=item["id"], error=draft.get("error"))
                return 0
            action = draft["action"]
            if action == "skip":
                state[item["id"]] = "ineligible"
                save(JOURNAL, state)
                emit("draft_skipped", id=item["id"])
                return 0
            if action not in {"like", "reply", "ask"} or bool(draft["text"]) != (action in {"reply", "ask"}):
                raise ValueError("invalid_queued_action")
            item = dict(item, fingerprint=draft["fingerprint"], comment=draft["text"])
        account_key = opts.login or opts.inspect or item["account"]
        account = roster[account_key]
        SESSIONS.mkdir(exist_ok=True, mode=0o700)
        profile = SESSIONS / (account_key + ".json")
        if not opts.login and not profile.is_file():
            emit("session_missing", identity=account["display_name"])
            return 0
        reason = guard(70)
        if reason:
            emit("source_busy", reason=reason)
            return 0
        if item is not None:
            threading.Thread(target=watch_source, args=(item,), daemon=True).start()
        with sync_playwright() as play:
            browser = play.chromium.launch(headless=True, timeout=10000)
            if opts.login:
                login(browser.new_context().new_page(), account, json.load(sys.stdin)["password"], profile)
                emit("session_verified", identity=account["display_name"], account_type=account["type"])
                return 0
            with session_context(browser, profile) as context:
                page = context.new_page()
                page.goto(ORIGIN + account_route(account), wait_until="domcontentloaded", timeout=15000)
                region = feed(page, account)
                if opts.inspect:
                    print(
                        json.dumps(
                            region.get_by_role("article").evaluate_all(
                                "(posts) => posts.slice(0,24).map(p=>({title:p.querySelector('h3')?.innerText,author:p.querySelector('p')?.innerText,excerpt:p.innerText.slice(0,550)}))"
                            ),
                            ensure_ascii=False,
                        ),
                        flush=True,
                    )
                    return 0
                interact(page, region, item, state, account)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        emit("failed", error=type(exc).__name__)
        raise SystemExit(1) from None
