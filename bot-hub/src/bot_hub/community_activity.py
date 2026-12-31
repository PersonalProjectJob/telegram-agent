"""Read-only, per-DNA view of the Community rotation log."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, timedelta
from functools import lru_cache
from hashlib import sha256
from heapq import heappush, heappushpop
from pathlib import Path

from .bot_models import REASONS as FAILURES
from .community_admin import ERROR_STATUSES, NOTES
from .hub import HISTORY_DAYS, STATUS_LABELS
from .timeutil import VN, parse_time

LOG_LIMIT = 100
ACTIONS = {"post": "Đăng bài", "comment": "Bình luận", "like": "Thích", "reply": "Trả lời", "skip": "Bỏ lượt"}
RESULTS = {
    "verified": "Đã xác minh", "already_present": "Đã có sẵn", "skip": "Bỏ lượt",
    "awaiting_approval": "Chờ hình hoặc OWNER duyệt", "dry_run": "Chạy thử", "ready": "Sẵn sàng", "sending": "Đang gửi",
    "session_verified": "Phiên hợp lệ", "session_renewed": "Đã đăng nhập lại", "no_session": "Thiếu phiên đăng nhập",
    "reconcile_required": "Cần đối soát", "candidate_assigned": "Đã phân bài", "planned": "Điều phối đã giao",
    "reply_found": "Có phản hồi", "source_pause": "Tạm dừng nguồn",
    "target_unavailable": "Không mở được bài", "target_deferred": "Hoãn xử lý",
    "target_changed": "Bài đã thay đổi", "not_reviewed": "Chưa duyệt", "blocked": "Bị chặn",
    "already_covered": "Ghi chú: ý đã có trong luồng", "duplicate": "Ghi chú: trùng ý với nháp khác",
    "draft_error": "Lỗi soạn nháp", "identity_error": "Sai danh tính", "publish_error": "Lỗi gửi",
    "inbox_unavailable": "Không mở được hộp thư", "feed_unavailable": "Không tải được bảng tin",
}

# Codes the bot writes as a reason, also in older logs.
CODES = {**FAILURES, "ValueError": "Model trả lời sai định dạng", "JSONDecodeError": "Model trả lời sai định dạng", "guard_stop": "Lượt bị dừng giữa chừng",
         "insult_politics_religion_ethnicity": "Vi phạm nội dung: Xúc phạm liên quan đến chính trị, tôn giáo hoặc dân tộc",
         "sexual_prostitution_child_obscenity": "Vi phạm nội dung: Nội dung khiêu dâm, mại dâm hoặc liên quan đến trẻ em",
         "personal_abuse": "Vi phạm nội dung: Công kích hoặc hạ thấp người khác"}


def _level(status: str) -> str:
    if status in ERROR_STATUSES:
        return "error"
    if status == "reconcile_required":
        return "action"
    if status in {"target_changed", "target_unavailable", "source_pause", "target_deferred"}:
        return "warning"
    if status in {"verified", "already_present", "skip", "blocked", "awaiting_approval", "dry_run", "session_verified", "session_renewed"}:
        return "ok"
    return "unknown"


def _redact(text: str) -> str:
    text = re.sub(r"(?i)\b(authorization|bearer|cookie|password|(?:\w+_)?token|secret|api[_-]?key)\b[ :=]+.*", "[ẩn]", text)
    return re.sub(r"\S+@\S+", "[ẩn]", text)


def _text(value: object) -> str:
    if not isinstance(value, str):
        return ""
    return _redact(" ".join(value.split())[:300])


def _reason(value: object) -> str:
    head, colon, code = _text(value).rpartition(": ")
    return head + colon + CODES.get(code, code)


def _detail(entry: dict) -> dict | None:
    """Why a draft was blocked and what to change, for the owner."""
    found = entry.get("detail")
    if not isinstance(found, dict) or entry.get("status") != "blocked":
        return None
    row = {key: _text(found.get(key)) for key in ("kind", "source", "title", "overlap", "excerpt", "fix")}
    row["quote"] = _redact(" ".join(found["quote"].split())[:600]) if isinstance(found.get("quote"), str) else ""
    return row


def _body(value: object) -> str:
    # Rotation limits posts to 950 characters. Keep paragraph breaks in the admin view.
    if not isinstance(value, str):
        return ""
    return _redact("\n".join(line.strip() for line in value[:2000].splitlines()).strip())


def checkpoint_entry(path: Path, dna: str, event: dict) -> dict | None:
    """Match an event to the private rotation state. Never serialize this object."""
    slot = event["slot"]
    if not re.fullmatch(r"[0-9]{8}-[0-9]{4}(?:-start)?(?:-dry)?", slot):
        return None
    checkpoint = path.with_name(slot + ".json")
    try:
        if checkpoint.is_symlink() or not checkpoint.is_file() or checkpoint.stat().st_size > 2_000_000:
            return None
        state = json.loads(checkpoint.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(state, dict) or state.get("slot") != slot:
        return None
    entries = state.get("entries")
    entry = entries.get(dna) if isinstance(entries, dict) else None
    if not isinstance(entry, dict) or entry.get("status") != event["status"]:
        return None
    draft = entry.get("draft")
    if not isinstance(draft, dict) or draft.get("action") != event["action_key"]:
        return None
    target = draft.get("target") or {}
    if not isinstance(target, dict) or _text(target.get("post_id")) != event["target"]:
        return None
    if _text(draft.get("title") or target.get("title")) != event["title"]:
        return None
    return entry


def _with_content(path: Path, dna: str, entries: list[dict]) -> list[dict]:
    # Events are newest first. Do not repeat one reply at ready, sending and verified.
    seen = set()
    result = []
    for row in entries:
        event = row.copy()  # _scan is cached. Checkpoints can appear or change independently.
        if event["action_key"] in {"post", "comment", "reply"}:
            key = (event["slot"] or event["run_id"], event["action_key"], event["target"], event["title"])
            if not key[0] or key not in seen:
                if not event["content"]:
                    entry = checkpoint_entry(path, dna, event)
                    if entry:
                        event["content"] = _body(entry["draft"].get("text"))
                        detail = _detail(entry)
                        if detail:
                            event["detail"] = detail
                seen.add(key)
            else:
                event.pop("content")
        else:
            event.pop("content")
        result.append(event)
    return result


def _identities(accounts: list[dict]) -> dict[str, str]:
    # A former name can be reassigned. Never mix two accounts' histories.
    owners = {}
    for account in accounts:
        dna = account["dna"]
        for name in (account["display_name"], dna, *(account.get("former_display_names") or [])):
            if name and owners.setdefault(name, dna) != dna:
                owners[name] = None
    return {name: dna for name, dna in owners.items() if dna and name != "Lượt chạy"}


@lru_cache(maxsize=4)
def _scan(path: Path, version: tuple, day: date, identities: tuple) -> tuple:
    """Cache by file version, day and roster, retaining only the newest events per DNA."""
    owners = dict(identities)
    start = day - timedelta(days=HISTORY_DAYS - 1)
    latest, logs, counts = {}, {}, {}
    with path.open(encoding="utf-8", errors="replace") as stream:
        for index, line in enumerate(stream):
            try:
                event = json.loads(line)
            except (ValueError, RecursionError):
                continue
            if not isinstance(event, dict):
                continue
            dna = owners.get(str(event.get("identity") or ""))
            stamp = parse_time(event.get("time"))
            if not (dna and stamp):
                continue
            local = stamp.astimezone(VN)
            if not start <= local.date() <= day:
                continue
            status = _text(event.get("status"))
            if not status:
                continue
            key = (dna, local.date())
            if status not in NOTES and (key not in latest or stamp >= latest[key][0]):
                latest[key] = (stamp, status)
            if local.date() != day:
                continue
            totals = counts.setdefault(dna, Counter())
            totals["events"] += 1
            totals["verified"] += status == "verified"
            totals["errors"] += status in ERROR_STATUSES
            totals["skip"] += status == "skip"
            totals["blocked"] += status == "blocked"
            action = _text(event.get("action"))
            title = _text(event.get("title"))
            candidates = event.get("candidates")
            if not title and isinstance(candidates, list):
                title = " · ".join(filter(None, map(_text, candidates[:5])))[:500]
            item = dict(time=local.isoformat(), status=status, level=_level(status),
                        result=RESULTS.get(status, status), action=ACTIONS.get(action, action),
                        action_key=action, content=_body(event.get("text")),
                        run_id=_text(event.get("run_id")), slot=_text(event.get("slot")), title=title,
                        reason=_reason(event.get("reason")), target=_text(event.get("target_id")),
                        related=_text(event.get("related_id")))
            heap = logs.setdefault(dna, [])
            push = heappush if len(heap) < LOG_LIMIT else heappushpop
            push(heap, (stamp, index, item))
    return latest, counts, {dna: [row[2] for row in sorted(heap, reverse=True)] for dna, heap in logs.items()}


def activity_bots(accounts: list[dict], path: Path | None, day: date, selected: str) -> tuple[list[dict], bool]:
    latest, counts, logs = {}, {}, {}
    readable = False
    if path:
        try:
            stat = path.stat()
            version = (stat.st_ino, stat.st_size, stat.st_mtime_ns)
            latest, counts, logs = _scan(path, version, day, tuple(_identities(accounts).items()))
            readable = True
        except OSError:
            pass
    bots = []
    days = [day - timedelta(days=i) for i in reversed(range(HISTORY_DAYS))]
    for account in accounts:
        dna = account["dna"]
        bot_id = "dna-" + sha256(dna.encode()).hexdigest()[:16]
        totals = counts.get(dna, Counter())
        entries = logs.get(dna, [])
        last = next((entry for entry in entries if entry["status"] not in NOTES), None)
        level = last["level"] if last else "unknown"
        summary = " · ".join(filter(None, (last["action"], last["result"]))) if last else ""
        step = ("Kiểm tra tác giả và bài đích trước khi gửi lại." if level == "action"
                else "Xem nguyên nhân trong nhật ký hoạt động." if level == "error" else "")
        history = []
        for dt in days:
            recent = latest.get((dna, dt))
            run = "none"
            if recent:
                run = {"error": "failed", "action": "warning", "ok": "ok",
                       "warning": "warning", "unknown": "unknown"}[_level(recent[1])]
                if recent[1] in {"ready", "sending", "candidate_assigned", "planned"}:
                    run = "running"
            history.append({"day": dt.isoformat(), "status": run})
        bot = dict(id=bot_id, dna=dna, day=day.isoformat(), name=f"{dna} · {account['display_name']}",
                   description="Nexora Community", account_type=account.get("type") or "DNA",
                   status=level, status_label=STATUS_LABELS[level], next_step=step,
                   reason=summary or ("Chưa có hoạt động trong ngày." if readable else "Chưa đọc được nhật ký."),
                   last_run={"started_at": last["time"], "summary": last["reason"]} if last else None,
                   metrics=[dict(key=k, label=label, value=totals[k], unit="") for k, label in
                            (("events", "Sự kiện"), ("verified", "Đã xác minh"), ("skip", "Bỏ lượt"), ("blocked", "Bị chặn"), ("errors", "Lỗi"))],
                   history=history, attention=[])
        if bot_id == selected:
            bot["events"] = _with_content(path, dna, entries) if path else []
            bot["event_count"] = totals["events"]
        bots.append(bot)
    return bots, readable
