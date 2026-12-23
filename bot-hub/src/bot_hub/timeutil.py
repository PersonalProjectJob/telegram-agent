from __future__ import annotations

from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo

    VN = ZoneInfo("Asia/Ho_Chi_Minh")
except (ImportError, KeyError, ValueError):  # no tz database; Vietnam has no DST
    VN = timezone(timedelta(hours=7), "Asia/Ho_Chi_Minh")


def parse_time(value: object) -> datetime | None:
    """Parse an ISO-8601 timestamp that carries a timezone, else None."""
    if not isinstance(value, str) or len(value) > 40:
        return None
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None or not 2000 <= moment.year <= 2999:
        return None
    return moment.astimezone(timezone.utc)


def iso(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def local_text(moment: datetime | None) -> str:
    return moment.astimezone(VN).strftime("%H:%M %d/%m") if moment else "chưa rõ"
