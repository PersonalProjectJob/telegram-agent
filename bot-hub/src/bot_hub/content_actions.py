"""Author-only Community changes. Keep publication history and edits separate."""

import json
import sqlite3
import threading
from hashlib import sha256
from uuid import UUID

from .activity import valid_day
from .community_activity import _body, activity_bots, checkpoint_entry


class ContentError(ValueError):
    def __init__(self, message="Nội dung đã thay đổi. Hãy làm mới nhật ký.", status=409):
        self.status = status
        super().__init__(message)


def _digest(*parts):
    return sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def _published(path, account, event):
    entry = checkpoint_entry(path, account["dna"], event)
    if not entry or not account.get("email") or entry.get("actor_email") != account["email"]:
        return None
    draft = entry["draft"]
    if event["slot"].endswith("-dry") or _body(draft.get("text")) != event["content"]:
        return None
    value = draft.get("content_id")
    try:
        if isinstance(value, str) and UUID(value).int and str(UUID(value)) == value:
            return value, _digest(entry)
    except ValueError:
        return None


class ContentActions:
    """One row per original publication. Each transition invalidates stale dialogs."""

    def __init__(self, demo):
        self.demo = demo
        self.lock = threading.Lock()
        self.db = None

    def close(self):
        with self.lock:
            if self.db is not None:
                self.db.close()
                self.db = None

    def _connect(self, path, create):
        if self.db is None:
            file = path.with_name("content-actions.sqlite3")
            if not self.demo:
                if file.is_symlink():
                    raise OSError("Invalid queue")
                if not create and not file.is_file():
                    return None
                file.touch(mode=0o600, exist_ok=True)
            db = sqlite3.connect(":memory:" if self.demo else file, timeout=2, check_same_thread=False)
            db.row_factory = sqlite3.Row
            db.execute("""CREATE TABLE IF NOT EXISTS actions (
                dna TEXT, slot TEXT, content_id TEXT, original TEXT, current_text TEXT,
                operation TEXT, replacement TEXT, state TEXT, revision INTEGER, prior_state TEXT,
                PRIMARY KEY(dna,slot))""")
            self.db = db
        return self.db

    def _control(self, db, path, account, event):
        dna, slot = account["dna"], event["slot"]
        if self.demo:
            content_id, original = "demo", _digest(event["action_key"], event["title"], event["target"], event["content"])
        else:
            content_id, original = _published(path, account, event) or (None, None)
        row = db.execute("SELECT * FROM actions WHERE dna=? AND slot=?", (dna, slot)).fetchone() if db else None
        state, revision, message = "original", 0, ""
        if not content_id or not slot or not event["content"] or row and row["original"] != original:
            state = "unavailable"
            message = "Chưa xác định được nội dung gốc và tài khoản đã đăng."
        elif row:
            state, revision = row["state"], row["revision"]
            event["content"] = row["current_text"]
            verb = "sửa" if row["operation"] == "edit" else "thu hồi"
            message = {
                "pending": f"Đang chờ bot {verb} trong lần chạy tới.",
                "processing": f"Bot đang {verb} nội dung. Hãy kiểm tra lại trước khi thao tác tiếp.",
                "failed": "Chưa xác nhận được kết quả. Hãy kiểm tra trên Community.",
                "edited": "Đã chỉnh sửa", "withdrawn": "Đã thu hồi",
            }.get(state, "")
        allowed = state in {"original", "edited"}
        event["control"] = dict(version=_digest(dna, slot, event["time"], original, revision, state),
                                minimum=5 if event["action_key"] == "post" else 1,
                                limit=950 if event["action_key"] == "post" else 240,
                                editable=allowed and "[ẩn]" not in event["content"], withdrawable=allowed,
                                state=state, message=message)
        return content_id, original, revision

    def decorate(self, path, accounts, bots):
        roster = {a["dna"]: a for a in accounts}
        for bot in bots:
            for event in bot.get("events", []):
                if event["status"] != "verified" or not event.get("content"):
                    continue
                try:
                    with self.lock:
                        self._control(self._connect(path, False), path, roster[bot["dna"]], event)
                except (sqlite3.Error, OSError):
                    continue  # Keep history readable when the queue is unavailable.

    def submit(self, community, payload, today):
        fields = {"bot", "day", "slot", "version", "operation", "text"}
        if (not isinstance(payload, dict) or payload.keys() != fields
                or not all(isinstance(v, str) for v in payload.values())):
            raise ContentError("Yêu cầu không hợp lệ.", 400)
        day, operation, text = valid_day(payload["day"]), payload["operation"], payload["text"].strip()
        if not day or day > today or operation not in {"edit", "withdraw", "cancel"}:
            raise ContentError("Ngày hoặc thao tác không hợp lệ.", 400)
        path, accounts = community.events_path, community.activity_accounts()
        bots, _ = activity_bots(accounts, path, day, payload["bot"])
        matches = [(b, e) for b in bots for e in b.get("events", [])
                   if e["slot"] == payload["slot"] and e["status"] == "verified" and e.get("content")]
        if len(matches) != 1:
            raise ContentError()
        bot, event = matches[0]
        account = next(a for a in accounts if a["dna"] == bot["dna"])
        with self.lock:
            db = self._connect(path, True)
            with db:
                db.execute("BEGIN IMMEDIATE")
                cid, original, rev = self._control(db, path, account, event)
                control = event["control"]
                if payload["version"] != control["version"]:
                    raise ContentError()
                if operation == "cancel":
                    if text or control["state"] != "pending":
                        raise ContentError()
                    db.execute("""UPDATE actions SET state=prior_state, revision=revision+1, replacement=''
                               WHERE dna=? AND slot=?""", (bot["dna"], event["slot"]))
                    return "Đã hủy yêu cầu."
                if not control["editable" if operation == "edit" else "withdrawable"]:
                    raise ContentError("Không thể thay đổi nội dung này.", 403)
                if operation == "edit":
                    if len(text) < control["minimum"]:
                        raise ContentError(f"Nội dung cần ít nhất {control['minimum']} ký tự.", 400)
                    if (not text or text == event["content"] or len(text) > control["limit"]
                            or text != _body(text) or "[ẩn]" in text or not _valid_text(text)):
                        raise ContentError("Kiểm tra nội dung mới, độ dài và thông tin nhạy cảm.", 400)
                elif text:
                    raise ContentError("Không gửi kèm nội dung khi thu hồi.", 400)
                current, state = event["content"], "pending"
                if self.demo:
                    current, state = text, "edited" if operation == "edit" else "withdrawn"
                db.execute("""INSERT OR REPLACE INTO actions
                           (dna,slot,content_id,original,current_text,operation,replacement,state,revision,prior_state)
                           VALUES (?,?,?,?,?,?,?,?,?,?)""",
                           (bot["dna"], event["slot"], cid, original, current, operation,
                            text if not self.demo else "", state, rev+1, control["state"]))
        if self.demo:
            return "Đã cập nhật nội dung minh họa." if operation == "edit" else "Đã thu hồi nội dung minh họa."
        return "Đã xếp yêu cầu cho lần chạy Community tiếp theo."


def _valid_text(text):
    return all(c == "\n" or c.isprintable() for c in text)
