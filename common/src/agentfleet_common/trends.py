"""What people talk about now, as suggestions for topics. `fill` keeps the owner's list at five topics with them.

A suggestion is never written about by itself: a topic filled in from one waits for the owner, and only an approved topic
in topics.py leads to a post.
"""
from contextlib import closing
import datetime as dt
import json
import re
import time
from urllib.parse import urlsplit

from .topics import BRIEF, SENT, TITLE, VN, _Write, _number, _open, _text, KINDS

SOURCES = ("google", "x", "instagram", "tiktok", "web")
# Google Trends code -> name. The owner picks countries; where the server stands or its IP plays no part.
COUNTRIES = {"US": "Mỹ", "VN": "Việt Nam", "CA": "Canada", "AU": "Úc", "GB": "Anh", "DE": "Đức", "FR": "Pháp", "CZ": "Séc", "PL": "Ba Lan",
             "JP": "Nhật Bản", "KR": "Hàn Quốc", "TW": "Đài Loan", "SG": "Singapore", "TH": "Thái Lan", "MY": "Malaysia",
             "NZ": "New Zealand", "IE": "Ireland", "NL": "Hà Lan", "BE": "Bỉ", "CH": "Thụy Sĩ", "AT": "Áo", "IT": "Ý", "ES": "Tây Ban Nha",
             "PT": "Bồ Đào Nha", "SE": "Thụy Điển", "NO": "Na Uy", "DK": "Đan Mạch", "FI": "Phần Lan", "HU": "Hungary", "UA": "Ukraina", "RU": "Nga",
             "PH": "Philippines", "ID": "Indonesia", "IN": "Ấn Độ", "HK": "Hồng Kông", "KH": "Campuchia", "BR": "Brazil", "MX": "Mexico", "CU": "Cuba"}
MOST = 5  # countries at once; each is a paid call of its own
EACH = 3  # suggestions shown for one country
FOCUS = 1000
KEEP = 3 * 86400  # an unused suggestion older than this is no trend any more
RETRY = 3600
SLOTS = 5  # topics to keep in the list, the owner's own included
SHORT = 3 * 3600  # between searches while the list is short and no suggestion is left
OPEN_DAYS = 7  # a topic filled in from a trend and not used by then is dropped or ends
SCHEMA = """
CREATE TABLE IF NOT EXISTS trend_settings (id INTEGER PRIMARY KEY CHECK (id=1), active INTEGER NOT NULL, hours INTEGER NOT NULL,
  countries TEXT NOT NULL, focus TEXT NOT NULL, started REAL NOT NULL DEFAULT 0, finished REAL NOT NULL DEFAULT 0, updated REAL NOT NULL DEFAULT 0,
  problem TEXT NOT NULL DEFAULT '');
INSERT OR IGNORE INTO trend_settings (id, active, hours, countries, focus) VALUES (1, 1, 24, 'US,VN',
  'Nghề nail, làm đẹp và tiệm của người Việt tại Mỹ. Đời sống, sức khỏe, lễ hội và tin tức mà cộng đồng người Việt quan tâm.');
CREATE TABLE IF NOT EXISTS trends (id INTEGER PRIMARY KEY AUTOINCREMENT, country TEXT NOT NULL, title TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL,
  why TEXT NOT NULL, brief TEXT NOT NULL, urls TEXT NOT NULL, checked INTEGER NOT NULL, found REAL NOT NULL, state TEXT NOT NULL DEFAULT 'new');
"""


def _tables(folder):
    with closing(_open(folder)) as db:
        db.executescript(SCHEMA)


def settings(folder) -> dict:
    _tables(folder)
    with closing(_open(folder)) as db:
        row = db.execute("SELECT * FROM trend_settings").fetchone()
    return dict(active=bool(row["active"]), hours=row["hours"], countries=row["countries"].split(","), focus=row["focus"],
                started=row["started"], finished=row["finished"], updated=row["updated"], problem=row["problem"])


