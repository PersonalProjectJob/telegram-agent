"""Streaming Bot Hub activity reporter for Nexora Community AI Personas."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import paths

BOT_ID = "nexora-community"
VN = ZoneInfo("Asia/Ho_Chi_Minh")
TIME_PREFIX = re.compile(r'"time"\s*:\s*"(\d{4}-\d{2}-\d{2})')
ERROR_STATUSES = frozenset({
    "inbox_unavailable",
    "feed_unavailable",
    "draft_error",
    "publish_error",
    "identity_error",
    "not_reviewed",
    "blocked",
    "no_session",
})
UI_TIMEOUT_STATUSES = frozenset({"inbox_unavailable", "feed_unavailable"})
MAX_RUNS = 100
MAX_ROWS = 100


def _atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _account_key(account: dict) -> str:
    email = str(account.get("email") or "")
    return email.split("@", 1)[0] if "@" in email else str(account.get("dna") or "").lower()


def _parse_iso(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=VN)


def _short_time(value: str | None) -> str:
    dt = _parse_iso(value)
    return dt.astimezone(VN).strftime("%H:%M %d/%m") if dt else "—"


def _new_day_bucket() -> dict:
    return {
        "counts": Counter(),
        "runs": [],
        "open_runs": {},
        "personas": {},
        "last_time": "",
    }


def _scan_events(events_path: Path, cutoff_day: str) -> tuple[dict[str, dict], dict[str, dict], str]:
    """Stream events.jsonl line-by-line, keeping only days >= cutoff_day plus latest status per persona."""
    day_data: dict[str, dict] = {}
    last_persona_event: dict[str, dict] = {}
    latest_event_day = ""
    if not events_path.is_file():
        return day_data, last_persona_event, latest_event_day

    with events_path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = TIME_PREFIX.search(line)
            if not match:
                continue
            ev_day = match.group(1)
            if ev_day > latest_event_day:
                latest_event_day = ev_day
            if ev_day < cutoff_day:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if not isinstance(event, dict):
                continue
            ev_time = str(event.get("time") or "")
            status = str(event.get("status") or "")
            identity = str(event.get("identity") or "")
            slot = str(event.get("slot") or "")
            if identity and identity != "Lượt chạy":
                last_persona_event[identity] = {
                    "time": ev_time,
                    "status": status,
                    "action": str(event.get("action") or ""),
                    "reason": str(event.get("reason") or "")[:180],
                }
            bucket = day_data.setdefault(ev_day, _new_day_bucket())
            if ev_time > bucket["last_time"]:
                bucket["last_time"] = ev_time
            if status:
                bucket["counts"][status] += 1
            if identity and identity != "Lượt chạy":
                pstats = bucket["personas"].setdefault(
                    identity,
                    {"verified": 0, "errors": 0, "last_status": "", "last_time": ""},
                )
                if status == "verified":
                    pstats["verified"] += 1
                elif status in ERROR_STATUSES:
                    pstats["errors"] += 1
                if ev_time >= pstats["last_time"]:
                    pstats["last_time"] = ev_time
                    pstats["last_status"] = status
            elif identity == "Lượt chạy":
                if status == "started":
                    run_id = f"{slot}:{ev_time}"
                    run_rec = {
                        "id": event.get("run_id") or run_id,
                        "started_at": ev_time,
                        "finished_at": None,
                        "status": "running",
                        "summary": str(event.get("reason") or f"Lượt {slot}")[:300],
                        "agent": {"vendor": "agy", "model": "Chưa xác định"},
                    }
                    bucket["open_runs"][slot] = run_rec
                    bucket["runs"].append(run_rec)
                elif status in ("finished", "cycle_incomplete", "source_pause"):
                    run_rec = bucket["open_runs"].get(slot)
                    if run_rec is None:
                        continue
                    if isinstance(event.get("model"), str) and event["model"]:
                        run_rec["agent"]["model"] = event["model"][:80]
                    if isinstance(event.get("vendor"), str) and event["vendor"]:
                        run_rec["agent"]["vendor"] = event["vendor"][:40]
                    if status == "finished":
                        run_rec["status"] = "ok"
                        run_rec["finished_at"] = ev_time
                        run_rec["summary"] = str(event.get("reason") or "Hoàn tất lượt xoay vòng.")[:300]
                        bucket["open_runs"].pop(slot, None)
                    elif status == "cycle_incomplete":
                        run_rec["status"] = "warning"
                        run_rec["finished_at"] = ev_time
                        run_rec["summary"] = str(event.get("reason") or "Lượt chưa hoàn tất.")[:300]
                        bucket["open_runs"].pop(slot, None)
                    elif status == "source_pause":
                        run_rec["status"] = "warning"
                        run_rec["summary"] = f"Tạm dừng Source Mirror: {event.get('reason') or ''}"[:300]
    return day_data, last_persona_event, latest_event_day


def _build_day_payload(
    day_text: str,
    accounts: list[dict],
    sessions_dir: Path | None,
    bucket: dict | None,
    last_persona_event: dict[str, dict],
    updated_at: str,
    latest_ui_timeout_note: str = "",
) -> dict:
    session_ready = 0
    missing_dnas: list[str] = []
    persona_rows: list[list[str]] = []
    p_buckets = bucket["personas"] if bucket else {}

    for acc in accounts[:MAX_ROWS]:
        dna = str(acc.get("dna") or "")
        name = str(acc.get("display_name") or dna)
        acc_type = str(acc.get("type") or "")
        handle = str(acc.get("page_handle") or "—")
        has_sess = bool(sessions_dir and (sessions_dir / f"{_account_key(acc)}.json").is_file())
        if has_sess:
            session_ready += 1
        else:
            missing_dnas.append(dna)
        ps = p_buckets.get(name, {})
        last_ev = last_persona_event.get(name)
        last_label = (
            f"{ps['last_status']} ({_short_time(ps['last_time'])})"
            if ps.get("last_status")
            else (f"{last_ev['status']} ({_short_time(last_ev['time'])})" if last_ev else "—")
        )
        persona_rows.append([
            dna,
            name,
            acc_type,
            handle,
            "Sẵn sàng" if has_sess else "Thiếu",
            str(ps.get("verified", 0)),
            str(ps.get("errors", 0)),
            last_label,
        ])

    counts = bucket["counts"] if bucket else Counter()
    verified = int(counts.get("verified", 0))
    errors = sum(int(counts.get(k, 0)) for k in ERROR_STATUSES)
    pauses = int(counts.get("source_pause", 0))
    ui_timeouts = sum(int(counts.get(k, 0)) for k in UI_TIMEOUT_STATUSES)
    raw_runs = bucket["runs"] if bucket else []
    runs = []
    for rec in raw_runs[-MAX_RUNS:]:
        item = dict(rec)
        if item["status"] == "running" and not item["finished_at"]:
            item["status"] = "warning"
            item["finished_at"] = bucket["last_time"] or updated_at if bucket else updated_at
        runs.append(item)

    metrics = [
        {"key": "total", "label": "Tổng persona", "value": len(accounts), "unit": ""},
        {"key": "sessions", "label": "Session sẵn sàng", "value": session_ready, "unit": ""},
        {"key": "verified", "label": "Verified", "value": verified, "unit": ""},
        {"key": "errors", "label": "Lỗi/Timeout", "value": errors, "unit": ""},
        {"key": "source_pause", "label": "Source Mirror pause", "value": pauses, "unit": ""},
        {"key": "runs", "label": "Lượt chạy", "value": len(raw_runs), "unit": ""},
    ]

    attention = []
    if missing_dnas:
        attention.append({
            "level": "warning",
            "text": f"Thiếu file session cho {len(missing_dnas)} persona: {', '.join(missing_dnas[:10])}",
            "hint": "Cần đăng nhập lại và lưu session JSON vào thư mục sessions.",
        })
    if ui_timeouts >= 5:
        attention.append({
            "level": "action",
            "text": f"Playwright timeout {ui_timeouts} lần khi mở Feed/Inbox trên Nexora Community.",
            "hint": "Kiểm tra lại UI locator Feed/Inbox hoặc hạn đăng nhập của session trước khi bật lịch.",
        })
    elif latest_ui_timeout_note and not bucket:
        attention.append({
            "level": "info",
            "text": latest_ui_timeout_note,
            "hint": "Kiểm tra lại UI locator Feed/Inbox trên Nexora Community trước khi bật lại lịch.",
        })
    if pauses >= 3:
        attention.append({
            "level": "warning",
            "text": f"Tạm dừng {pauses} lần do Source Mirror đang giữ khóa.",
            "hint": "Kiểm tra lịch chạy NailHub Source Mirror nếu lặp lại liên tục.",
        })

    sections = [
        {
            "title": f"Danh sách Persona ({len(accounts)})",
            "columns": ["DNA", "Tên hiển thị", "Loại", "Handle", "Session", "Verified", "Lỗi", "Gần nhất"],
            "rows": persona_rows,
        }
    ]
    if counts:
        sections.append({
            "title": "Thống kê sự kiện trong ngày",
            "columns": ["Trạng thái", "Số lượt"],
            "rows": [[k, str(v)] for k, v in counts.most_common(MAX_ROWS)],
        })

    return {
        "schema": 1,
        "bot": BOT_ID,
        "day": day_text,
        "updated_at": updated_at,
        "runs": runs,
        "metrics": metrics,
        "attention": attention,
        "sections": sections,
    }


def sync_activity(
    roster_path: Path | None = None,
    sessions_dir: Path | None = None,
    events_path: Path | None = None,
    activity_dir: Path | None = None,
    days: int = 14,
    now: datetime | None = None,
) -> dict:
    """Build Bot Hub metadata and daily activity files for Nexora Community."""
    roster_file = Path(roster_path) if roster_path else paths.roster_path()
    sess_dir = Path(sessions_dir) if sessions_dir else paths.sessions_dir()
    ev_file = Path(events_path) if events_path else paths.rotation_dir() / "events.jsonl"
    out_root = Path(activity_dir) if activity_dir else paths.activity_dir()
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    today_vn = current.astimezone(VN).date()
    cutoff_day = (today_vn - timedelta(days=max(1, days) - 1)).isoformat()

    roster = json.loads(roster_file.read_text(encoding="utf-8")) if roster_file.is_file() else {"accounts": []}
    accounts = roster.get("accounts") if isinstance(roster.get("accounts"), list) else []
    bot_dir = out_root / BOT_ID

    bot_meta = {
        "schema": 1,
        "id": BOT_ID,
        "name": f"Nexora Community ({len(accounts)} Personas)",
        "description": "Đội AI Personas tương tác trên Nexora Community (xoay vòng draft, kiểm duyệt và phản hồi).",
        "schedule": "Mỗi 5 phút (rotation)",
        "stale_after_hours": 6,
        "unit": "nexora-community-live.timer",
        "unit_scope": "user",
    }
    _atomic_write(bot_dir / "bot.json", bot_meta)

    day_data, last_persona_event, latest_event_day = _scan_events(ev_file, cutoff_day)
    latest_ui_timeout_note = ""
    if latest_event_day and latest_event_day in day_data:
        latest_counts = day_data[latest_event_day]["counts"]
        latest_timeouts = sum(int(latest_counts.get(k, 0)) for k in UI_TIMEOUT_STATUSES)
        if latest_timeouts >= 5:
            d = date.fromisoformat(latest_event_day)
            latest_ui_timeout_note = (
                f"Ngày hoạt động gần nhất ({d:%d/%m/%Y}) có {latest_timeouts} lỗi timeout Feed/Inbox."
            )

    written_days: list[str] = []
    updated_iso = current.strftime("%Y-%m-%dT%H:%M:%SZ")
    for day_text in sorted(day_data):
        bucket = day_data[day_text]
        stamp = bucket["last_time"] or updated_iso
        dt_stamp = _parse_iso(stamp)
        stamp_iso = dt_stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt_stamp else updated_iso
        payload = _build_day_payload(day_text, accounts, sess_dir, bucket, last_persona_event, stamp_iso)
        _atomic_write(bot_dir / f"{day_text}.json", payload)
        written_days.append(day_text)

    today_text = today_vn.isoformat()
    if today_text not in day_data:
        payload = _build_day_payload(
            today_text,
            accounts,
            sess_dir,
            None,
            last_persona_event,
            updated_iso,
            latest_ui_timeout_note=latest_ui_timeout_note,
        )
        _atomic_write(bot_dir / f"{today_text}.json", payload)
        written_days.append(today_text)

    return {
        "bot_id": BOT_ID,
        "personas": len(accounts),
        "days_written": written_days,
        "latest_event_day": latest_event_day or None,
    }
