"""100% End-User Playwright Reel publisher & passive UX/Bug Probe for Nexora Community.

Invariants:
- NEVER calls Nexora's write API directly; interacts strictly via visible browser UI controls.
- Passively observes console errors, uncaught page errors, failed network responses, and per-step
  timings to build `ux-report.json` + proof/error screenshots for Bot Hub review.
- Tracks `submitted` accurately so any uncertainty after clicking Publish transitions to
  `reconcile_required` rather than causing duplicate uploads.
"""

from __future__ import annotations

import json
import re
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from . import paths

DEFAULT_SELECTORS = {
    "reels_nav_names": ["Reels", "Create Reel", "New Reel"],
    "create_post_triggers": ["What would you like to share?", "Create post", "Create Reel", "Upload Reel", "New Reel"],
    "more_options_names": ["Open more post options", "Add to your post"],
    "reel_option_names": ["Reel", "Reels", "Video", "Short video"],
    "file_input_css": 'input[type="file"][accept*="video"], input[type="file"]',
    "title_input_names": ["Title", "Reel title", "Tiêu đề"],
    "caption_input_names": ["Write a caption", "Caption", "Description", "What would you like to share?", "Mô tả"],
    "publish_button_names": ["Post", "Publish", "Share Reel", "Đăng"],
    "error_alert_css": '[role="alert"], .error-message, [data-error="true"]',
    "reel_card_link_css": 'a[href*="/reel"], a[href^="/p/"]',
}