def save_settings(folder, raw) -> None:
    if not isinstance(raw, dict) or raw.keys() != {"active", "hours", "countries", "focus"} or not isinstance(raw["active"], bool):
        raise ValueError("Cài đặt xu hướng không hợp lệ.")
    countries = raw["countries"]
    if (not isinstance(countries, list) or not all(isinstance(code, str) and code in COUNTRIES for code in countries)
            or not 1 <= len(set(countries)) <= MOST):
        raise ValueError(f"Hãy chọn từ 1 đến {MOST} quốc gia.")
    values = (raw["active"], _number(raw["hours"], "Số giờ giữa hai lần cập nhật", 6, 168),
              ",".join(code for code in COUNTRIES if code in countries), _text(raw["focus"], "Lĩnh vực quan tâm", FOCUS, lines=True))
    _tables(folder)
    with _Write(folder) as db:
        db.execute("UPDATE trend_settings SET active=?, hours=?, countries=?, focus=?", values)


def _new(db, countries):
    """The newest unused suggestions of each chosen country, the best first."""
    left, found = dict.fromkeys(countries, EACH), []
    for row in db.execute("SELECT * FROM trends WHERE state='new' AND found>=? ORDER BY found DESC, id", (time.time() - KEEP,)):
        if left.get(row["country"]):
            left[row["country"]] -= 1
            found.append(row)
    return found


def _taken(db) -> int:
    """Topics that still lead, or may lead, to a post. Paused, finished and expired ones and videos leave their place."""
    today = dt.datetime.now(VN).date().isoformat()
    return db.execute(f"""SELECT count(*) FROM topics t WHERE kind='post' AND state IN ('approved','proposed') AND (until='' OR until>=?)
                          AND (SELECT count(*) FROM posts p WHERE p.topic=t.id AND p.state IN {SENT}) < quota""", (today,)).fetchone()[0]


def fill(folder) -> int:
    """Puts suggestions into the list until it holds SLOTS topics, each waiting for the owner. Returns how many are missing."""
    now = settings(folder)
    if not now["active"]:
        return 0
    today = dt.datetime.now(VN).date()
    with _Write(folder) as db:
        db.execute("DELETE FROM topics WHERE state='proposed' AND until!='' AND until<?", (today.isoformat(),))
        missing, rows, turn = SLOTS - _taken(db), [], {}
        titles = {row[0].casefold() for row in db.execute("SELECT title FROM topics")}
        for row in _new(db, now["countries"]):
            if row["kind"] == "post" and row["title"].casefold() not in titles:  # no bot posts videos yet
                turn[row["country"]] = turn.get(row["country"], 0) + 1
                rows.append((turn[row["country"]], row))
        for _, row in sorted(rows, key=lambda one: one[0])[:max(missing, 0)]:  # the countries take turns
            sources = f"\n\nBối cảnh: {row['why']}\nNguồn: {' '.join(json.loads(row['urls']))}"
            db.execute("INSERT INTO topics (kind,title,brief,dnas,quota,until,state,updated,trend) VALUES ('post',?,?,'',1,?,'proposed',?,?)",
                       (row["title"], row["brief"][:max(BRIEF - len(sources), 0)] + sources, (today + dt.timedelta(days=OPEN_DAYS)).isoformat(), time.time(), row["id"]))
            db.execute("UPDATE trends SET state='used' WHERE id=?", (row["id"],))
            missing -= 1
    return max(missing, 0)


def refuse(folder, key) -> bool:
    """The owner turns down a topic that `fill` put in. False when it is another kind of topic."""
    _tables(folder)
    with _Write(folder) as db:
        row = db.execute("SELECT trend FROM topics WHERE id=? AND state='proposed'", (key,)).fetchone()
        if row:
            db.execute("DELETE FROM topics WHERE id=?", (key,))
            db.execute("UPDATE trends SET state='refused' WHERE id=?", (row["trend"],))
    return bool(row)


def refused(folder) -> list[str]:
    with closing(_open(folder)) as db:
        return [row[0] for row in db.execute("SELECT title FROM trends WHERE state='refused' ORDER BY id DESC LIMIT 20")]


