"""The status rules: one pure function, first match wins. Keep the README table in step."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from .systemd import UnitState
from .timeutil import local_text

ORDER = ("error", "action", "stale", "stopped", "warning", "ok", "unknown")
RECENT_HOURS = 48  # how old an ok may be when a bot declares no stale_after_hours


@dataclass(frozen=True)
class Facts:
    now: datetime
    unreadable: bool = False
    unit: UnitState | None = None
    last_run_status: str | None = None
    last_run_summary: str = ""
    last_run_started: datetime | None = None
    live: bool = True  # False when looking at a past day
    last_activity: datetime | None = None
    stale_after_hours: float | None = None
    action_text: str = ""
    warning_text: str = ""


def _age(delta: timedelta) -> str:
    hours = int(delta.total_seconds() // 3600)
    if hours >= 48:
        return f"{hours // 24} ngày"
    if hours >= 1:
        return f"{hours} giờ"
    return f"{max(1, int(delta.total_seconds() // 60))} phút"


def _interrupted(f: Facts) -> bool:
    """A run still marked running although nothing seems to be running it."""
    if f.last_run_status != "running" or not f.last_run_started:
        return False
    if not f.live:
        return True
    age = f.now - f.last_run_started
    unit = f.unit
    if unit and unit.known:
        busy = unit.running or (unit.active and not unit.name.endswith(".timer"))
        return not busy and age > timedelta(minutes=2)  # unit states are cached for a moment
    return age > timedelta(hours=f.stale_after_hours or 24)


def evaluate(f: Facts) -> tuple[str, str]:
    """Return (status, Vietnamese reason)."""
    unit = f.unit
    age = f.now - f.last_activity if f.last_activity else None
    if f.unreadable:
        return "error", "Dữ liệu hoạt động không đọc được."
    if unit and unit.failed:
        return "error", f"Dịch vụ {unit.name} báo lỗi."
    if f.last_run_status == "failed":
        return "error", f"Lần chạy gần nhất bị lỗi: {f.last_run_summary}" if f.last_run_summary else "Lần chạy gần nhất bị lỗi."
    if f.action_text:
        return "action", f"Cần bạn xử lý: {f.action_text}"
    if age is not None and f.stale_after_hours and age > timedelta(hours=f.stale_after_hours):
        return "stale", f"Không có hoạt động mới đã {_age(age)} (giới hạn {f.stale_after_hours:g} giờ)."
    if unit and unit.stopped:
        timer = unit.name.endswith(".timer")
        since = f" từ {local_text(unit.stopped_at)}" if unit.stopped_at else ""
        if timer and unit.active:
            return "stopped", f"Hẹn giờ {unit.name} không còn lần chạy kế tiếp."
        return "stopped", f"{'Hẹn giờ' if timer else 'Dịch vụ'} {unit.name} đang tắt{since}."
    if _interrupted(f):
        return "warning", "Lần chạy gần nhất không ghi kết thúc, có thể đã bị ngắt giữa chừng."
    if unit and unit.restarts >= 3 and unit.last_run and f.now - unit.last_run < timedelta(minutes=15):
        return "warning", f"Dịch vụ vừa tự khởi động lại, tổng cộng {unit.restarts} lần."
    if f.last_run_status == "warning":
        return "warning", "Lần chạy gần nhất có cảnh báo."
    if f.warning_text:
        return "warning", f"Cảnh báo: {f.warning_text}"
    if f.last_run_status == "running" or (unit and unit.running):
        return "ok", "Đang chạy."
    if unit and unit.active:
        if unit.name.endswith(".timer"):
            return "ok", "Hẹn giờ đang bật."
        return "ok", "Dịch vụ đang chạy."
    limit = timedelta(hours=f.stale_after_hours or RECENT_HOURS)
    if f.last_run_status == "ok" and age is not None and age <= limit:
        return "ok", f"Lần chạy gần nhất thành công ({local_text(f.last_activity)})."
    if unit and unit.succeeded:
        return "ok", "Lần chạy gần nhất của dịch vụ thành công."
    if unit and not unit.known:
        return "unknown", f"Không đọc được trạng thái {unit.name}."
    return "unknown", "Chưa có dữ liệu để đánh giá."


def next_step(status: str, unit: UnitState | None, scope: str, unreadable: bool, hint: str = "") -> str:
    user = "--user " if scope == "user" else ""
    journal = "journalctl --user -u" if scope == "user" else "journalctl -u"
    if unreadable:
        return "Kiểm tra file JSON trong thư mục hoạt động của bot."
    if status == "error":
        if unit and unit.failed:
            target = unit.name[: -len(".timer")] + ".service" if unit.name.endswith(".timer") else unit.name
            return f"Xem log: {journal} {target}"
        return "Mở chi tiết bot và đọc tóm tắt lần chạy lỗi."
    if status == "action":
        return hint or "Mở chi tiết bot để xử lý."
    if status == "stale":
        if unit:
            return f"Kiểm tra lịch chạy: systemctl {user}status {unit.name}"
        return "Kiểm tra lịch chạy của bot."
    if status == "stopped" and unit:
        return f"Xem vì sao dừng trước khi bật lại: {journal} {unit.name}"
    return ""
