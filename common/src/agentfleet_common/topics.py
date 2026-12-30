"""The topics the owner approved for new Community posts, and every post written for them.

Bot Hub writes topics and decisions, the bot writes posts. Both go through this file, so the rule "nothing is posted
without the owner's approval" does not depend on the agent: `claim` is the last step before a post is sent.
"""
from contextlib import closing
import datetime as dt
import json
from pathlib import Path
import re
import shutil
import sqlite3
import time

FILE = "topics.sqlite3"
KINDS = ("post", "video")  # post -> text posts in `posts`; video -> Reel drafts in `reels.sqlite3`
STATES = ("draft", "approved", "paused")  # and "proposed": filled in from a trend by trends.fill, waiting for the owner
TITLE, BRIEF, NOTE = 160, 4000, 300
POST_TITLE, POST_TEXT = 120, 950  # what the Nexora form takes
ATTEMPTS = 3
FEWEST_IMAGES, MOST_IMAGES = 1, 4  # of every post; without one it is not sent
IMAGE = re.compile(r"[0-9a-f]{20}\.jpg")
STALE = 3 * 86400  # sources older than this are looked up again before another post
VN = dt.timezone(dt.timedelta(hours=7))
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK (id=1), review INTEGER NOT NULL, daily INTEGER NOT NULL, gap INTEGER NOT NULL);
INSERT OR IGNORE INTO settings VALUES (1, 1, 3, 4);
CREATE TABLE IF NOT EXISTS topics (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, title TEXT NOT NULL, brief TEXT NOT NULL,
  dnas TEXT NOT NULL, quota INTEGER NOT NULL, until TEXT NOT NULL, state TEXT NOT NULL, updated REAL NOT NULL, trend INTEGER NOT NULL DEFAULT 0,
  facts TEXT NOT NULL DEFAULT '[]', sought REAL NOT NULL DEFAULT 0, tries INTEGER NOT NULL DEFAULT 0, trouble TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS posts (id INTEGER PRIMARY KEY AUTOINCREMENT, topic INTEGER NOT NULL, topic_title TEXT NOT NULL, dna TEXT NOT NULL,
  title TEXT NOT NULL, text TEXT NOT NULL, category TEXT NOT NULL, state TEXT NOT NULL, auto INTEGER NOT NULL, created REAL NOT NULL,
  sent REAL, attempts INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '');
"""
ADDED = {"trend": "INTEGER NOT NULL DEFAULT 0", "facts": "TEXT NOT NULL DEFAULT '[]'", "sought": "REAL NOT NULL DEFAULT 0",
         "tries": "INTEGER NOT NULL DEFAULT 0", "trouble": "TEXT NOT NULL DEFAULT ''"}  # columns that older files lack
# Pictures of a post: [{file, caption}], failed attempts to draw them, why, and how often the owner asked for others.
DRAWN = {"images": "TEXT NOT NULL DEFAULT '[]'", "draws": "INTEGER NOT NULL DEFAULT 0", "draw_trouble": "TEXT NOT NULL DEFAULT ''",
         "drawn": "INTEGER NOT NULL DEFAULT 0"}
# A topic of the owner is written about only from `facts`, each with its source. One from a trend has its sources in the brief.
# Post states: waiting (for the owner), approved, sending, published, uncertain (sent, not confirmed), rejected, failed.
SENT = "('sending','published','uncertain')"


def _open(folder: Path) -> sqlite3.Connection:
    path = Path(folder) / FILE
    fresh = not path.exists()
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        if fresh:
            path.chmod(0o600)
        db.executescript(SCHEMA)
        for table, columns in (("topics", ADDED), ("posts", DRAWN)):
            for name in columns.keys() - {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}:
                try:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {columns[name]}")
                except sqlite3.OperationalError as error:
                    if "duplicate column" not in str(error):  # the bot or the Hub added it a moment ago
                        raise
    except BaseException:
        db.close()
        raise
    return db


class _Write:
    """One immediate transaction, so that the Hub and the bot never decide on the same row at once."""

    def __init__(self, folder):
        self.db = _open(folder)

    def __enter__(self):
        try:
            self.db.execute("BEGIN IMMEDIATE")
        except BaseException:
            self.db.close()
            raise
        return self.db

    def __exit__(self, kind, *_):
        try:
            self.db.execute("ROLLBACK" if kind else "COMMIT")
        finally:
            self.db.close()


def _text(value, name, longest, lines=False, empty=False):
    value = value.replace("\r\n", "\n").strip() if isinstance(value, str) else ""
    if not lines:
        value = " ".join(value.split())
    if (not value and not empty) or len(value) > longest or "\0" in value:
        raise ValueError(f"{name} cần từ {0 if empty else 1} đến {longest} ký tự.")
    return value


def _number(value, name, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{name} phải là số từ {low} đến {high}.")
    return value


def _names(row):
    return [name for name in row["dnas"].split("\n") if name]


def _settings(db):
    row = db.execute("SELECT * FROM settings").fetchone()
    return dict(review=bool(row["review"]), daily=row["daily"], gap=row["gap"])


def _today(now):
    return dt.datetime.fromtimestamp(now, VN)


def _wait(db, now):
    """Why no new post may be sent now, or an empty string."""
    limits, today = _settings(db), _today(now)
    start = today.replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    if db.execute(f"SELECT count(*) FROM posts WHERE state IN {SENT} AND sent>=?", (start,)).fetchone()[0] >= limits["daily"]:
        return "Đã đủ số bài mới trong ngày"
    last = db.execute(f"SELECT max(sent) FROM posts WHERE state IN {SENT}").fetchone()[0]
    if last is not None and now - last < limits["gap"] * 3600:
        return f"Chưa đủ {limits['gap']} giờ từ bài mới gần nhất"
    return ""


def _post(row) -> dict:
    return dict(row, images=json.loads(row["images"]))


def view(folder, video_counts: dict[int, dict[str, int]] | None = None) -> dict:
    with closing(_open(folder)) as db:
        today = _today(time.time()).date().isoformat()
        found = []
        v_map = video_counts or {}
        for row in db.execute("SELECT * FROM topics ORDER BY id DESC"):
            if row["kind"] == "video" and row["id"] in v_map:
                vc = v_map[row["id"]]
                published = int(vc.get("published", 0))
                waiting = int(vc.get("waiting", 0))
                approved = int(vc.get("approved", 0))
            else:
                counts = dict(db.execute("SELECT state, count(*) FROM posts WHERE topic=? GROUP BY state", (row["id"],)).fetchall())
                published = counts.get("published", 0) + counts.get("uncertain", 0) + counts.get("sending", 0)
                waiting = counts.get("waiting", 0)
                approved = counts.get("approved", 0)
            found.append(dict(id=row["id"], kind=row["kind"], title=row["title"], brief=row["brief"], dnas=_names(row), quota=row["quota"],
                              until=row["until"], state=row["state"], trend=row["trend"], facts=json.loads(row["facts"]), trouble=row["trouble"],
                              gave_up=row["tries"] >= ATTEMPTS, published=published, waiting=waiting,
                              approved=approved, full=published >= row["quota"], expired=bool(row["until"]) and row["until"] < today))
        fields = "id, topic, topic_title, dna, title, text, category, state, auto, created, sent, note, images, draw_trouble, draws"
        posts = [_post(row) for state in ("state IN ('waiting','approved','sending') ORDER BY id", "state NOT IN ('waiting','approved','sending') ORDER BY id DESC LIMIT 20")
                 for row in db.execute(f"SELECT {fields} FROM posts WHERE {state}")]
        return dict(settings=_settings(db), topics=found, posts=posts, wait=_wait(db, time.time()))


def save_settings(folder, raw) -> None:
    if not isinstance(raw, dict) or raw.keys() != {"review", "daily", "gap"} or not isinstance(raw["review"], bool):
        raise ValueError("Cài đặt đăng bài không hợp lệ.")
    daily, gap = _number(raw["daily"], "Số bài mỗi ngày", 1, 24), _number(raw["gap"], "Số giờ giữa hai bài", 0, 72)
    with _Write(folder) as db:
        db.execute("UPDATE settings SET review=?, daily=?, gap=?", (raw["review"], daily, gap))
        if raw["review"]:  # written while no approval was needed and not sent yet
            db.execute("UPDATE posts SET state='waiting', auto=0 WHERE state='approved' AND auto=1")


def save_topic(folder, raw, known, key=None) -> int:
    """`known`: the personas there are. Without a key a new topic."""
    if not isinstance(raw, dict) or raw.keys() != {"kind", "title", "brief", "dnas", "quota", "until", "state"}:
        raise ValueError("Dữ liệu chủ đề không hợp lệ.")
    if raw["kind"] not in KINDS or raw["state"] not in (*STATES, *(("proposed",) if key is not None else ())):
        raise ValueError("Loại hoặc trạng thái chủ đề không hợp lệ.")
    names = raw["dnas"]
    if not isinstance(names, list) or not all(isinstance(name, str) and name in known for name in names):
        raise ValueError("Danh sách DNA có tên không còn trong Personas.")
    until = raw["until"]
    try:
        if until != "" and dt.date.fromisoformat(until).isoformat() != until:
            raise ValueError
    except (TypeError, ValueError):
        raise ValueError("Hạn đăng không hợp lệ.") from None
    values = (raw["kind"], _text(raw["title"], "Chủ đề", TITLE), _text(raw["brief"], "Yêu cầu", BRIEF, lines=True, empty=True),
              "\n".join(dict.fromkeys(names)), _number(raw["quota"], "Số bài", 1, 50), until, raw["state"], time.time())
    with _Write(folder) as db:
        if key is None:
            return db.execute("INSERT INTO topics (kind,title,brief,dnas,quota,until,state,updated) VALUES (?,?,?,?,?,?,?,?)", values).lastrowid
        # Sources belong to the subject and the requirements as they were.
        db.execute("UPDATE topics SET facts='[]', sought=0, tries=0, trouble='' WHERE id=? AND (title!=? OR brief!=?)", (key, values[1], values[2]))
        if not db.execute("UPDATE topics SET kind=?,title=?,brief=?,dnas=?,quota=?,until=?,state=?,updated=? WHERE id=?", (*values, key)).rowcount:
            raise KeyError("Không tìm thấy chủ đề.")
        return key


def delete_topic(folder, key) -> None:
    with _Write(folder) as db:
        if not db.execute("DELETE FROM topics WHERE id=?", (key,)).rowcount:
            raise KeyError("Không tìm thấy chủ đề.")
        db.execute("UPDATE posts SET state='rejected', note='Chủ đề đã bị xóa' WHERE topic=? AND state IN ('waiting','approved')", (key,))


def decide(folder, key, raw) -> str:
    """The owner's word on one post: approve it, as written or changed, or reject it."""
    if not isinstance(raw, dict) or raw.keys() != {"action", "title", "text", "note"} or raw["action"] not in ("approve", "reject"):
        raise ValueError("Yêu cầu duyệt không hợp lệ.")
    approve = raw["action"] == "approve"
    note = _text(raw["note"], "Lý do", NOTE, empty=True)
    if approve:
        title, text = _text(raw["title"], "Tiêu đề", POST_TITLE), _text(raw["text"], "Nội dung", POST_TEXT, lines=True)
    with _Write(folder) as db:
        row = db.execute("SELECT state, images FROM posts WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError("Không tìm thấy bài.")
        if approve and row["images"] == "[]":
            raise ValueError("Bài chưa có hình minh họa. Hãy đợi hình hoặc bấm Tạo lại hình.")
        if row["state"] not in ("waiting", "approved", *(("failed",) if approve else ())):
            raise ValueError("Bài này đã được gửi hoặc đã xử lý. Hãy tải lại trang.")
        if approve:
            db.execute("UPDATE posts SET state='approved', auto=0, attempts=0, title=?, text=?, note='' WHERE id=?", (title, text, key))
        else:
            db.execute("UPDATE posts SET state='rejected', note=? WHERE id=?", (note, key))
    return "approved" if approve else "rejected"


def image_path(folder, key: int, name: str) -> Path:
    if not IMAGE.fullmatch(name):
        raise ValueError("Tên hình không hợp lệ.")
    return Path(folder) / "post-images" / str(int(key)) / name


def unillustrated(folder) -> list[dict]:
    with closing(_open(folder)) as db:
        return [dict(row) for row in db.execute("""SELECT id, dna, title, text, drawn FROM posts
            WHERE state IN ('waiting','approved') AND images='[]' AND draws<? ORDER BY id""", (ATTEMPTS,))]


def illustrated(folder, post: dict, images: list[dict], trouble: str = "") -> None:
    """Keeps the pictures of a post, unless its text or the owner's wish changed meanwhile."""
    same = (post["id"], post["title"], post["text"], post["drawn"])
    where = "WHERE id=? AND title=? AND text=? AND drawn=? AND state IN ('waiting','approved')"
    with _Write(folder) as db:
        if images:
            # Approved by the owner before there were pictures: they have not seen these yet.
            db.execute("UPDATE posts SET images=?, draws=0, draw_trouble='', state=CASE WHEN auto=1 THEN state ELSE 'waiting' END " + where,
                       (json.dumps(images[:MOST_IMAGES], ensure_ascii=False), *same))
        else:
            db.execute("UPDATE posts SET draws=draws+1, draw_trouble=? " + where, (trouble, *same))


def change_images(folder, key, raw) -> str:
    """The owner wants other pictures, or one of them gone."""
    if not isinstance(raw, dict) or raw not in ({"action": "redraw"}, {"action": "drop", "file": raw.get("file")}):
        raise ValueError("Yêu cầu về hình không hợp lệ.")
    with _Write(folder) as db:
        row = db.execute("SELECT state, images FROM posts WHERE id=?", (key,)).fetchone()
        if row is None:
            raise KeyError("Không tìm thấy bài.")
        if row["state"] not in ("waiting", "approved"):
            raise ValueError("Bài này đã được gửi hoặc đã xử lý. Hãy tải lại trang.")
        if raw["action"] == "redraw":
            db.execute("UPDATE posts SET images='[]', draws=0, draw_trouble='', drawn=drawn+1 WHERE id=?", (key,))
            return "Tạo lại hình của bài"
        images = json.loads(row["images"])
        left = [image for image in images if image["file"] != raw["file"]]
        if len(left) == len(images):
            raise ValueError("Hình này không còn trong bài. Hãy tải lại trang.")
        if len(left) < FEWEST_IMAGES:
            raise ValueError(f"Mỗi bài cần ít nhất {FEWEST_IMAGES} hình. Hãy bấm Tạo lại hình.")
        db.execute("UPDATE posts SET images=? WHERE id=?", (json.dumps(left, ensure_ascii=False), key))
        return "Bỏ một hình của bài"


def tidy_images(folder) -> None:
    """Deletes pictures nobody needs: of rejected posts, and of posts sent more than 30 days ago."""
    root = Path(folder) / "post-images"
    with closing(_open(folder)) as db:
        gone = [row["id"] for row in db.execute("SELECT id FROM posts WHERE state='rejected' OR state='published' AND sent<?", (time.time() - 30 * 86400,))]
    for key in gone:
        shutil.rmtree(root / str(key), ignore_errors=True)


def _open_topics(db, now):
    today = _today(now).date().isoformat()
    return db.execute("""SELECT t.*, (SELECT count(*) FROM posts p WHERE p.topic=t.id AND p.state NOT IN ('rejected','failed')) AS used
                         FROM topics t WHERE kind='post' AND state='approved' AND (until='' OR until>=?) ORDER BY id""", (today,)).fetchall()


def _video_used_counts(folder: Path) -> dict[int, int]:
    reels_db = Path(folder) / "reels" / "reels.sqlite3"
    if not reels_db.is_file():
        return {}
    try:
        with closing(sqlite3.connect(reels_db, timeout=5)) as db:
            rows = db.execute(
                "SELECT topic_id, COUNT(*) FROM reels WHERE topic_id IS NOT NULL AND status NOT IN ('rejected','generation_failed') GROUP BY topic_id"
            ).fetchall()
        return {int(row[0]): int(row[1]) for row in rows}
    except (OSError, sqlite3.Error, ValueError):
        return {}


def get_topic(folder, key: int) -> dict | None:
    """Return one topic row by id (any kind/state), or None if deleted."""
    if type(key) is not int or key <= 0:
        return None
    with closing(_open(folder)) as db:
        row = db.execute("SELECT * FROM topics WHERE id=?", (key,)).fetchone()
        if row is None:
            return None
        return dict(
            id=row["id"],
            kind=row["kind"],
            title=row["title"],
            brief=row["brief"],
            dnas=_names(row),
            quota=row["quota"],
            until=row["until"],
            state=row["state"],
            trend=row["trend"],
            facts=json.loads(row["facts"]),
            trouble=row["trouble"],
            gave_up=row["tries"] >= ATTEMPTS,
        )


def offer_video(
    folder,
    *,
    used_by_topic: dict[int, int] | None = None,
    rejected_by_topic: dict[int, list[str]] | None = None,
    require_sources: bool = True,
    now=None,
) -> list[dict]:
    """Approved `kind='video'` topics with remaining quota, unexpired, and verified sources when required."""
    now = time.time() if now is None else now
    today = _today(now).date().isoformat()
    used_map = used_by_topic if used_by_topic is not None else _video_used_counts(Path(folder))
    rej_map = rejected_by_topic or {}
    with closing(_open(folder)) as db:
        rows = db.execute(
            "SELECT * FROM topics WHERE kind='video' AND state='approved' AND (until='' OR until>=?) ORDER BY id",
            (today,),
        ).fetchall()
    offered = []
    for row in rows:
        used = int(used_map.get(row["id"], 0))
        if used >= row["quota"]:
            continue
        if require_sources and not (row["trend"] or row["facts"] != "[]"):
            continue
        offered.append(dict(
            id=row["id"],
            title=row["title"],
            brief=row["brief"],
            dnas=_names(row),
            quota=row["quota"],
            used=used,
            until=row["until"],
            trend=row["trend"],
            facts=json.loads(row["facts"]),
            rejected=list(rej_map.get(row["id"], ()))[:3],
        ))
    return offered


def offer(folder, now=None) -> list[dict]:
    """Topics a new post may be written for now. Empty: no new post in this round."""
    now = time.time() if now is None else now
    with closing(_open(folder)) as db:
        limits = _settings(db)
        start = _today(now).replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        sent = db.execute(f"SELECT count(*) FROM posts WHERE state IN {SENT} AND sent>=?", (start,)).fetchone()[0]
        open_posts = db.execute("SELECT count(*) FROM posts WHERE state IN ('waiting','approved')").fetchone()[0]
        if sent + open_posts >= limits["daily"] or not limits["review"] and _wait(db, now):
            return []
        return [dict(id=row["id"], title=row["title"], brief=row["brief"], dnas=_names(row), facts=json.loads(row["facts"]),
                     rejected=[f"{old['title']}: {old['note']}" for old in db.execute(
                         "SELECT title, note FROM posts WHERE topic=? AND state='rejected' AND note!='' ORDER BY id DESC LIMIT 3", (row["id"],))])
                for row in _open_topics(db, now) if row["used"] < row["quota"] and (row["trend"] or row["facts"] != "[]")]


def unsourced(folder, *, video_used: dict[int, int] | None = None) -> list[dict]:
    """The owner's approved topics (post or video) that still have quota and have no sources, or old ones."""
    now = time.time()
    today = _today(now).date().isoformat()
    v_used = video_used if video_used is not None else _video_used_counts(Path(folder))
    with closing(_open(folder)) as db:
        rows = db.execute(
            """SELECT t.*, (SELECT count(*) FROM posts p WHERE p.topic=t.id AND p.state NOT IN ('rejected','failed')) AS post_used
               FROM topics t WHERE kind IN ('post','video') AND state='approved' AND trend=0
               AND (until='' OR until>=?) AND tries<? AND ? - sought > ? ORDER BY id""",
            (today, ATTEMPTS, now, STALE),
        ).fetchall()
    found = []
    for row in rows:
        used = int(v_used.get(row["id"], 0)) if row["kind"] == "video" else int(row["post_used"])
        if used < row["quota"]:
            found.append(dict(id=row["id"], kind=row["kind"], title=row["title"], brief=row["brief"]))
    return found


def source(folder, topic, facts, trouble="") -> None:
    """Keeps what was found for a topic, unless the owner changed it meanwhile. Without facts the older ones stay."""
    with _Write(folder) as db:
        if facts:
            db.execute("UPDATE topics SET facts=?, sought=?, tries=0, trouble='' WHERE id=? AND title=? AND brief=?",
                       (json.dumps(facts, ensure_ascii=False), time.time(), topic["id"], topic["title"], topic["brief"]))
        else:
            db.execute("UPDATE topics SET tries=tries+1, trouble=? WHERE id=? AND title=? AND brief=?", (trouble, topic["id"], topic["title"], topic["brief"]))


def seek_again(folder, key) -> None:
    """The owner asks for another search."""
    with _Write(folder) as db:
        if not db.execute("UPDATE topics SET sought=0, tries=0, trouble='' WHERE id=? AND trend=0", (key,)).rowcount:
            raise KeyError("Không tìm thấy chủ đề.")


def written(folder) -> list[dict]:
    """Earlier posts, for the duplicate check."""
    with closing(_open(folder)) as db:
        return [dict(row) for row in db.execute(
            "SELECT dna, title, title || char(10) || text AS text FROM posts WHERE state NOT IN ('rejected','failed') ORDER BY id DESC LIMIT 30")]


def add(folder, topic, dna, title, text, category) -> tuple[int, str]:
    """Keeps a checked post. `waiting` for the owner, or `approved` when the switch lets checked posts through."""
    with _Write(folder) as db:
        row = next((row for row in _open_topics(db, time.time()) if row["id"] == topic), None)
        if row is None or row["used"] >= row["quota"]:
            raise RuntimeError("Chủ đề không còn được duyệt hoặc đã đủ bài")
        state = "waiting" if _settings(db)["review"] else "approved"
        key = db.execute("INSERT INTO posts (topic,topic_title,dna,title,text,category,state,auto,created) VALUES (?,?,?,?,?,?,?,?,?)",
                         (topic, row["title"], dna, title, text, category, state, state == "approved", time.time())).lastrowid
        return key, state


def due(folder, dnas, now=None) -> dict | None:
    """The oldest approved post one of these personas may send now."""
    now = time.time() if now is None else now
    with closing(_open(folder)) as db:
        if _wait(db, now):
            return None
        for row in db.execute("SELECT p.* FROM posts p JOIN topics t ON t.id=p.topic WHERE p.state='approved' AND t.state='approved' AND p.images!='[]' ORDER BY p.id"):
            if row["dna"] in dnas:
                return _post(row)
    return None


def claim(folder, key, title, text, images, now=None) -> str:
    """The last step before sending. An empty string allows it, anything else is the reason to hold it."""
    now = time.time() if now is None else now
    with _Write(folder) as db:
        row = db.execute("SELECT p.*, t.state AS topic_state FROM posts p LEFT JOIN topics t ON t.id=p.topic WHERE p.id=?", (key,)).fetchone()
        if row is None or row["state"] != "approved" or row["auto"] and _settings(db)["review"]:
            return "Bài chưa được OWNER duyệt"
        if row["topic_state"] != "approved":
            return "Chủ đề đang tạm dừng"
        if not FEWEST_IMAGES <= len(images) <= MOST_IMAGES:
            return "Bài chưa có hình minh họa"
        if (row["title"], row["text"], [image["file"] for image in json.loads(row["images"])]) != (title, text, images):
            return "OWNER đã sửa bài, bản mới sẽ gửi ở lượt sau"
        reason = _wait(db, now)
        if not reason:
            db.execute("UPDATE posts SET state='sending', sent=? WHERE id=?", (now, key))
        return reason


def refused(folder, key, note) -> None:
    """Nexora's own form held the post back, so nothing was sent. It takes no place in the day and the owner may approve it again."""
    with _Write(folder) as db:
        db.execute("UPDATE posts SET state='failed', sent=NULL, note=? WHERE id=? AND state='sending'", (str(note)[:NOTE], key))


def settle(folder, key, status) -> None:
    """What became of a post, from the status of its persona."""
    with _Write(folder) as db:
        if status in ("verified", "already_present"):
            db.execute("UPDATE posts SET state='published', sent=coalesce(sent,?) WHERE id=? AND state IN ('approved','sending','uncertain')", (time.time(), key))
        elif status == "reconcile_required":
            db.execute("UPDATE posts SET state='uncertain' WHERE id=? AND state='sending'", (key,))
        elif status in ("publish_error", "identity_error", "target_unavailable"):  # nothing was sent; try again in a later round
            db.execute("UPDATE posts SET attempts=attempts+1 WHERE id=? AND state='approved'", (key,))
            db.execute("UPDATE posts SET state='failed', note='Không gửi được sau nhiều lần thử' WHERE id=? AND state='approved' AND attempts>=?", (key, ATTEMPTS))
