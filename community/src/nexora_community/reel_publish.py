"""100% End-User Playwright Reel publisher & passive UX/Bug Probe for Nexora Community.

Invariants:
- NEVER calls Nexora's write API directly; interacts strictly via visible browser UI controls.
- Passively observes console errors, uncaught page errors, failed network responses, and per-step
  timings to build `ux-report.json` + proof/error screenshots for Bot Hub review.
- Tracks `submitted` accurately so any uncertainty after clicking Publish transitions to
  `reconcile_required` rather than causing duplicate uploads.
"""

from __future__ import annotations

import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

REELS = re.compile(r"https://api\.nexoratouch\.com/api/v1/community/reels(?:\?.*)?")
STORIES = re.compile(r"https://api\.nexoratouch\.com/api/v1/community/stories(?:\?.*)?")
STORY_LONGEST = 30  # seconds

STEP_SLOW_MS = {
    "open_community": 8000,
    "open_reel_composer": 6000,
    "open_story_composer": 6000,
    "attach_video": 6000,
    "wait_video_preview": 30000,
    "fill_caption": 5000,
    "click_publish": 15000,
    "verify_after_reload": 12000,
}


class ReelDeferred(RuntimeError):
    """Source Mirror pause before the Publish button was clicked."""


class ReelPublishError(RuntimeError):
    """Structured failure carrying UX telemetry and whether Publish was already clicked."""

    def __init__(
        self,
        message: str,
        *,
        step: str = "",
        submitted: bool = False,
        ux_report: dict | None = None,
        error_screenshot: Path | None = None,
    ) -> None:
        self.step = step
        self.submitted = submitted
        self.ux_report = ux_report or {}
        self.error_screenshot = error_screenshot
        super().__init__(message)


@dataclass
class PublishOutcome:
    published_id: str = ""
    published_url: str = ""
    ux_report: dict = field(default_factory=dict)
    proof_path: Path | None = None


def compose_caption_text(reel: dict) -> str:
    caption = (reel.get("caption") or "").strip()
    hashtags = (reel.get("hashtags") or "").strip()
    if hashtags and hashtags.lower() not in caption.lower():
        return f"{caption}\n\n{hashtags}".strip()
    return caption


