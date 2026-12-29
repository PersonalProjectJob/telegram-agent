"""Sign a persona in to Nexora with its password, and again by itself when the login expires.

Each password is a 0600 file of its own under credentials/, bound to the email it was entered for. It is written
only after the site took it, and it goes to the sign-in form alone: never to an event, a log or an error.
"""

from __future__ import annotations

import json
import re
import sys
import time
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError

from . import runner as prod

STORE = prod.BASE / "credentials"
RETRY_SECONDS = 30 * 60
REASONS = {
    "wrong_password": "Nexora báo sai email hoặc mật khẩu",
    "refused": "Nexora từ chối đăng nhập",
    "extra_step": "Nexora yêu cầu thêm bước xác minh, bot chưa tự làm được",
    "wrong_identity": "Đăng nhập được nhưng hồ sơ không khớp persona",
    "unavailable": "Trang đăng nhập chưa phản hồi đúng, hãy thử lại sau",
    "busy": "Bot đang chạy, hãy thử lại sau vài phút",
    "source_busy": "Source Mirror đang chạy, hãy thử lại sau vài phút",
}
# Trying these again by itself would fail the same way, and could lock the account.
FINAL = {"wrong_password", "refused", "extra_step", "wrong_identity"}


class LoginFailed(RuntimeError):
    def __init__(self, code: str, detail: str = "") -> None:
        self.code = code
        super().__init__(REASONS[code] + (f" ({detail})" if detail else ""))


def _path(account: dict):
    key = account["email"].split("@", 1)[0]
    if not re.fullmatch(r"[\w.+-]+", key):
        raise ValueError("invalid_account_key")
    return STORE / (key + ".json")


def saved(account: dict) -> dict | None:
    try:
        row = prod.read_json(_path(account))
    except (OSError, ValueError):
        return None
    return row if row.get("email") == account["email"] and row.get("password") else None


def remember(account: dict, password: str, **marks) -> None:
    STORE.mkdir(mode=0o700, exist_ok=True)
    prod.save(_path(account), dict(email=account["email"], password=password, **marks))


def _refusal(response) -> LoginFailed:
    try:
        code = str(response.json()["errorDetail"][0]["errorCode"])
    except (PlaywrightError, ValueError, KeyError, IndexError, TypeError):
        code = ""
    if "INVALID_USERNAME_OR_PASSWORD" in code:
        return LoginFailed("wrong_password")
    if response.status == 429 or response.status >= 500:
        return LoginFailed("unavailable", f"HTTP {response.status}")
    return LoginFailed("refused", code if re.fullmatch(r"[A-Z_]{3,60}", code) else f"HTTP {response.status}")


def login(page, account: dict, password: str, profile, verify) -> None:
    """Replaces the saved session only after `verify` has seen the right persona."""
    route = prod.account_route(account)
    try:
        page.goto(prod.ORIGIN + "/login?returnPath=" + route.replace("/", "%2F"),
                  wait_until="domcontentloaded", timeout=15000)
        page.get_by_role("button", name="Sign in with password", exact=True).click(timeout=9000)
        page.get_by_role("textbox", name="Email", exact=True).fill(account["email"], timeout=5000)
        page.locator("input[type=password]").fill(password, timeout=5000)
        with page.expect_response(
                lambda r: r.request.method == "POST" and urlsplit(r.url).path.endswith("/authentication/signin"),
                timeout=15000) as received:
            page.get_by_role("button", name="Log in", exact=True).click(timeout=5000)
        if not received.value.ok:
            raise _refusal(received.value)
        for _ in range(20):
            if prod.auth_tokens(page.context.storage_state()):
                break
            page.wait_for_timeout(500)
        else:
            raise LoginFailed("extra_step")
        page.goto(prod.ORIGIN + route, wait_until="domcontentloaded", timeout=15000)
        verify(page, account)
        state = page.context.storage_state()
    except LoginFailed:
        raise
    except prod.SessionExpired:
        raise LoginFailed("extra_step") from None
    except PlaywrightError:  # its text may quote what was typed
        raise LoginFailed("unavailable") from None
    except RuntimeError as error:
        if str(error) in {"unexpected_identity", "unexpected_business_identity"}:
            raise LoginFailed("wrong_identity") from None
        raise
    prod.SESSIONS.mkdir(mode=0o700, exist_ok=True)
    prod.save(profile, state)


def renew(browser, account: dict, profile, verify) -> bool:
    """False when there is no password to use. A refused one is not tried again until it is entered anew."""
    row = saved(account)
    if not row:
        return False
    if row.get("rejected"):
        raise LoginFailed(row["rejected"] if row["rejected"] in REASONS else "refused")
    if time.time() < row.get("retry_after", 0):
        raise LoginFailed("unavailable")
    try:
        with browser.new_context(service_workers="block") as context:
            login(context.new_page(), account, row["password"], profile, verify)
    except LoginFailed as error:
        if saved(account) == row:  # not entered anew or removed meanwhile
            mark = {"rejected": error.code} if error.code in FINAL else {"retry_after": time.time() + RETRY_SECONDS}
            remember(account, row["password"], **mark)
        raise
    if "retry_after" in row and saved(account) == row:
        remember(account, row["password"])
    return True


def run(account: dict, keep: bool) -> int:
    """`runner --login`: the password comes in on stdin, the outcome goes out as one JSON line."""
    from . import rotation

    password = json.load(sys.stdin)["password"]
    reason = prod.guard(70)
    try:
        if reason:
            raise LoginFailed("source_busy")
        with prod.sync_playwright() as play:
            browser = play.chromium.launch(headless=True, timeout=10000)
            with browser.new_context(service_workers="block") as context:
                login(context.new_page(), account, password, rotation.session(account), rotation.feed_for)
    except LoginFailed as error:
        prod.emit("login_failed", code=error.code, reason=str(error))
        return 1
    if keep:
        remember(account, password)
    rotation.report("login", account, "session_renewed")
    return 0
