"""Reader for the activity files written by bots. Every byte here is untrusted."""

from __future__ import annotations

import json
import math
import os
import re
import stat
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path

from .timeutil import parse_time

MAX_FILE_BYTES = 1024 * 1024
MAX_BOTS = 200
MAX_RUNS = 100
MAX_METRICS = 24
MAX_ATTENTION = 50
MAX_SECTIONS = 10
MAX_COLUMNS = 8
MAX_ROWS = 100
MAX_STALE_HOURS = 24 * 366

BOT_ID = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
UNIT_NAME = re.compile(r"(?!-)[A-Za-z0-9@_.:-]+\.(service|timer)")
DAY_FILE = re.compile(r"(\d{4}-\d{2}-\d{2})\.json")
MISSING = object()  # no file, as opposed to a file that says "null"
RUN_STATUSES = ("ok", "warning", "failed", "running")
LEVELS = ("action", "warning", "info")


def valid_bot_id(value: object) -> bool:
    return isinstance(value, str) and BOT_ID.fullmatch(value) is not None


def valid_unit(value: object) -> bool:
    return isinstance(value, str) and len(value) <= 200 and UNIT_NAME.fullmatch(value) is not None


def valid_day(value: object) -> date | None:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value, re.ASCII):
        return None
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        return None
    return parsed if 2000 <= parsed.year <= 2999 else None