STEP_SLOW_MS = {
    "open_community": 8000,
    "open_reel_composer": 6000,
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


def load_ui_selectors(prod_dir: Path | None = None) -> dict:
    """Load default end-user UI labels/selectors merged with optional `reel-ui-selectors.json` override."""
    cfg = {k: (list(v) if isinstance(v, list) else v) for k, v in DEFAULT_SELECTORS.items()}
    base = Path(prod_dir) if prod_dir is not None else paths.prod_dir()
    override = base / "reel-ui-selectors.json"
    if not override.is_file() or override.is_symlink():
        return cfg
    try:
        raw = json.loads(override.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cfg
    if not isinstance(raw, dict):
        return cfg
    for key, default_val in DEFAULT_SELECTORS.items():
        val = raw.get(key)
        if isinstance(default_val, list) and isinstance(val, list) and all(isinstance(x, str) and x.strip() for x in val):
            cfg[key] = [x.strip()[:120] for x in val[:10]]
        elif isinstance(default_val, str) and isinstance(val, str) and val.strip():
            cfg[key] = val.strip()[:300]
    return cfg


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


def _first_visible(scope, role: str, names: list[str]):
    for name in names:
        loc = scope.get_by_role(role, name=re.compile(rf"^{re.escape(name)}$", re.I)).first
        try:
            if loc.count() and loc.is_visible():
                return loc
        except Exception:
            continue
    return None


def _open_composer(page, selectors: dict) -> None:
    """Navigate into the Reel creation UI strictly by clicking visible end-user controls."""
    # Path A: direct Reels / Create Reel navigation button
    nav_btn = _first_visible(page, "button", selectors["reels_nav_names"]) or _first_visible(page, "link", selectors["reels_nav_names"])
    if nav_btn is not None:
        nav_btn.click(timeout=6000)
        # Some pages show a second "Create Reel" / "Upload" button after opening the Reels tab
        if not page.locator(selectors["file_input_css"]).count():
            create_btn = _first_visible(page, "button", selectors["create_post_triggers"])
            if create_btn is not None:
                create_btn.click(timeout=6000)
        if page.locator(selectors["file_input_css"]).count():
            return

    # Path B: Create Post trigger -> optional "more options" -> Reel/Video option
    trigger = _first_visible(page, "button", selectors["create_post_triggers"])
    if trigger is None:
        raise RuntimeError("Không tìm thấy nút tạo Reel hoặc tạo bài viết trên giao diện Community.")
    trigger.click(timeout=6000)
    if page.locator(selectors["file_input_css"]).count():
        return
    more = _first_visible(page, "button", selectors["more_options_names"])
    if more is not None:
        more.click(timeout=5000)
    reel_opt = _first_visible(page, "button", selectors["reel_option_names"])
    if reel_opt is not None:
        reel_opt.click(timeout=5000)
    if not page.locator(selectors["file_input_css"]).count():
        raise RuntimeError("Đã mở khung tạo bài nhưng không tìm thấy ô tải video Reel trên giao diện.")


def _check_ui_error_banner(page, selectors: dict) -> str:
    try:
        alerts = page.locator(selectors["error_alert_css"])
        for idx in range(min(alerts.count(), 3)):
            node = alerts.nth(idx)
            if node.is_visible():
                text = " ".join((node.inner_text(timeout=1500) or "").split())
                if text:
                    return text[:220]
    except Exception:
        pass
    return ""


def _extract_published_link(page, selectors: dict, snippet: str, origin: str) -> tuple[str, str]:
    """Find the published Reel/post link after reloading, purely from the visible DOM."""
    try:
        articles = page.get_by_role("article")
        for idx in range(min(articles.count(), 10)):
            card = articles.nth(idx)
            text = card.inner_text(timeout=2000)
            if snippet and snippet not in text:
                continue
            links = card.locator(selectors["reel_card_link_css"])
            if links.count():
                href = links.first.get_attribute("href") or ""
                if href:
                    full_url = href if href.startswith("http") else origin.rstrip("/") + href
                    pub_id = href.rstrip("/").rsplit("/", 1)[-1]
                    return pub_id, full_url
            return "", page.url
    except Exception:
        pass
    return "", ""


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
    prod_dir: Path | None = None,
    selectors: dict | None = None,
) -> PublishOutcome:
    """Publish one Admin-approved Reel strictly via end-user Playwright UI + UX/Bug Probe."""
    from . import rotation, runner as prod, signin

    ui = selectors if selectors is not None else load_ui_selectors(prod_dir)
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
                # Step 1: Open Community & verify identity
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

                # Step 2: Open Reel composer as end-user
                current_step = "open_reel_composer"
                with probe.step(current_step):
                    _open_composer(page, ui)

                # Step 3: Attach local verified video.mp4 via real file input
                current_step = "attach_video"
                with probe.step(current_step):
                    file_input = page.locator(ui["file_input_css"]).first
                    file_input.set_input_files(str(video_path))
                    ui_err = _check_ui_error_banner(page, ui)
                    if ui_err:
                        raise RuntimeError(f"Giao diện báo lỗi khi chọn video: {ui_err}")

                # Step 4: Wait for video preview / upload readiness in composer
                current_step = "wait_video_preview"
                with probe.step(current_step):
                    preview = page.locator("video").first
                    preview.wait_for(state="visible", timeout=35000)
                    ui_err = _check_ui_error_banner(page, ui)
                    if ui_err:
                        raise RuntimeError(f"Giao diện báo lỗi khi xử lý video: {ui_err}")

                # Step 5: Fill title & caption like an end-user
                current_step = "fill_caption"
                caption_full = compose_caption_text(reel)
                with probe.step(current_step):
                    title_box = _first_visible(page, "textbox", ui["title_input_names"])
                    if title_box is not None and reel.get("title"):
                        title_box.fill(reel["title"])
                    cap_box = _first_visible(page, "textbox", ui["caption_input_names"])
                    if cap_box is None:
                        cap_box = page.locator("textarea, [contenteditable='true']").first
                    cap_box.fill(caption_full)

                # Step 6: Guard check -> Click Publish as end-user
                current_step = "click_publish"
                with probe.step(current_step):
                    if prod.guard(15):
                        raise ReelDeferred("Source Mirror đang giữ khóa trước khi bấm Đăng Reel.")
                    publish_btn = _first_visible(page, "button", ui["publish_button_names"])
                    if publish_btn is None or not publish_btn.is_enabled():
                        raise RuntimeError("Nút Đăng Reel không khả dụng hoặc đang bị khóa.")
                    submitted = True
                    publish_btn.click(timeout=8000)
                    # Wait for natural UI reaction: dialog closes or button becomes hidden/disabled
                    try:
                        publish_btn.wait_for(state="hidden", timeout=20000)
                    except Exception:
                        if publish_btn.is_enabled():
                            probe.warn("Sau khi bấm Đăng, nút Đăng vẫn bật (nguy cơ double-submit UX).")

                # Step 7: Reload & verify published Reel appears for this DNA
                current_step = "verify_after_reload"
                snippet = (reel.get("title") or reel.get("caption") or "").strip()[:40]
                with probe.step(current_step):
                    page.reload(wait_until="domcontentloaded", timeout=20000)
                    prod.verify_identity(page, account)
                    pub_id, pub_url = _extract_published_link(page, ui, snippet, prod.ORIGIN)
                    if not pub_url:
                        raise RuntimeError("Đã tải lại trang nhưng chưa thấy bài Reel vừa đăng hiển thị trên giao diện.")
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
