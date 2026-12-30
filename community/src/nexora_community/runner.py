"""Playwright browser helpers and the Nexora sign-in command of Nexora Community."""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import threading
from contextlib import contextmanager
from zoneinfo import ZoneInfo

from playwright.sync_api import Error as PlaywrightError, sync_playwright

from . import guard as guard_mod, paths

BASE = paths.prod_dir()
TZ = ZoneInfo("Asia/Ho_Chi_Minh")
ORIGIN = "https://nexoratouch.com"
ROSTER = paths.roster_path()
SESSIONS = paths.sessions_dir()
os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(paths.browsers_dir())
os.umask(0o077)
GUARD_LOCK = threading.Lock()
SESSION_EXPIRED = "Phiên đăng nhập đã hết hạn, cần đăng nhập lại"


class SessionExpired(RuntimeError):
    def __init__(self, reason: str = SESSION_EXPIRED) -> None:
        super().__init__(reason)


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


def save(path, data) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def fingerprint(data) -> str:
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    return hashlib.sha256(payload).hexdigest()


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
        context.on("page", close_promo)
        try:
            yield context
        finally:
            keep_session(context, profile, before)


def close_promo(page) -> None:
    """Nexora covers the page with a Lucky Wheel offer: answer "Later" whenever it blocks an action, never spin."""
    page.add_locator_handler(
        page.get_by_role("dialog").filter(has_text="Lucky Wheel"),
        lambda offer: offer.get_by_role("button", name="Later", exact=True).click(timeout=4000))


def verify_identity(page, account: dict) -> None:
    """The sidebar names the signed-in profile, for Business and Personal alike."""
    shown = page.get_by_role("complementary").first.locator("strong").first.text_content(timeout=5000)
    names = [account["display_name"], account.get("full_name"), *account.get("former_display_names", [])]
    if (shown or "").strip().casefold() not in {name.casefold() for name in names if name}:
        raise RuntimeError("unexpected_identity")


def feed(page, account: dict):
    nav = page.get_by_role("navigation", name="Community sections")
    button = nav.get_by_role("button", name="Feed", exact=True)
    sign_in = page.get_by_role("button", name="Sign in with password", exact=True)
    button.or_(sign_in).first.wait_for(timeout=9000)
    if sign_in.is_visible():
        raise SessionExpired()
    button.click(timeout=9000)
    page.get_by_role("button", name="Recent posts", exact=True).wait_for(timeout=10000)
    verify_identity(page, account)
    region = page.get_by_role("region", name="Feed", exact=True)
    region.get_by_role("article").first.wait_for(timeout=10000)
    return region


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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--login", metavar="ACCOUNT", required=True)
    parser.add_argument("--remember", action="store_true", help="keep the password for the next expiry")
    opts = parser.parse_args(argv)
    from . import signin

    BASE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (BASE / "runner.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            emit("login_failed", code="busy", reason=signin.REASONS["busy"])
            return 1
        roster = {a["email"].split("@")[0]: a for a in json.loads(ROSTER.read_text(encoding="utf-8"))["accounts"]}
        return signin.run(roster[opts.login], opts.remember)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        emit("failed", error=type(exc).__name__)
        raise SystemExit(1) from None