def clean_text(value: str, limit: int) -> str:
    # Lone surrogates cannot be encoded to UTF-8; control characters have no place in a label.
    text = value[: limit * 2].encode("utf-8", "replace").decode("utf-8")
    text = "".join(ch if ch.isprintable() else " " for ch in text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


class _Check:
    """Collects whether anything in one document had to be rejected."""

    def __init__(self) -> None:
        self.bad = False

    def fail(self) -> None:
        self.bad = True

    def text(self, value: object, limit: int, required: bool = False) -> str:
        if value is None and not required:
            return ""
        if not isinstance(value, str):
            self.fail()
            return ""
        result = clean_text(value, limit)
        if required and not result:
            self.fail()
        return result

    def items(self, value: object) -> list:
        if value is None:
            return []
        if not isinstance(value, list):
            self.fail()
            return []
        return value

    def scalar(self, value: object, limit: int) -> str | int | float | None:
        if isinstance(value, str):
            return clean_text(value, limit)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if abs(value) <= 1e15 and math.isfinite(value):
                return value
        self.fail()
        return None


@dataclass
class Meta:
    name: str = ""
    description: str = ""
    schedule: str = ""
    stale_after_hours: float | None = None
    unit: str = ""
    unit_scope: str = "user"
    bad: bool = False


@dataclass
class DayData:
    day: str
    updated_at: datetime | None = None
    runs: list = field(default_factory=list)  # ordered oldest first
    metrics: list = field(default_factory=list)
    attention: list = field(default_factory=list)  # action first
    sections: list = field(default_factory=list)
    bad: bool = False


def _inside(path: str, parent: str) -> bool:
    return os.path.normcase(os.path.dirname(path)) == os.path.normcase(parent)


def _reject_constant(_: str) -> None:
    raise ValueError("non-finite number")


def _read_json(folder: str, name: str) -> tuple[object, bool]:
    """Return (document, unreadable). A missing file or an escaping link is (MISSING, False)."""
    try:
        real = os.path.realpath(os.path.join(folder, name))
        if not _inside(real, folder):
            return MISSING, False
        info = os.stat(real)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            return None, True
        flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
        with os.fdopen(os.open(real, flags | getattr(os, "O_BINARY", 0)), "rb") as handle:
            raw = handle.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            return None, True
        return json.loads(raw.decode("utf-8-sig"), parse_constant=_reject_constant), False
    except FileNotFoundError:
        return MISSING, False
    except (OSError, ValueError, RecursionError):
        return None, True


def _schema_ok(document: object) -> bool:
    return isinstance(document, dict) and type(document.get("schema")) is int and document["schema"] == 1


def bot_folders(root: Path) -> tuple[dict[str, str], bool]:
    """Map bot id -> resolved folder. The flag is False when the root cannot be listed."""
    try:
        real_root = os.path.realpath(root)
        names = sorted(os.listdir(real_root))
    except OSError:
        return {}, False
    folders: dict[str, str] = {}
    for name in names:
        if len(folders) >= MAX_BOTS:
            break
        if not valid_bot_id(name):
            continue
        real = os.path.realpath(os.path.join(real_root, name))
        if _inside(real, real_root) and os.path.isdir(real):
            folders[name] = real
    return folders, True


def day_list(folder: str) -> tuple[list[str], bool]:
    """Days that have a file, oldest first, and whether listing failed."""
    try:
        names = os.listdir(folder)
    except OSError:
        return [], True
    days = []
    for name in names:
        match = DAY_FILE.fullmatch(name)
        if match and valid_day(match.group(1)):
            days.append(match.group(1))
    return sorted(days), False


def read_meta(folder: str, bot_id: str) -> Meta:
    document, unreadable = _read_json(folder, "bot.json")
    if unreadable:
        return Meta(bad=True)
    if document is MISSING:
        return Meta()
    if not _schema_ok(document) or document.get("id") != bot_id:
        return Meta(bad=True)
    check = _Check()
    meta = Meta(
        name=check.text(document.get("name"), 80, required=True),
        description=check.text(document.get("description"), 300),
        schedule=check.text(document.get("schedule"), 80),
    )
    hours = document.get("stale_after_hours")
    if hours is not None:
        if type(hours) in (int, float) and 0 < hours <= MAX_STALE_HOURS:
            meta.stale_after_hours = hours
        else:
            check.fail()
    unit = document.get("unit")
    if unit not in (None, ""):
        if valid_unit(unit):
            meta.unit = unit
        else:
            check.fail()
    scope = document.get("unit_scope", "user")
    if scope in ("user", "system"):
        meta.unit_scope = scope
    else:
        check.fail()
    meta.bad = check.bad
    return meta


def _run(check: _Check, raw: object) -> dict | None:
    if not isinstance(raw, dict) or raw.get("status") not in RUN_STATUSES:
        check.fail()
        return None
    started = parse_time(raw.get("started_at"))
    finished = parse_time(raw.get("finished_at"))
    if started is None or (raw.get("finished_at") is not None and finished is None):
        check.fail()
        return None
    agent = raw.get("agent")
    if isinstance(agent, dict):
        agent = {"vendor": check.text(agent.get("vendor"), 40), "model": check.text(agent.get("model"), 80)}
    elif agent is not None:
        check.fail()
        agent = None
    return {
        "id": check.text(raw.get("id"), 80),
        "started_at": started,
        "finished_at": finished,
        "status": raw["status"],
        "summary": check.text(raw.get("summary"), 500),
        "agent": agent,
    }


def _metric(check: _Check, raw: object) -> dict | None:
    if not isinstance(raw, dict):
        check.fail()
        return None
    value = check.scalar(raw.get("value"), 40)
    label = check.text(raw.get("label"), 60, required=True)
    if value is None or not label:
        return None
    return {
        "key": check.text(raw.get("key"), 60),
        "label": label,
        "value": value,
        "unit": check.text(raw.get("unit"), 16),
    }


def _attention(check: _Check, raw: object) -> dict | None:
    if not isinstance(raw, dict) or raw.get("level") not in LEVELS:
        check.fail()
        return None
    text = check.text(raw.get("text"), 300, required=True)
    if not text:
        return None
    return {"level": raw["level"], "text": text, "hint": check.text(raw.get("hint"), 300)}


def _section(check: _Check, raw: object) -> dict | None:
    if not isinstance(raw, dict):
        check.fail()
        return None
    columns = [check.text(c, 60) for c in check.items(raw.get("columns"))[:MAX_COLUMNS]]
    all_rows = check.items(raw.get("rows"))
    rows = []
    for row in all_rows[:MAX_ROWS]:
        if not isinstance(row, list):
            check.fail()
            continue
        cells = [check.scalar("" if c is None else c, 200) for c in row[: len(columns)]]
        rows.append(["" if c is None else str(c) for c in cells] + [""] * (len(columns) - len(cells)))
    return {
        "title": check.text(raw.get("title"), 80),
        "columns": columns,
        "rows": rows,
        "hidden_rows": max(0, len(all_rows) - MAX_ROWS),
    }


def read_day(folder: str, bot_id: str, day: str) -> DayData | None:
    """None when there is no file for that day."""
    document, unreadable = _read_json(folder, f"{day}.json")
    if unreadable:
        return DayData(day, bad=True)
    if document is MISSING:
        return None
    if not _schema_ok(document) or document.get("bot") != bot_id or document.get("day") != day:
        return DayData(day, bad=True)
    check = _Check()
    data = DayData(day, updated_at=parse_time(document.get("updated_at")))
    if data.updated_at is None:
        check.fail()

    def parsed(key: str, parser) -> list:
        return [item for item in (parser(check, raw) for raw in check.items(document.get(key))) if item]

    # Parse everything, then cap, so a late failure or action item is never the one dropped.
    data.runs = sorted(parsed("runs", _run), key=lambda r: r["started_at"])[-MAX_RUNS:]
    data.attention = sorted(parsed("attention", _attention), key=lambda a: LEVELS.index(a["level"]))[:MAX_ATTENTION]
    data.metrics = parsed("metrics", _metric)[:MAX_METRICS]
    data.sections = [s for s in (_section(check, raw) for raw in check.items(document.get("sections"))[:MAX_SECTIONS]) if s]
    data.bad = check.bad
    return data
