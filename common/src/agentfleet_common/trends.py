"""What people talk about now, as suggestions for topics. The bot fills them, the owner turns them into topics or drops them.

A suggestion is never written about by itself: only an approved topic in topics.py leads to a post.
"""
from contextlib import closing
import json
import re
import time
from urllib.parse import urlsplit

from .topics import BRIEF, TITLE, _Write, _number, _open, _text, KINDS

SOURCES = ("google", "x", "instagram", "tiktok", "web")
REGIONS = ("US", "VN")
FOCUS = 1000
KEEP = 3 * 86400  # an unused suggestion older than this is no trend any more
RETRY = 3600
SCHEMA = """
CREATE TABLE IF NOT EXISTS trend_settings (id INTEGER PRIMARY KEY CHECK (id=1), active INTEGER NOT NULL, hours INTEGER NOT NULL,
  regions TEXT NOT NULL, focus TEXT NOT NULL, started REAL NOT NULL DEFAULT 0, finished REAL NOT NULL DEFAULT 0, updated REAL NOT NULL DEFAULT 0,
  problem TEXT NOT NULL DEFAULT '');
INSERT OR IGNORE INTO trend_settings (id, active, hours, regions, focus) VALUES (1, 1, 24, 'US,VN',
  'Nghề nail, làm đẹp và tiệm của người Việt tại Mỹ. Đời sống, sức khỏe, lễ hội và tin tức mà cộng đồng người Việt quan tâm.');
CREATE TABLE IF NOT EXISTS trends (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL,
  why TEXT NOT NULL, brief TEXT NOT NULL, urls TEXT NOT NULL, checked INTEGER NOT NULL, found REAL NOT NULL, state TEXT NOT NULL DEFAULT 'new');
"""


def _tables(folder):
    with closing(_open(folder)) as db:
        db.executescript(SCHEMA)


def settings(folder) -> dict:
    _tables(folder)
    with closing(_open(folder)) as db:
        row = db.execute("SELECT * FROM trend_settings").fetchone()
    return dict(active=bool(row["active"]), hours=row["hours"], regions=row["regions"].split(","), focus=row["focus"],
                started=row["started"], finished=row["finished"], updated=row["updated"], problem=row["problem"])


def save_settings(folder, raw) -> None:
    if not isinstance(raw, dict) or raw.keys() != {"active", "hours", "regions", "focus"} or not isinstance(raw["active"], bool):
        raise ValueError("Cài đặt xu hướng không hợp lệ.")
    regions = raw["regions"]
    if not isinstance(regions, list) or not regions or any(region not in REGIONS for region in regions):
        raise ValueError("Hãy chọn ít nhất một khu vực.")
    values = (raw["active"], _number(raw["hours"], "Số giờ giữa hai lần cập nhật", 6, 168),
              ",".join(region for region in REGIONS if region in regions), _text(raw["focus"], "Lĩnh vực quan tâm", FOCUS, lines=True))
    _tables(folder)
    with _Write(folder) as db:
        db.execute("UPDATE trend_settings SET active=?, hours=?, regions=?, focus=?", values)


def view(folder) -> dict:
    now, found = settings(folder), []
    with closing(_open(folder)) as db:
        for row in db.execute("SELECT * FROM trends WHERE state='new' AND found>=? ORDER BY id DESC LIMIT 30", (time.time() - KEEP,)):
            found.append(dict(id=row["id"], title=row["title"], kind=row["kind"], source=row["source"], why=row["why"], brief=row["brief"],
                              urls=json.loads(row["urls"]), checked=bool(row["checked"]), found=row["found"]))
    # A run that died leaves `started` behind; the unit is stopped after five minutes.
    return dict(settings=now, trends=found, running=now["started"] > now["finished"] and time.time() - now["started"] < 330)


def mark(folder, key, action) -> None:
    if action not in ("used", "dismissed"):
        raise ValueError("Yêu cầu không hợp lệ.")
    _tables(folder)
    with _Write(folder) as db:
        if not db.execute("UPDATE trends SET state=? WHERE id=?", (action, key)).rowcount:
            raise KeyError("Không tìm thấy gợi ý.")


def begin(folder, forced=False) -> dict | None:
    """The settings when an update is due or was asked for, else None."""
    found, now = settings(folder), time.time()
    if not forced and (not found["active"] or now - found["updated"] < found["hours"] * 3600 - 600 or now - found["started"] < RETRY - 600):
        return None
    with _Write(folder) as db:
        db.execute("UPDATE trend_settings SET started=?", (now,))
    return found


def known(folder) -> list[str]:
    """Titles suggested lately, whatever became of them."""
    with closing(_open(folder)) as db:
        return [row[0] for row in db.execute("SELECT title FROM trends WHERE found>=? ORDER BY id DESC LIMIT 60", (time.time() - 14 * 86400,))]


def finish(folder, rows, problem="") -> int:
    now, added = time.time(), 0
    with _Write(folder) as db:
        old = {row[0].casefold() for row in db.execute("SELECT title FROM trends WHERE found>=?", (now - 14 * 86400,))}
        for row in rows:
            if row["title"].casefold() not in old:
                old.add(row["title"].casefold())
                added += 1
                db.execute("INSERT INTO trends (title,kind,source,why,brief,urls,checked,found) VALUES (?,?,?,?,?,?,?,?)",
                           (row["title"], row["kind"], row["source"], row["why"], row["brief"], json.dumps(row["urls"]), row["checked"], now))
        db.execute("DELETE FROM trends WHERE found<?", (now - 60 * 86400,))
        db.execute("UPDATE trend_settings SET finished=?, problem=?, updated=CASE WHEN ?='' THEN ? ELSE updated END", (now, problem, problem, now))
    return added


def usable(raw, seen: set[str]) -> list[dict]:
    """The model's suggestions that can be shown. `seen`: links that Google Trends or Google Search gave."""
    found = []
    for row in raw.get("trends", [])[:10] if isinstance(raw, dict) and isinstance(raw.get("trends"), list) else []:
        if not isinstance(row, dict) or row.get("source") not in SOURCES:
            continue
        urls = []
        for url in row["urls"][:5] if isinstance(row.get("urls"), list) else []:
            if isinstance(url, str) and len(url) <= 500 and re.fullmatch(r"https://[^\s\"'<>\\]+", url):
                try:
                    host = urlsplit(url).hostname
                except ValueError:
                    continue
                if host and "." in host and "@" not in urlsplit(url).netloc:
                    urls.append(url)
        try:
            item = dict(title=_text(row.get("title"), "", TITLE), why=_text(row.get("why"), "", 500), brief=_text(row.get("brief"), "", BRIEF, lines=True))
        except ValueError:
            continue
        if urls:  # a claim without a source is no suggestion
            found.append(dict(item, urls=urls, source=row["source"], kind=row["kind"] if row.get("kind") in KINDS else "post",
                              checked=any(url in seen for url in urls)))
    return found