def view(folder) -> dict:
    now, found = settings(folder), []
    with closing(_open(folder)) as db:
        taken = _taken(db)
        origin = {row["id"]: row["country"] for row in db.execute("SELECT id, country FROM trends WHERE id IN (SELECT trend FROM topics)")}
        for row in _new(db, now["countries"]):
            found.append(dict(id=row["id"], country=row["country"], title=row["title"], kind=row["kind"], source=row["source"], why=row["why"], brief=row["brief"],
                              urls=json.loads(row["urls"]), checked=bool(row["checked"]), found=row["found"]))
    # A run that died leaves `started` behind; the unit is stopped after five minutes.
    return dict(settings=now, trends=found, taken=taken, slots=SLOTS, origin=origin, countries=COUNTRIES, most=MOST, each=EACH, running=now["started"] > now["finished"] and time.time() - now["started"] < 330)


def mark(folder, key, action) -> None:
    if action not in ("used", "dismissed"):
        raise ValueError("Yêu cầu không hợp lệ.")
    _tables(folder)
    with _Write(folder) as db:
        if not db.execute("UPDATE trends SET state=? WHERE id=?", (action, key)).rowcount:
            raise KeyError("Không tìm thấy gợi ý.")


def begin(folder, forced=False, short=False) -> dict | None:
    """The settings when an update is due or was asked for, else None. `short`: the list lacks topics, so do not wait the full time."""
    found, now = settings(folder), time.time()
    every = min(SHORT, found["hours"] * 3600) if short else found["hours"] * 3600
    if not forced and (not found["active"] or now - found["updated"] < every - 600 or now - found["started"] < RETRY - 600):
        return None
    with _Write(folder) as db:
        db.execute("UPDATE trend_settings SET started=?", (now,))
    return found


def known(folder) -> list[str]:
    """Titles suggested lately, whatever became of them, and the topics there are."""
    with closing(_open(folder)) as db:
        return [row[0] for row in db.execute("SELECT title FROM topics UNION SELECT title FROM (SELECT title FROM trends WHERE found>=? ORDER BY id DESC LIMIT 100)",
                                             (time.time() - 14 * 86400,))]


def finish(folder, rows, problem="", done=None) -> int:
    """`done`: whether the update counts, by default when nothing went wrong. Otherwise it is tried again in an hour."""
    done = not problem if done is None else done
    now, added = time.time(), 0
    with _Write(folder) as db:
        old = {row[0].casefold() for row in db.execute("SELECT title FROM trends WHERE found>=?", (now - 14 * 86400,))}
        for row in rows:
            if row["title"].casefold() not in old:
                old.add(row["title"].casefold())
                added += 1
                db.execute("INSERT INTO trends (country,title,kind,source,why,brief,urls,checked,found) VALUES (?,?,?,?,?,?,?,?,?)",
                           (row["country"], row["title"], row["kind"], row["source"], row["why"], row["brief"], json.dumps(row["urls"]), row["checked"], now))
        db.execute("DELETE FROM trends WHERE found<?", (now - 60 * 86400,))
        db.execute("UPDATE trend_settings SET finished=?, problem=?, updated=CASE WHEN ? THEN ? ELSE updated END", (now, problem, done, now))
    return added


def links(raw) -> list[str]:
    """The plain https links among what a model gave as sources."""
    urls = []
    for url in raw[:5] if isinstance(raw, list) else []:
        if isinstance(url, str) and len(url) <= 500 and re.fullmatch(r"https://[^\s\"'<>\\]+", url):
            try:
                host = urlsplit(url).hostname
            except ValueError:
                continue
            if host and "." in host and "@" not in urlsplit(url).netloc:
                urls.append(url)
    return urls


def usable(raw, seen: set[str], country: str) -> list[dict]:
    """The model's suggestions that can be shown. `seen`: links that Google Trends or Google Search gave."""
    found = []
    for row in raw.get("trends", [])[:10] if isinstance(raw, dict) and isinstance(raw.get("trends"), list) else []:
        if not isinstance(row, dict) or row.get("source") not in SOURCES:
            continue
        urls = links(row.get("urls"))
        try:
            item = dict(title=_text(row.get("title"), "", TITLE), why=_text(row.get("why"), "", 500), brief=_text(row.get("brief"), "", BRIEF, lines=True))
        except ValueError:
            continue
        if urls:  # a claim without a source is no suggestion
            found.append(dict(item, country=country, urls=urls, source=row["source"], kind=row["kind"] if row.get("kind") in KINDS else "post",
                              checked=any(url in seen for url in urls)))
    return found[:EACH]