class UXBugProbe:
    """Passive Playwright observer that measures UX timings and records console/page/HTTP bugs."""

    def __init__(self) -> None:
        self.steps: list[dict] = []
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []
        self.failed_requests: list[dict] = []
        self.ux_warnings: list[str] = []
        self._attached_page = None
        self._handlers: list[tuple[str, object]] = []

    def attach(self, page) -> None:
        self._attached_page = page

        def on_console(msg) -> None:
            try:
                msg_type = msg.type() if callable(getattr(msg, "type", None)) else getattr(msg, "type", "")
                if msg_type == "error" and len(self.console_errors) < 30:
                    text = msg.text() if callable(getattr(msg, "text", None)) else str(getattr(msg, "text", ""))
                    self.console_errors.append(" ".join(text.split())[:300])
            except Exception:
                pass

        def on_pageerror(err) -> None:
            if len(self.page_errors) < 20:
                self.page_errors.append(" ".join(str(err).split())[:300])

        def on_requestfailed(req) -> None:
            if len(self.failed_requests) < 30:
                try:
                    parsed = urlsplit(req.url)
                    self.failed_requests.append({
                        "method": getattr(req, "method", "GET"),
                        "host": parsed.hostname or "",
                        "path": parsed.path,
                        "status": "requestfailed",
                    })
                except Exception:
                    pass

        def on_response(resp) -> None:
            if len(self.failed_requests) < 30:
                try:
                    status = int(getattr(resp, "status", 0))
                    if status >= 400:
                        parsed = urlsplit(resp.url)
                        self.failed_requests.append({
                            "method": getattr(resp.request, "method", "GET"),
                            "host": parsed.hostname or "",
                            "path": parsed.path,
                            "status": status,
                        })
                except Exception:
                    pass

        for event_name, fn in (
            ("console", on_console),
            ("pageerror", on_pageerror),
            ("requestfailed", on_requestfailed),
            ("response", on_response),
        ):
            if hasattr(page, "on"):
                page.on(event_name, fn)
                self._handlers.append((event_name, fn))

    def detach(self) -> None:
        if self._attached_page is not None and hasattr(self._attached_page, "remove_listener"):
            for event_name, fn in self._handlers:
                try:
                    self._attached_page.remove_listener(event_name, fn)
                except Exception:
                    pass
        self._handlers.clear()
        self._attached_page = None

    def warn(self, text: str) -> None:
        clean = " ".join(str(text).split())[:300]
        if clean and clean not in self.ux_warnings and len(self.ux_warnings) < 20:
            self.ux_warnings.append(clean)

    @contextmanager
    def step(self, name: str):
        started = time.monotonic()
        entry = {"name": name, "status": "ok", "duration_ms": 0, "detail": ""}
        try:
            yield entry
        except BaseException as exc:
            entry["status"] = "failed"
            entry["detail"] = str(exc)[:220] or type(exc).__name__
            entry["duration_ms"] = int((time.monotonic() - started) * 1000)
            self.steps.append(entry)
            raise
        entry["duration_ms"] = int((time.monotonic() - started) * 1000)
        slow_ms = STEP_SLOW_MS.get(name, 10000)
        if entry["duration_ms"] > slow_ms:
            entry["status"] = "slow"
            self.warn(f"Bước '{name}' phản hồi chậm ({entry['duration_ms']} ms > {slow_ms} ms).")
        self.steps.append(entry)

    def build_report(self, *, failed_step: str = "", error: str = "") -> dict:
        has_bugs = bool(self.console_errors or self.page_errors or self.failed_requests)
        if failed_step:
            status = "ux_bug_detected" if has_bugs else "failed"
        elif has_bugs or self.ux_warnings:
            status = "ok_with_ux_warnings"
        else:
            status = "ok"
        return {
            "status": status,
            "failed_step": failed_step,
            "error": error[:300] if error else "",
            "steps": list(self.steps),
            "console_errors": list(self.console_errors),
            "page_errors": list(self.page_errors),
            "failed_requests": list(self.failed_requests),
            "ux_warnings": list(self.ux_warnings),
        }


def _items(value):
    """Every object in an answer of Nexora, whatever it is wrapped in."""
    if isinstance(value, dict):
        yield value
    for child in value.values() if isinstance(value, dict) else value if isinstance(value, list) else ():
        yield from _items(child)


def _is_reels(response, method: str) -> bool:
    return response.request.method == method and bool(REELS.fullmatch(response.url))


def _posted_id(response) -> str:
    try:
        answer = response.json()
        return answer if isinstance(answer, str) else next((str(item["id"]) for item in _items(answer) if item.get("id")), "")
    except Exception:  # noqa: BLE001 - the page may already have moved on; the Reels page decides then
        return ""


def _listed(page, url: str, posted: str, caption: str) -> str:
    """The id of the new Reel in the list that the Reels page loads by itself, or ''."""
    same = lambda text: " ".join(str(text or "").split())
    for wait in (0, 5000, 10000):  # Nexora may still be preparing the video
        page.wait_for_timeout(wait)
        page.goto("about:blank")  # an answer still on its way to the page before is not readable any more
        with page.expect_response(lambda response: _is_reels(response, "GET"), timeout=20000) as received:
            page.goto(url, wait_until="domcontentloaded", timeout=20000)
        for item in _items(received.value.json()):
            if item.get("id") and (str(item["id"]) == posted or same(item.get("content")) == same(caption)):
                return str(item["id"])
    return ""


def _stories(answer, account: dict) -> dict:
    """The video stories of this account, id -> when it was made."""
    from . import rotation

    mine = rotation.name_pattern(rotation.authors(account))
    return {str(story["id"]): story.get("createdAt") for group in _items(answer) if mine.fullmatch(group.get("authorDisplayName") or "")
            for story in group.get("stories") or [] if story.get("video")}


