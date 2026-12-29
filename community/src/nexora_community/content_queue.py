"""Consume a Bot Hub request while holding the scheduled rotation's runner lock."""

import json
import re
import sqlite3
from contextlib import closing
from hashlib import sha256

from .content_actions import ContentDeferred, apply_content_action


def _apply(root, roster, row):
    slot = row["slot"]
    if not re.fullmatch(r"[0-9]{8}-[0-9]{4}(?:-start)?", slot):
        raise ValueError("invalid_slot")
    path = root / (slot + ".json")
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 2_000_000:
        raise ValueError("invalid_checkpoint")
    state = json.loads(path.read_text(encoding="utf-8"))
    account, = (a for a in roster if a["dna"] == row["dna"])
    entry = state["entries"][row["dna"]]
    draft = entry["draft"]
    # Same canonical snapshot as Bot Hub. Never accept a URL or a session from the queue.
    original = sha256(json.dumps([entry], sort_keys=True).encode()).hexdigest()
    if (state["slot"] != slot or entry["status"] != "verified" or original != row["original"]
            or not account.get("email") or account["email"] != entry.get("actor_email")
            or draft.get("content_id") != row["content_id"]):
        raise ValueError("publication_changed")
    if row["prior_state"] == "edited":
        draft = dict(draft, text=row["current_text"])
    apply_content_action(account, draft, row["content_id"], row["operation"], row["replacement"])


def process_pending(root, roster):
    """Claim at most one change per tick, leave time for scheduled publishing."""
    file = root / "content-actions.sqlite3"
    if file.is_symlink() or not file.is_file():
        return
    with closing(sqlite3.connect(file, timeout=2)) as db:
        db.row_factory = sqlite3.Row
        with db:
            db.execute("BEGIN IMMEDIATE")
            # A previous process may have exited after the remote mutation. No blind retry.
            db.execute("UPDATE actions SET state='failed', replacement='' WHERE state='processing'")
            row = db.execute("SELECT * FROM actions WHERE state='pending' ORDER BY rowid LIMIT 1").fetchone()
            if row is None:
                return
            key = row["dna"], row["slot"], row["revision"]
            db.execute("UPDATE actions SET state='processing' WHERE dna=? AND slot=? AND revision=?", key)
        try:
            _apply(root, roster, row)
            result = "edited" if row["operation"] == "edit" else "withdrawn"
            current = row["replacement"]
        except ContentDeferred:
            with db:
                db.execute("""UPDATE actions SET state='pending'
                              WHERE dna=? AND slot=? AND revision=? AND state='processing'""", key)
            return
        except Exception:
            result, current = "failed", row["current_text"]
        with db:
            db.execute("""UPDATE actions SET state=?, current_text=?, replacement=''
                          WHERE dna=? AND slot=? AND revision=? AND state='processing'""",
                       (result, current, *key))