def _new_story(page, url: str, account: dict, known: dict, posted: str) -> str:
    """The id of a story that was not there before, or ''."""
    for wait in (0, 5000, 10000):  # Nexora may still be preparing the video
        page.wait_for_timeout(wait)
        fresh = set(_story_list(page, url, account)) - set(known)
        if posted in fresh or len(fresh) == 1:
            return posted if posted in fresh else fresh.pop()
    return ""


def _story_list(page, url: str, account: dict) -> dict:
    page.goto("about:blank")  # see _listed
    with page.expect_response(lambda r: r.request.method == "GET" and bool(STORIES.fullmatch(r.url)), timeout=20000) as received:
        page.goto(url, wait_until="domcontentloaded", timeout=20000)
    return _stories(received.value.json(), account)


def _safe_screenshot(page, path: Path) -> Path | None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(path), full_page=False)
        return path if path.is_file() else None
    except Exception:
        return None


def publish_reel_as_enduser(
    account: dict,
    reel: dict,
    video_path: Path,
    work_dir: Path,
    *,
    browser=None,
) -> PublishOutcome:
    """Publish one Admin-approved Reel strictly via end-user Playwright UI + UX/Bug Probe."""
    from . import rotation, runner as prod, signin

    story = reel.get("place") == "story"
    probe = UXBugProbe()
    submitted = False
    current_step = "open_community"
    session_file = rotation.session(account)
    if not session_file.is_file():
        raise ReelPublishError(
            "Thiếu file session đăng nhập Nexora của DNA.",
            step=current_step,
            submitted=False,
            ux_report=probe.build_report(failed_step=current_step, error="missing_session"),
        )

    def _run_with_browser(active_browser) -> PublishOutcome:
        nonlocal submitted, current_step
        with prod.session_context(active_browser, session_file, service_workers="block") as context:
            page = context.new_page()
            probe.attach(page)
            try:
                current_step = "open_community"
                with probe.step(current_step):
                    if prod.guard(25):
                        raise ReelDeferred("Source Mirror đang giữ khóa trước khi mở Community.")
                    page.goto(prod.ORIGIN + prod.account_route(account), wait_until="domcontentloaded", timeout=20000)
                    try:
                        prod.feed(page, account)
                    except prod.SessionExpired:
                        renewed = signin.renew(active_browser, account, session_file, prod.feed)
                        if not renewed:
                            raise
                        page.goto(prod.ORIGIN + prod.account_route(account), wait_until="domcontentloaded", timeout=20000)
                        prod.feed(page, account)

                if story:
                    known = {}
                    current_step = "open_story_composer"
                    with probe.step(current_step):
                        if (reel.get("duration_sec") or 0) > STORY_LONGEST:
                            raise RuntimeError(f"Story chỉ nhận clip tối đa {STORY_LONGEST} giây.")
                        home = prod.ORIGIN + prod.account_route(account)
                        known = _story_list(page, home, account)
                        prod.feed(page, account)
                        page.get_by_role("button", name="Create story").first.click(timeout=8000)
                        dialog = page.get_by_role("dialog", name="Create a story")
                        dialog.wait_for(state="visible", timeout=8000)
                    current_step = "attach_video"
                    post = page.get_by_role("button", name="Post story", exact=True)
                    with probe.step(current_step):
                        dialog.locator('input[type="file"]').set_input_files(str(video_path))
                        post.wait_for(state="visible", timeout=35000)
                    current_step = "click_publish"
                    with probe.step(current_step):
                        if prod.guard(15):
                            raise ReelDeferred("Source Mirror đang giữ khóa trước khi bấm Đăng Story.")
                        answer, submitted = None, True
                        try:
                            with page.expect_response(lambda r: r.request.method == "POST" and bool(STORIES.fullmatch(r.url)), timeout=90000) as received:
                                post.click(timeout=8000)  # the page uploads the video first
                            answer = received.value
                        except Exception as error:
                            if type(error).__name__ != "TimeoutError":
                                raise  # else the list of stories decides
                        if answer and 400 <= answer.status < 500:
                            submitted = False
                            raise RuntimeError(f"Nexora từ chối Story (HTTP {answer.status}).")
                        posted = _posted_id(answer) if answer and answer.ok else ""
                    current_step = "verify_after_reload"
                    with probe.step(current_step):
                        pub_id = _new_story(page, home, account, known, posted)
                        if not pub_id:
                            raise RuntimeError("Đã bấm Post story nhưng chưa thấy Story của DNA." + (f" Mã Nexora trả về: {posted}." if posted else ""))
                        proof_path = _safe_screenshot(page, Path(work_dir) / "publish-proof.png")
                    return PublishOutcome(published_id=pub_id, published_url=home, ux_report=probe.build_report(), proof_path=proof_path)

                current_step = "open_reel_composer"
                with probe.step(current_step):
                    page.get_by_role("button", name="Reel", exact=True).first.click(timeout=8000)
                    dialog = page.get_by_role("dialog").filter(has=page.get_by_text("Create Reel", exact=True)).last
                    dialog.wait_for(state="visible", timeout=8000)

                current_step = "attach_video"
                post = dialog.get_by_role("button", name="Post", exact=True)
                with probe.step(current_step):
                    dialog.locator('input[type="file"]').set_input_files(str(video_path))

                current_step = "wait_video_preview"
                with probe.step(current_step):
                    # The page also plays a mascot video, so only the one in the dialog counts.
                    dialog.get_by_label("Selected video").wait_for(state="visible", timeout=35000)

                current_step = "fill_caption"
                caption = compose_caption_text(reel)
                with probe.step(current_step):
                    box = dialog.locator("textarea")
                    box.fill(caption)
                    if box.input_value() != caption:
                        raise RuntimeError("Ô caption không nhận đủ nội dung.")

                current_step = "click_publish"
                with probe.step(current_step):
                    if prod.guard(15):
                        raise ReelDeferred("Source Mirror đang giữ khóa trước khi bấm Đăng Reel.")
                    if not post.is_enabled():
                        raise RuntimeError("Nút Post trong khung Create Reel đang bị khóa.")
                    with page.expect_response(lambda response: _is_reels(response, "POST"), timeout=150000) as received:
                        submitted = True
                        post.click(timeout=8000)  # the page uploads the video first
                    answer = received.value
                    if 400 <= answer.status < 500:  # refused, so nothing was posted
                        submitted = False
                        raise RuntimeError(f"Nexora từ chối Reel (HTTP {answer.status}).")
                    posted = _posted_id(answer) if answer.ok else ""

                current_step = "verify_after_reload"
                with probe.step(current_step):
                    pub_url = prod.ORIGIN + "/community?tab=reels"
                    pub_id = _listed(page, pub_url, posted, caption)
                    if not pub_id:
                        raise RuntimeError("Đã bấm Post nhưng chưa thấy Reel trong trang Reels." + (f" Mã Nexora trả về: {posted}." if posted else ""))
                    proof_path = _safe_screenshot(page, Path(work_dir) / "publish-proof.png")

                return PublishOutcome(
                    published_id=pub_id,
                    published_url=pub_url,
                    ux_report=probe.build_report(),
                    proof_path=proof_path,
                )
            except ReelDeferred:
                raise
            except Exception as exc:
                err_shot = _safe_screenshot(page, Path(work_dir) / f"ux-error-{current_step}.png")
                report = probe.build_report(failed_step=current_step, error=str(exc))
                raise ReelPublishError(
                    str(exc)[:400] or type(exc).__name__,
                    step=current_step,
                    submitted=submitted,
                    ux_report=report,
                    error_screenshot=err_shot,
                ) from None
            finally:
                probe.detach()

    if browser is not None:
        return _run_with_browser(browser)
    with rotation.chromium() as owned_browser:
        return _run_with_browser(owned_browser)
