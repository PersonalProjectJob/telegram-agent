"""Local storage, SQLite index, and crash-safe state machine for Nexora Community Reels.

Layout under `<prod_dir>/reels/`:
  reels.sqlite3
  items/YYYY-MM/<YYYYMMDD-HHMM>-<dna_slug>-<6hex>/
      video.mp4
      poster.jpg
      meta.json
      ux-report.json
      publish-proof.png | ux-error-<step>.png

Design invariants:
- No video is paid for until an Admin approves its script (`queued` -> `script_review` -> `ready`).
- No Reel is ever published until an Admin explicitly approves it (`pending_review` -> `approved`).
- Approval binds the exact `video_sha256`; any tampering or missing media blocks publishing.
- A crash during `publishing` transitions to `reconcile_required` (never blind retry).
- Every path access validates `reel_id`, resolves inside `items/`, and refuses symlinks.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import shutil
import sqlite3
import tempfile
import unicodedata
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

VN = timezone(timedelta(hours=7))

STATUSES = frozenset({
    "queued",         # the script is to be written, or written again
    "script_review",  # the owner reads the script
    "ready",          # the owner approved the script, the video is to be made
    "generating",
    "pending_review",
    "approved",
    "publishing",
    "published",
    "rejected",
    "generation_failed",
    "publish_failed",
    "reconcile_required",
})
PROTECTED_FROM_PRUNE = frozenset({
    "queued",
    "script_review",
    "ready",
    "generating",
    "pending_review",
    "approved",
    "publishing",
    "reconcile_required",
})
ACTIVE_WORKER_STATES = frozenset({"generating", "publishing"})

REEL_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{4}-[a-z0-9](?:[a-z0-9-]{0,22}[a-z0-9])?-[0-9a-f]{6}$")
ERROR_STEP_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
ERROR_SCREENSHOT_RE = re.compile(r"^ux-error-[a-z0-9_-]{1,40}\.png$")

MAX_VIDEO_BYTES = 100 * 1024 * 1024  # 100 MiB
MAX_POSTER_BYTES = 2 * 1024 * 1024   # 2 MiB
MAX_PROOF_BYTES = 10 * 1024 * 1024   # 10 MiB
COPY_CHUNK = 64 * 1024

TITLE_MAX = 150
CAPTION_MAX = 2000
HASHTAGS_MAX = 300
TOPIC_MAX = 300
ANGLE_MAX = 400
NOTE_MAX = 500
REQUEST_MAX = 2000
PLACES = ("story", "reel")  # where the clip goes; '' is from before there was a choice and means reel
VIDEO_PROMPT_MIN, VIDEO_PROMPT_MAX = 20, 1250
ERROR_MAX = 500

ARTIFACT_FILENAMES = {
    "video": "video.mp4",
    "poster": "poster.jpg",
    "meta": "meta.json",
    "ux_report": "ux-report.json",
    "proof": "publish-proof.png",
}

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS reels (
    id                 TEXT PRIMARY KEY,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    dna                TEXT NOT NULL,
    actor_email        TEXT NOT NULL,
    slot               TEXT NOT NULL,
    topic_id           INTEGER,
    topic_source       TEXT NOT NULL,
    angle              TEXT NOT NULL DEFAULT '',
    title              TEXT NOT NULL DEFAULT '',
    caption            TEXT NOT NULL DEFAULT '',
    hashtags           TEXT NOT NULL DEFAULT '',
    status             TEXT NOT NULL,
    revision           INTEGER NOT NULL DEFAULT 1,
    rel_dir            TEXT NOT NULL,
    video_sha256       TEXT NOT NULL DEFAULT '',
    video_bytes        INTEGER NOT NULL DEFAULT 0,
    duration_sec       REAL NOT NULL DEFAULT 0,
    provider           TEXT NOT NULL DEFAULT '',
    model              TEXT NOT NULL DEFAULT '',
    estimated_usd      REAL,
    review_note        TEXT NOT NULL DEFAULT '',
    approved_at        TEXT,
    published_at       TEXT,
    published_id       TEXT NOT NULL DEFAULT '',
    published_url      TEXT NOT NULL DEFAULT '',
    error_reason       TEXT NOT NULL DEFAULT '',
    error_screenshot   TEXT NOT NULL DEFAULT '',
    ux_status          TEXT NOT NULL DEFAULT '',
    media_pruned       INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_reels_status_created ON reels(status, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_reels_dna_created ON reels(dna, created_at DESC);
"""


class ReelStoreError(ValueError):
    """Domain error with an HTTP status code for Bot Hub callers."""

    def __init__(self, message: str, status: int = 400) -> None:
        self.status = status
        super().__init__(message)


def now_vn(now: datetime | None = None) -> datetime:
    current = now if now is not None else datetime.now(VN)
    if current.tzinfo is None:
        return current.replace(tzinfo=VN)
    return current.astimezone(VN)


def slugify_dna(dna: str) -> str:
    text = str(dna or "").replace("đ", "d").replace("Đ", "d")
    normalized = unicodedata.normalize("NFKD", text)
    ascii_text = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    slug = slug[:24].strip("-")
    return slug or "dna"


def make_reel_id(dna: str, now: datetime | None = None) -> str:
    stamp = now_vn(now).strftime("%Y%m%d-%H%M")
    return f"{stamp}-{slugify_dna(dna)}-{secrets.token_hex(3)}"


def validate_reel_id(reel_id: object) -> str:
    if not isinstance(reel_id, str) or not REEL_ID_RE.fullmatch(reel_id):
        raise ReelStoreError("Mã Reel không hợp lệ.", status=400)
    return reel_id


def _clean_text(value: object, label: str, limit: int, *, required: bool = False, multiline: bool = False) -> str:
    if value is None:
        if required:
            raise ReelStoreError(f"{label} không được để trống.", status=400)
        return ""
    if not isinstance(value, str):
        raise ReelStoreError(f"{label} phải là chuỗi.", status=400)
    if "\0" in value:
        raise ReelStoreError(f"{label} chứa ký tự không hợp lệ.", status=400)
    if multiline:
        text = value.replace("\r\n", "\n").replace("\r", "\n")
        text = "".join(ch if ch == "\n" or ch.isprintable() else " " for ch in text).strip()
    else:
        text = "".join(ch if ch.isprintable() else " " for ch in value)
        text = " ".join(text.split())
    if required and not text:
        raise ReelStoreError(f"{label} không được để trống.", status=400)
    if len(text) > limit:
        raise ReelStoreError(f"{label} tối đa {limit} ký tự.", status=400)
    return text


def _chmod_best_effort(path: Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def _refuse_symlink(path: Path, *, stop_at: Path | None = None) -> None:
    cur = path
    boundary = stop_at.resolve() if stop_at is not None else None
    while True:
        if cur.is_symlink():
            raise ReelStoreError("Không cho phép truy cập symlink trong thư mục lưu trữ Reel.", status=400)
        if boundary is not None:
            try:
                if cur.resolve() == boundary:
                    break
            except OSError:
                break
        if cur.parent == cur:
            break
        cur = cur.parent


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _chmod_best_effort(path.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        _chmod_best_effort(Path(tmp), 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def sha256_file(path: Path) -> tuple[str, int]:
    if path.is_symlink() or not path.is_file():
        raise ReelStoreError("Không tìm thấy tệp dữ liệu hợp lệ.", status=404)
    digest = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(COPY_CHUNK):
            digest.update(chunk)
            total += len(chunk)
    return digest.hexdigest(), total


def _atomic_copy_file(src: Path, dst: Path, *, max_bytes: int, label: str) -> tuple[str, int]:
    src_path = Path(src)
    if src_path.is_symlink() or not src_path.is_file():
        raise ReelStoreError(f"Tệp {label} không tồn tại hoặc là symlink.", status=400)
    size = src_path.stat().st_size
    if size <= 0:
        raise ReelStoreError(f"Tệp {label} rỗng.", status=400)
    if size > max_bytes:
        raise ReelStoreError(f"Tệp {label} vượt quá giới hạn {max_bytes // (1024 * 1024)} MB.", status=413)
    dst.parent.mkdir(parents=True, exist_ok=True)
    _chmod_best_effort(dst.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=dst.parent, prefix=f".{dst.name}-")
    digest = hashlib.sha256()
    copied = 0
    try:
        with src_path.open("rb") as reader, os.fdopen(fd, "wb") as writer:
            while chunk := reader.read(COPY_CHUNK):
                copied += len(chunk)
                if copied > max_bytes:
                    raise ReelStoreError(f"Tệp {label} vượt quá giới hạn dung lượng.", status=413)
                digest.update(chunk)
                writer.write(chunk)
        _chmod_best_effort(Path(tmp), 0o600)
        os.replace(tmp, dst)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return digest.hexdigest(), copied


def _row_to_dict(row: sqlite3.Row) -> dict:
    data = dict(row)
    data["media_pruned"] = bool(data.get("media_pruned"))
    data["script_ok"] = bool(data.get("script_ok"))
    if written := data.pop("script_json", ""):  # without one, meta.json of an older Reel keeps its own
        data["script"] = json.loads(written)
    return data


def _parse_iso(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=VN)


class ReelStore:
    """Single-root hybrid storage: SQLite index (`reels.sqlite3`) + self-contained `items/YYYY-MM/<id>/`."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        if self.root.is_symlink():
            raise ReelStoreError("Thư mục lưu trữ Reel không được là symlink.", status=500)
        self.root.mkdir(parents=True, exist_ok=True)
        _chmod_best_effort(self.root, 0o700)
        self.items_dir = self.root / "items"
        if self.items_dir.is_symlink():
            raise ReelStoreError("Thư mục items không được là symlink.", status=500)
        self.items_dir.mkdir(parents=True, exist_ok=True)
        _chmod_best_effort(self.items_dir, 0o700)
        self.db_path = self.root / "reels.sqlite3"
        if self.db_path.is_symlink():
            raise ReelStoreError("Tệp reels.sqlite3 không được là symlink.", status=500)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        if self.db_path.is_symlink():
            raise ReelStoreError("Tệp reels.sqlite3 không được là symlink.", status=500)
        conn = sqlite3.connect(self.db_path, timeout=5.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with closing(self._connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA_SQL)
            cols = {row["name"] for row in db.execute("PRAGMA table_info(reels)").fetchall()}
            if "topic_id" not in cols:
                db.execute("ALTER TABLE reels ADD COLUMN topic_id INTEGER")
            for name, kind in (("request", "TEXT NOT NULL DEFAULT ''"), ("script_json", "TEXT NOT NULL DEFAULT ''"),
                               ("script_ok", "INTEGER NOT NULL DEFAULT 0"), ("place", "TEXT NOT NULL DEFAULT ''")):
                if name not in cols:
                    try:
                        db.execute(f"ALTER TABLE reels ADD COLUMN {name} {kind}")
                    except sqlite3.OperationalError as error:  # the other program was faster
                        if "duplicate column" not in str(error):
                            raise
            db.execute("CREATE INDEX IF NOT EXISTS idx_reels_topic_id ON reels(topic_id)")
        _chmod_best_effort(self.db_path, 0o600)

    def _resolve_item_dir(self, rel_dir: str, *, must_exist: bool = False) -> Path:
        if not isinstance(rel_dir, str) or not rel_dir or "\\" in rel_dir or rel_dir.startswith("/"):
            raise ReelStoreError("Đường dẫn lưu trữ Reel không hợp lệ.", status=400)
        parts = Path(rel_dir).parts
        if len(parts) != 3 or parts[0] != "items" or any(p in ("", ".", "..") for p in parts):
            raise ReelStoreError("Đường dẫn lưu trữ Reel không hợp lệ.", status=400)
        target = self.root / rel_dir
        _refuse_symlink(target, stop_at=self.root)
        items_resolved = self.items_dir.resolve()
        target_resolved = target.resolve()
        if not target_resolved.is_relative_to(items_resolved) or target_resolved == items_resolved:
            raise ReelStoreError("Đường dẫn vượt khỏi phạm vi lưu trữ Reel.", status=400)
        if must_exist and not target.is_dir():
            raise ReelStoreError("Không tìm thấy thư mục dữ liệu của Reel.", status=404)
        return target

    def _write_meta(self, item_dir: Path, record: dict, extra: dict | None = None) -> None:
        meta_path = item_dir / ARTIFACT_FILENAMES["meta"]
        existing = {}
        if meta_path.is_file() and not meta_path.is_symlink():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    existing = loaded
            except (OSError, ValueError):
                existing = {}
        payload = {**existing, **record}
        if extra:
            payload.update(extra)
        _atomic_write_json(meta_path, payload)

    def _fetch_one(self, db: sqlite3.Connection, reel_id: str) -> sqlite3.Row:
        row = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
        if row is None:
            raise ReelStoreError(f"Không tìm thấy Reel '{reel_id}'.", status=404)
        return row

    def _check_revision(self, row: sqlite3.Row, revision: int) -> None:
        if type(revision) is not int or row["revision"] != revision:
            raise ReelStoreError("Bản nháp Reel đã thay đổi ở nơi khác. Hãy làm mới trước khi thao tác.", status=409)

    def _verify_video_on_disk(self, row: sqlite3.Row) -> Path:
        if row["media_pruned"]:
            raise ReelStoreError("Tệp video của Reel này đã được dọn khỏi ổ đĩa.", status=409)
        if not row["video_sha256"]:
            raise ReelStoreError("Reel chưa có tệp video hợp lệ.", status=409)
        item_dir = self._resolve_item_dir(row["rel_dir"], must_exist=True)
        video_path = item_dir / ARTIFACT_FILENAMES["video"]
        _refuse_symlink(video_path, stop_at=self.root)
        if not video_path.is_file():
            raise ReelStoreError("Không tìm thấy tệp video.mp4 trong thư mục lưu trữ.", status=409)
        actual_sha, actual_bytes = sha256_file(video_path)
        if actual_sha != row["video_sha256"] or actual_bytes != row["video_bytes"]:
            raise ReelStoreError("Tệp video.mp4 đã bị thay đổi so với bản đã lưu/duyệt (sai SHA-256).", status=409)
        return video_path

    # --- Creation & Media Attachment ---

    def create_draft(
        self,
        *,
        dna: str,
        actor_email: str,
        topic_source: str,
        topic_id: int | None = None,
        slot: str = "manual",
        angle: str = "",
        title: str = "",
        caption: str = "",
        hashtags: str = "",
        provider: str = "",
        model: str = "",
        plan_reason: str = "",
        request: str = "",
        initial_status: str = "queued",
        now: datetime | None = None,
    ) -> dict:
        if initial_status not in ("queued", "generating"):
            raise ReelStoreError("Trạng thái khởi tạo chỉ được là queued hoặc generating.", status=400)
        if topic_id is not None and (type(topic_id) is not int or topic_id <= 0):
            raise ReelStoreError("topic_id không hợp lệ.", status=400)
        dna_clean = _clean_text(dna, "DNA", 40, required=True)
        email_clean = _clean_text(actor_email, "Email tài khoản", 160, required=True)
        topic_clean = _clean_text(topic_source, "Chủ đề gợi ý", TOPIC_MAX, required=True)
        slot_clean = _clean_text(slot, "Lượt chạy", 60, required=True)
        angle_clean = _clean_text(angle, "Góc nhìn", ANGLE_MAX)
        title_clean = _clean_text(title, "Tiêu đề", TITLE_MAX)
        caption_clean = _clean_text(caption, "Caption", CAPTION_MAX, multiline=True)
        hashtags_clean = _clean_text(hashtags, "Hashtags", HASHTAGS_MAX)
        provider_clean = _clean_text(provider, "Provider", 40)
        model_clean = _clean_text(model, "Model", 80)
        request_clean = _clean_text(request, "Yêu cầu cho clip", REQUEST_MAX, multiline=True)

        current = now_vn(now)
        stamp_iso = current.isoformat()
        month_dir = current.strftime("%Y-%m")
        reel_id = make_reel_id(dna_clean, current)
        rel_dir = f"items/{month_dir}/{reel_id}"
        item_dir = self._resolve_item_dir(rel_dir)
        item_dir.mkdir(parents=True, exist_ok=True)
        _chmod_best_effort(item_dir.parent, 0o700)
        _chmod_best_effort(item_dir, 0o700)

        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                db.execute(
                    """INSERT INTO reels (
                        id, created_at, updated_at, dna, actor_email, slot, topic_id, topic_source, angle,
                        title, caption, hashtags, status, revision, rel_dir, provider, model, request
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)""",
                    (
                        reel_id, stamp_iso, stamp_iso, dna_clean, email_clean, slot_clean,
                        topic_id, topic_clean, angle_clean, title_clean, caption_clean, hashtags_clean,
                        initial_status, rel_dir, provider_clean, model_clean, request_clean,
                    ),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        extra = {"plan_reason": _clean_text(plan_reason, "Lý do chọn", NOTE_MAX)} if plan_reason else None
        self._write_meta(item_dir, record, extra=extra)
        return record

    def attach_media(
        self,
        reel_id: str,
        *,
        video_src: Path,
        poster_src: Path | None = None,
        duration_sec: float = 0.0,
        provider: str | None = None,
        model: str | None = None,
        estimated_usd: float | None = None,
        script: dict | None = None,
        qc_report: dict | None = None,
        title: str | None = None,
        caption: str | None = None,
        hashtags: str | None = None,
        expected_revision: int | None = None,
        mark_script_ok: bool = False,
        now: datetime | None = None,
    ) -> dict:
        validate_reel_id(reel_id)
        if duration_sec < 0 or duration_sec > 600:
            raise ReelStoreError("Thời lượng video không hợp lệ.", status=400)
        if estimated_usd is not None and (not isinstance(estimated_usd, (int, float)) or estimated_usd < 0):
            raise ReelStoreError("Chi phí ước tính không hợp lệ.", status=400)

        attachable = ("queued", "generating", "script_review", "pending_review", "generation_failed")
        with closing(self._connect()) as db:
            row = self._fetch_one(db, reel_id)
            if expected_revision is not None:
                self._check_revision(row, expected_revision)
            if row["status"] not in attachable:
                raise ReelStoreError("Chỉ có thể gắn video cho Reel đang chờ kịch bản, đang tạo, chờ duyệt clip hoặc lỗi tạo.", status=409)
            item_dir = self._resolve_item_dir(row["rel_dir"])
            item_dir.mkdir(parents=True, exist_ok=True)
            rel_dir = row["rel_dir"]
            expected_rev = row["revision"]

        video_sha, video_bytes = _atomic_copy_file(
            Path(video_src), item_dir / ARTIFACT_FILENAMES["video"], max_bytes=MAX_VIDEO_BYTES, label="video.mp4"
        )
        if poster_src is not None:
            _atomic_copy_file(
                Path(poster_src), item_dir / ARTIFACT_FILENAMES["poster"], max_bytes=MAX_POSTER_BYTES, label="poster.jpg"
            )

        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                if row["status"] not in attachable or row["revision"] != expected_rev:
                    raise ReelStoreError("Trạng thái Reel đã thay đổi trong lúc nạp video.", status=409)
                new_title = _clean_text(title, "Tiêu đề", TITLE_MAX) if title is not None else row["title"]
                new_caption = (
                    _clean_text(caption, "Caption", CAPTION_MAX, required=True, multiline=True)
                    if caption is not None
                    else _clean_text(row["caption"], "Caption", CAPTION_MAX, required=True, multiline=True)
                )
                new_hashtags = _clean_text(hashtags, "Hashtags", HASHTAGS_MAX) if hashtags is not None else row["hashtags"]
                new_provider = _clean_text(provider, "Provider", 40) if provider is not None else row["provider"]
                new_model = _clean_text(model, "Model", 80) if model is not None else row["model"]
                next_script_ok = 1 if mark_script_ok else row["script_ok"]
                db.execute(
                    """UPDATE reels SET
                        updated_at=?, title=?, caption=?, hashtags=?, status='pending_review',
                        script_ok=?, revision=revision+1, video_sha256=?, video_bytes=?, duration_sec=?,
                        provider=?, model=?, estimated_usd=?, error_reason='', media_pruned=0
                       WHERE id=? AND rel_dir=?""",
                    (
                        stamp_iso, new_title, new_caption, new_hashtags, next_script_ok, video_sha, video_bytes,
                        round(float(duration_sec), 2), new_provider, new_model,
                        float(estimated_usd) if estimated_usd is not None else row["estimated_usd"],
                        reel_id, rel_dir,
                    ),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        extra: dict = {}
        if isinstance(script, dict):
            extra["script"] = script
        if isinstance(qc_report, dict):
            extra["qc_report"] = qc_report
        self._write_meta(item_dir, record, extra=extra or None)
        return record

    def _change(self, reel_id: str, revision: int | None, allowed: tuple[str, ...], refusal: str, build, now=None) -> dict:
        """One step of one Reel. `build` gets the row and returns the columns to set."""
        validate_reel_id(reel_id)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                if revision is not None:
                    self._check_revision(row, revision)
                if row["status"] not in allowed:
                    raise ReelStoreError(refusal, status=409)
                values = dict(build(row), updated_at=now_vn(now).isoformat(), error_reason="")
                db.execute(f"UPDATE reels SET revision=revision+1, {', '.join(name + '=?' for name in values)} WHERE id=?",
                           (*values.values(), reel_id))
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    @staticmethod
    def _words(title: object, caption: object, hashtags: object) -> dict:
        return dict(title=_clean_text(title, "Tiêu đề", TITLE_MAX),
                    caption=_clean_text(caption, "Caption", CAPTION_MAX, required=True, multiline=True),
                    hashtags=_clean_text(hashtags, "Hashtags", HASHTAGS_MAX))

    def attach_script(self, reel_id: str, script: dict, *, revision: int, now: datetime | None = None) -> dict:
        """The script is written. Nothing is paid for before the owner approves it."""
        words = self._words(script.get("title"), script.get("caption"), script.get("hashtags"))
        return self._change(reel_id, revision, ("generating",), "Trạng thái Reel đã thay đổi trong lúc viết kịch bản.",
                            lambda row: dict(words, status="script_review", script_ok=0, script_json=json.dumps(script, ensure_ascii=False)), now)

    def approve_script(self, reel_id: str, *, revision: int, title: object = None, caption: object = None, hashtags: object = None,
                       video_prompt: object = None, now: datetime | None = None) -> dict:
        def build(row):
            script = json.loads(row["script_json"] or "{}")
            if not script.get("video_prompt"):
                raise ReelStoreError("Reel này chưa có kịch bản. Hãy bấm Viết lại kịch bản.", status=409)
            words = self._words(row["title"] if title is None else title, row["caption"] if caption is None else caption,
                                row["hashtags"] if hashtags is None else hashtags)
            if video_prompt is not None:
                prompt = " ".join(video_prompt.split()) if isinstance(video_prompt, str) else ""
                if not VIDEO_PROMPT_MIN <= len(prompt) <= VIDEO_PROMPT_MAX:
                    raise ReelStoreError(f"Prompt tạo clip cần từ {VIDEO_PROMPT_MIN} đến {VIDEO_PROMPT_MAX} ký tự.", status=400)
                if prompt != " ".join(script["video_prompt"].split()):
                    script.update(video_prompt=prompt, prompt_edited=True)
            script.update(words)
            return dict(words, status="ready", script_ok=1, script_json=json.dumps(script, ensure_ascii=False))
        return self._change(reel_id, revision, ("script_review",), "Chỉ duyệt được kịch bản đang chờ duyệt.", build, now)

    def revise(self, reel_id: str, *, revision: int, request: object, now: datetime | None = None) -> dict:
        """The owner wants something else: the script is written again and waits for approval again."""
        wanted = _clean_text(request, "Nội dung cần sửa", REQUEST_MAX, required=True, multiline=True)

        def build(row):
            values = dict(status="queued", script_ok=0, approved_at=None)
            if not row["script_json"]:  # from before scripts were approved
                path = self._resolve_item_dir(row["rel_dir"]) / ARTIFACT_FILENAMES["meta"]
                try:
                    old = json.loads(path.read_text(encoding="utf-8")).get("script")
                except (OSError, ValueError, AttributeError):
                    old = None
                if isinstance(old, dict):
                    values["script_json"] = json.dumps(old, ensure_ascii=False)
            together = f"{row['request']}\n- {wanted}".strip()
            while len(together) > REQUEST_MAX:  # the latest words count most
                together = together.partition("\n")[2] or wanted
            return dict(values, request=together)
        return self._change(reel_id, revision, ("script_review", "pending_review", "generation_failed"),
                            "Chỉ sửa được Reel đang chờ duyệt hoặc tạo bị lỗi.", build, now)

    def mark_generation_failed(self, reel_id: str, reason: str, *, now: datetime | None = None) -> dict:
        validate_reel_id(reel_id)
        reason_clean = _clean_text(reason, "Lý do lỗi", ERROR_MAX, required=True)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                if row["status"] not in ("queued", "generating"):
                    raise ReelStoreError("Chỉ đánh dấu lỗi tạo video khi Reel đang queued/generating.", status=409)
                db.execute(
                    """UPDATE reels SET updated_at=?, status='generation_failed', revision=revision+1, error_reason=?
                       WHERE id=?""",
                    (stamp_iso, reason_clean, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    # --- Admin Review Decisions (Bot Hub) ---

    def approve(
        self,
        reel_id: str,
        *,
        revision: int,
        title: str | None = None,
        caption: str | None = None,
        hashtags: str | None = None,
        review_note: str = "",
        place: object = "story",
        now: datetime | None = None,
    ) -> dict:
        validate_reel_id(reel_id)
        if place not in PLACES:
            raise ReelStoreError("Nơi đăng không hợp lệ.", status=400)
        note_clean = _clean_text(review_note, "Ghi chú duyệt", NOTE_MAX)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                self._check_revision(row, revision)
                if row["status"] != "pending_review":
                    raise ReelStoreError("Chỉ có thể duyệt Reel đang ở trạng thái chờ duyệt.", status=409)
                self._verify_video_on_disk(row)
                new_title = _clean_text(title, "Tiêu đề", TITLE_MAX) if title is not None else row["title"]
                new_caption = (
                    _clean_text(caption, "Caption", CAPTION_MAX, required=True, multiline=True)
                    if caption is not None
                    else _clean_text(row["caption"], "Caption", CAPTION_MAX, required=True, multiline=True)
                )
                new_hashtags = _clean_text(hashtags, "Hashtags", HASHTAGS_MAX) if hashtags is not None else row["hashtags"]
                db.execute(
                    """UPDATE reels SET
                        updated_at=?, title=?, caption=?, hashtags=?, place=?, status='approved',
                        revision=revision+1, review_note=?, approved_at=?, error_reason=''
                       WHERE id=?""",
                    (stamp_iso, new_title, new_caption, new_hashtags, place, note_clean, stamp_iso, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    def reject(self, reel_id: str, *, revision: int, review_note: str = "", now: datetime | None = None) -> dict:
        validate_reel_id(reel_id)
        note_clean = _clean_text(review_note, "Lý do từ chối", NOTE_MAX)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                self._check_revision(row, revision)
                if row["status"] not in ("script_review", "pending_review"):
                    raise ReelStoreError("Chỉ có thể từ chối Reel đang chờ duyệt.", status=409)
                db.execute(
                    """UPDATE reels SET updated_at=?, status='rejected', revision=revision+1, review_note=?
                       WHERE id=?""",
                    (stamp_iso, note_clean, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    def cancel_approval(self, reel_id: str, *, revision: int, now: datetime | None = None) -> dict:
        validate_reel_id(reel_id)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                self._check_revision(row, revision)
                if row["status"] != "approved":
                    raise ReelStoreError("Chỉ có thể hủy duyệt khi Reel chưa bắt đầu đăng.", status=409)
                db.execute(
                    """UPDATE reels SET updated_at=?, status='pending_review', revision=revision+1, approved_at=NULL
                       WHERE id=?""",
                    (stamp_iso, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    def retry(self, reel_id: str, *, revision: int, now: datetime | None = None) -> dict:
        validate_reel_id(reel_id)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                self._check_revision(row, revision)
                if row["status"] == "generation_failed":
                    next_status = "ready" if row["script_ok"] else "queued"
                elif row["status"] == "publish_failed":
                    self._verify_video_on_disk(row)
                    next_status = "approved"
                else:
                    raise ReelStoreError("Chỉ có thể thử lại các Reel ở trạng thái lỗi tạo hoặc lỗi đăng.", status=409)
                db.execute(
                    """UPDATE reels SET updated_at=?, status=?, revision=revision+1, error_reason=''
                       WHERE id=?""",
                    (stamp_iso, next_status, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    def reconcile(
        self,
        reel_id: str,
        *,
        revision: int,
        outcome: str,
        published_id: str = "",
        published_url: str = "",
        review_note: str = "",
        now: datetime | None = None,
    ) -> dict:
        validate_reel_id(reel_id)
        if outcome not in ("published", "publish_failed"):
            raise ReelStoreError("Kết quả đối chiếu phải là published hoặc publish_failed.", status=400)
        pub_id = _clean_text(published_id, "Mã bài đã đăng", 120)
        pub_url = _clean_text(published_url, "Link bài đã đăng", 500)
        note_clean = _clean_text(review_note, "Ghi chú đối chiếu", NOTE_MAX)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                self._check_revision(row, revision)
                if row["status"] != "reconcile_required":
                    raise ReelStoreError("Reel không ở trạng thái cần đối chiếu.", status=409)
                db.execute(
                    """UPDATE reels SET
                        updated_at=?, status=?, revision=revision+1, review_note=?,
                        published_at=CASE WHEN ?='published' THEN COALESCE(published_at, ?) ELSE published_at END,
                        published_id=CASE WHEN ?='published' THEN ? ELSE published_id END,
                        published_url=CASE WHEN ?='published' THEN ? ELSE published_url END,
                        error_reason=CASE WHEN ?='published' THEN '' ELSE error_reason END
                       WHERE id=?""",
                    (
                        stamp_iso, outcome, note_clean,
                        outcome, stamp_iso,
                        outcome, pub_id,
                        outcome, pub_url,
                        outcome, reel_id,
                    ),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    def delete_reel(self, reel_id: str, *, revision: int) -> None:
        validate_reel_id(reel_id)
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                self._check_revision(row, revision)
                if row["status"] in ACTIVE_WORKER_STATES:
                    raise ReelStoreError("Không thể xóa Reel đang được bot xử lý.", status=409)
                rel_dir = row["rel_dir"]
                db.execute("DELETE FROM reels WHERE id=?", (reel_id,))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        item_dir = self._resolve_item_dir(rel_dir)
        if item_dir.is_dir():
            shutil.rmtree(item_dir, ignore_errors=True)

    # --- Worker Queue Operations (Crash-Safe) ---

    def claim_next_queued(self, *, now: datetime | None = None) -> dict | None:
        stamp_iso = now_vn(now).isoformat()
        stale_dirs: list[tuple[Path, dict]] = []
        claimed_dir: Path | None = None
        claimed: dict | None = None
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                stale_rows = db.execute("SELECT * FROM reels WHERE status='generating'").fetchall()
                for stale in stale_rows:
                    db.execute(
                        """UPDATE reels SET updated_at=?, status='generation_failed', revision=revision+1,
                           error_reason='Tiến trình tạo video bị ngắt giữa chừng' WHERE id=?""",
                        (stamp_iso, stale["id"]),
                    )
                    updated = _row_to_dict(self._fetch_one(db, stale["id"]))
                    stale_dirs.append((self._resolve_item_dir(updated["rel_dir"]), updated))
                row = db.execute(
                    "SELECT * FROM reels WHERE status IN ('queued','ready') ORDER BY created_at ASC, rowid ASC LIMIT 1"
                ).fetchone()
                if row is not None:
                    db.execute(
                        "UPDATE reels SET updated_at=?, status='generating', revision=revision+1 WHERE id=?",
                        (stamp_iso, row["id"]),
                    )
                    claimed = _row_to_dict(self._fetch_one(db, row["id"]))
                    claimed_dir = self._resolve_item_dir(claimed["rel_dir"])
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        for folder, record in stale_dirs:
            if folder.is_dir():
                self._write_meta(folder, record)
        if claimed is not None and claimed_dir is not None and claimed_dir.is_dir():
            self._write_meta(claimed_dir, claimed)
        return claimed

    def claim_next_approved(self, *, now: datetime | None = None) -> dict | None:
        """Claim at most one approved Reel for Playwright publishing.

        Any prior `publishing` row is moved to `reconcile_required` (never blind retry).
        """
        stamp_iso = now_vn(now).isoformat()
        meta_updates: list[tuple[Path, dict]] = []
        claimed: dict | None = None
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                stuck_rows = db.execute("SELECT * FROM reels WHERE status='publishing'").fetchall()
                for stuck in stuck_rows:
                    db.execute(
                        """UPDATE reels SET updated_at=?, status='reconcile_required', revision=revision+1,
                           error_reason='Tiến trình đăng Reel bị ngắt giữa chừng — cần đối chiếu trên Community trước khi thao tác tiếp'
                           WHERE id=?""",
                        (stamp_iso, stuck["id"]),
                    )
                    updated = _row_to_dict(self._fetch_one(db, stuck["id"]))
                    meta_updates.append((self._resolve_item_dir(updated["rel_dir"]), updated))

                candidates = db.execute(
                    "SELECT * FROM reels WHERE status='approved' ORDER BY approved_at ASC, rowid ASC"
                ).fetchall()
                for row in candidates:
                    try:
                        self._verify_video_on_disk(row)
                    except ReelStoreError as err:
                        db.execute(
                            """UPDATE reels SET updated_at=?, status='publish_failed', revision=revision+1,
                               error_reason=? WHERE id=?""",
                            (stamp_iso, str(err)[:ERROR_MAX], row["id"]),
                        )
                        failed = _row_to_dict(self._fetch_one(db, row["id"]))
                        meta_updates.append((self._resolve_item_dir(failed["rel_dir"]), failed))
                        continue
                    db.execute(
                        "UPDATE reels SET updated_at=?, status='publishing', revision=revision+1 WHERE id=?",
                        (stamp_iso, row["id"]),
                    )
                    claimed = _row_to_dict(self._fetch_one(db, row["id"]))
                    meta_updates.append((self._resolve_item_dir(claimed["rel_dir"]), claimed))
                    break
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        for folder, record in meta_updates:
            if folder.is_dir():
                self._write_meta(folder, record)
        return claimed

    def record_ux_report(
        self,
        reel_id: str,
        report: dict,
        *,
        proof_src: Path | None = None,
        error_screenshot_src: Path | None = None,
        error_step: str = "",
        now: datetime | None = None,
    ) -> dict:
        """Persist passive end-user UX/bug telemetry and proof/error screenshots inside the Reel folder."""
        validate_reel_id(reel_id)
        if not isinstance(report, dict):
            raise ReelStoreError("ux_report phải là JSON object.", status=400)
        with closing(self._connect()) as db:
            row = self._fetch_one(db, reel_id)
            item_dir = self._resolve_item_dir(row["rel_dir"], must_exist=True)

        _atomic_write_json(item_dir / ARTIFACT_FILENAMES["ux_report"], report)
        if proof_src is not None:
            _atomic_copy_file(
                Path(proof_src), item_dir / ARTIFACT_FILENAMES["proof"], max_bytes=MAX_PROOF_BYTES, label="publish-proof.png"
            )
        err_name = ""
        if error_screenshot_src is not None:
            step_slug = re.sub(r"[^a-z0-9_-]+", "_", (error_step or "step").lower()).strip("_")[:40] or "step"
            if not ERROR_STEP_RE.fullmatch(step_slug):
                step_slug = "step"
            err_name = f"ux-error-{step_slug}.png"
            _atomic_copy_file(
                Path(error_screenshot_src), item_dir / err_name, max_bytes=MAX_PROOF_BYTES, label=err_name
            )

        ux_status = _clean_text(report.get("status") or "", "Trạng thái UX", 40)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                self._fetch_one(db, reel_id)
                db.execute(
                    """UPDATE reels SET updated_at=?, ux_status=?,
                       error_screenshot=CASE WHEN ?!='' THEN ? ELSE error_screenshot END
                       WHERE id=?""",
                    (stamp_iso, ux_status, err_name, err_name, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(item_dir, record)
        return record

    def complete_publish(
        self,
        reel_id: str,
        *,
        published_id: str = "",
        published_url: str = "",
        now: datetime | None = None,
    ) -> dict:
        validate_reel_id(reel_id)
        pub_id = _clean_text(published_id, "Mã bài đã đăng", 120)
        pub_url = _clean_text(published_url, "Link bài đã đăng", 500)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                if row["status"] != "publishing":
                    raise ReelStoreError("Chỉ xác nhận đã đăng khi Reel đang ở trạng thái publishing.", status=409)
                db.execute(
                    """UPDATE reels SET
                        updated_at=?, status='published', revision=revision+1,
                        published_at=?, published_id=?, published_url=?, error_reason=''
                       WHERE id=?""",
                    (stamp_iso, stamp_iso, pub_id, pub_url, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    def fail_publish(
        self,
        reel_id: str,
        *,
        reason: str,
        submitted: bool = False,
        now: datetime | None = None,
    ) -> dict:
        validate_reel_id(reel_id)
        reason_clean = _clean_text(reason, "Lý do lỗi đăng", ERROR_MAX, required=True)
        next_status = "reconcile_required" if submitted else "publish_failed"
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                if row["status"] != "publishing":
                    raise ReelStoreError("Chỉ ghi lỗi đăng khi Reel đang ở trạng thái publishing.", status=409)
                db.execute(
                    """UPDATE reels SET updated_at=?, status=?, revision=revision+1, error_reason=?
                       WHERE id=?""",
                    (stamp_iso, next_status, reason_clean, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    def requeue_deferred(self, reel_id: str, *, reason: str = "", now: datetime | None = None) -> dict:
        """Return an unsubmitted `publishing` Reel back to `approved` when paused by Source Mirror."""
        validate_reel_id(reel_id)
        reason_clean = _clean_text(reason, "Lý do tạm hoãn", ERROR_MAX)
        stamp_iso = now_vn(now).isoformat()
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                row = self._fetch_one(db, reel_id)
                if row["status"] != "publishing":
                    raise ReelStoreError("Chỉ hoàn lại trạng thái approved khi Reel đang publishing.", status=409)
                db.execute(
                    """UPDATE reels SET updated_at=?, status='approved', revision=revision+1, error_reason=?
                       WHERE id=?""",
                    (stamp_iso, reason_clean, reel_id),
                )
                record = _row_to_dict(self._fetch_one(db, reel_id))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        self._write_meta(self._resolve_item_dir(record["rel_dir"]), record)
        return record

    # --- Queries, Artifact Resolution, Retention & Recovery ---

    def get_reel(self, reel_id: str) -> dict | None:
        validate_reel_id(reel_id)
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
            if row is None:
                return None
            record = _row_to_dict(row)
        item_dir = self._resolve_item_dir(record["rel_dir"])
        record["has_video"] = (item_dir / ARTIFACT_FILENAMES["video"]).is_file()
        record["has_poster"] = (item_dir / ARTIFACT_FILENAMES["poster"]).is_file()
        record["has_ux_report"] = (item_dir / ARTIFACT_FILENAMES["ux_report"]).is_file()
        record["has_proof"] = (item_dir / ARTIFACT_FILENAMES["proof"]).is_file()
        return record

    def list_reels(
        self,
        *,
        status: str | None = None,
        dna: str | None = None,
        query: str | None = None,
        limit: int = 50,
    ) -> dict:
        if status and status not in STATUSES:
            raise ReelStoreError("Bộ lọc trạng thái không hợp lệ.", status=400)
        bounded_limit = max(1, min(int(limit), 200))
        clauses: list[str] = []
        params: list[object] = []
        if status:
            clauses.append("status = ?")
            params.append(status)
        if dna:
            clauses.append("dna = ?")
            params.append(dna.strip())
        if query and query.strip():
            needle = f"%{query.strip()}%"
            clauses.append("(topic_source LIKE ? OR title LIKE ? OR caption LIKE ? OR dna LIKE ?)")
            params.extend([needle, needle, needle, needle])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        with closing(self._connect()) as db:
            rows = db.execute(
                f"SELECT * FROM reels {where} ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (*params, bounded_limit),
            ).fetchall()
            count_rows = db.execute("SELECT status, COUNT(*) AS n FROM reels GROUP BY status").fetchall()
            storage_row = db.execute(
                "SELECT COALESCE(SUM(CASE WHEN media_pruned=0 THEN video_bytes ELSE 0 END), 0) AS total_bytes, COUNT(*) AS total_items FROM reels"
            ).fetchone()
        counts = {name: 0 for name in sorted(STATUSES)}
        for row in count_rows:
            counts[row["status"]] = int(row["n"])
        items = []
        for row in rows:
            item = _row_to_dict(row)
            item_dir = self._resolve_item_dir(item["rel_dir"])
            item["has_video"] = (item_dir / ARTIFACT_FILENAMES["video"]).is_file()
            item["has_poster"] = (item_dir / ARTIFACT_FILENAMES["poster"]).is_file()
            item["has_ux_report"] = (item_dir / ARTIFACT_FILENAMES["ux_report"]).is_file()
            item["has_proof"] = (item_dir / ARTIFACT_FILENAMES["proof"]).is_file()
            items.append(item)
        return {
            "items": items,
            "counts": counts,
            "storage": {
                "video_bytes": int(storage_row["total_bytes"]),
                "total_items": int(storage_row["total_items"]),
            },
        }

    def resolve_artifact(self, reel_id: str, kind: str, *, filename: str = "") -> Path | None:
        """Resolve a safe on-disk artifact for Bot Hub preview/download without trusting user paths."""
        validate_reel_id(reel_id)
        if kind in ARTIFACT_FILENAMES:
            target_name = ARTIFACT_FILENAMES[kind]
        elif kind == "error_screenshot":
            if not isinstance(filename, str) or not ERROR_SCREENSHOT_RE.fullmatch(filename):
                raise ReelStoreError("Tên tệp ảnh lỗi không hợp lệ.", status=400)
            target_name = filename
        else:
            raise ReelStoreError("Loại tệp không hợp lệ.", status=400)
        with closing(self._connect()) as db:
            row = db.execute("SELECT rel_dir FROM reels WHERE id=?", (reel_id,)).fetchone()
            if row is None:
                return None
            rel_dir = row["rel_dir"]
        item_dir = self._resolve_item_dir(rel_dir)
        candidate = item_dir / target_name
        _refuse_symlink(candidate, stop_at=self.root)
        return candidate if candidate.is_file() else None

    def verify_video_integrity(self, reel_id: str) -> bool:
        validate_reel_id(reel_id)
        with closing(self._connect()) as db:
            row = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
            if row is None:
                return False
            try:
                self._verify_video_on_disk(row)
                return True
            except ReelStoreError:
                return False

    def count_pending_review(self) -> int:
        with closing(self._connect()) as db:
            row = db.execute("SELECT COUNT(*) AS n FROM reels WHERE status IN ('script_review','pending_review')").fetchone()
            return int(row["n"])

    def count_created_today(self, *, now: datetime | None = None) -> int:
        today_prefix = now_vn(now).strftime("%Y-%m-%d")
        with closing(self._connect()) as db:
            row = db.execute(
                "SELECT COUNT(*) AS n FROM reels WHERE created_at LIKE ? AND status != 'generation_failed'",
                (f"{today_prefix}%",),
            ).fetchone()
            return int(row["n"])

    def recent_topics(self, *, days: int = 7, now: datetime | None = None) -> list[dict]:
        cutoff = now_vn(now) - timedelta(days=max(1, int(days)))
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT id, dna, topic_id, topic_source, angle, status, created_at FROM reels ORDER BY created_at DESC LIMIT 200"
            ).fetchall()
        found = []
        for row in rows:
            created = _parse_iso(row["created_at"])
            if created is not None and created >= cutoff:
                found.append(dict(row))
        return found

    def topic_counts(self) -> dict[int, dict[str, int]]:
        """Aggregate Reel counts per `topic_id` for unified `topics.sqlite3` quota & UI display."""
        summary: dict[int, dict[str, int]] = {}
        with closing(self._connect()) as db:
            rows = db.execute(
                "SELECT topic_id, status, COUNT(*) AS n FROM reels WHERE topic_id IS NOT NULL GROUP BY topic_id, status"
            ).fetchall()
        for row in rows:
            tid = int(row["topic_id"])
            st = str(row["status"])
            n = int(row["n"])
            bucket = summary.setdefault(tid, {"used": 0, "published": 0, "waiting": 0, "approved": 0})
            if st not in ("rejected", "generation_failed"):
                bucket["used"] += n
            if st in ("published", "publishing", "reconcile_required"):
                bucket["published"] += n
            elif st in ("queued", "script_review", "ready", "generating", "pending_review"):
                bucket["waiting"] += n
            elif st == "approved":
                bucket["approved"] += n
        return summary

    def rejected_notes_by_topic(self, limit_per_topic: int = 3) -> dict[int, list[str]]:
        """Recent Admin rejection notes per `topic_id` so the Agent avoids repeating mistakes."""
        notes: dict[int, list[str]] = {}
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT topic_id, title, topic_source, review_note FROM reels
                   WHERE topic_id IS NOT NULL AND status='rejected' AND review_note!=''
                   ORDER BY updated_at DESC, rowid DESC LIMIT 200"""
            ).fetchall()
        for row in rows:
            tid = int(row["topic_id"])
            bucket = notes.setdefault(tid, [])
            if len(bucket) >= limit_per_topic:
                continue
            label = str(row["title"] or row["topic_source"] or "Reel").strip()
            bucket.append(f"{label}: {row['review_note']}")
        return notes

    def cancel_by_topic(self, topic_id: int, note: str = "Chủ đề đã bị xóa", *, now: datetime | None = None) -> int:
        """Reject any not-yet-published Reel when its parent topic is deleted in Bot Hub."""
        if type(topic_id) is not int or topic_id <= 0:
            return 0
        note_clean = _clean_text(note, "Lý do", NOTE_MAX)
        stamp_iso = now_vn(now).isoformat()
        updated_records: list[dict] = []
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            try:
                rows = db.execute(
                    "SELECT id FROM reels WHERE topic_id=? AND status IN ('queued','script_review','ready','pending_review','approved')",
                    (topic_id,),
                ).fetchall()
                for row in rows:
                    db.execute(
                        """UPDATE reels SET updated_at=?, status='rejected', revision=revision+1, review_note=?
                           WHERE id=?""",
                        (stamp_iso, note_clean, row["id"]),
                    )
                    updated_records.append(_row_to_dict(self._fetch_one(db, row["id"])))
                db.execute("COMMIT")
            except BaseException:
                db.execute("ROLLBACK")
                raise
        for record in updated_records:
            item_dir = self._resolve_item_dir(record["rel_dir"])
            if item_dir.is_dir():
                self._write_meta(item_dir, record)
        return len(updated_records)

    def prune_media(
        self,
        *,
        rejected_days: int = 7,
        published_days: int = 30,
        now: datetime | None = None,
    ) -> dict:
        """Delete heavy `video.mp4` files for aged rejected/failed/published Reels while keeping metadata."""
        current = now_vn(now)
        rejected_cutoff = current - timedelta(days=max(1, int(rejected_days)))
        published_cutoff = current - timedelta(days=max(1, int(published_days)))
        pruned_ids: list[str] = []
        freed_bytes = 0

        with closing(self._connect()) as db:
            rows = db.execute("SELECT * FROM reels WHERE media_pruned=0").fetchall()
            for row in rows:
                status = row["status"]
                if status in PROTECTED_FROM_PRUNE:
                    continue
                if status in ("rejected", "generation_failed"):
                    ref_time = _parse_iso(row["updated_at"]) or _parse_iso(row["created_at"])
                    cutoff = rejected_cutoff
                elif status == "published":
                    ref_time = _parse_iso(row["published_at"]) or _parse_iso(row["updated_at"])
                    cutoff = published_cutoff
                else:
                    continue
                if ref_time is None or ref_time > cutoff:
                    continue
                item_dir = self._resolve_item_dir(row["rel_dir"])
                video_path = item_dir / ARTIFACT_FILENAMES["video"]
                if video_path.is_file() and not video_path.is_symlink():
                    freed_bytes += video_path.stat().st_size
                    video_path.unlink(missing_ok=True)
                db.execute("BEGIN IMMEDIATE")
                try:
                    db.execute("UPDATE reels SET media_pruned=1 WHERE id=?", (row["id"],))
                    updated = _row_to_dict(self._fetch_one(db, row["id"]))
                    db.execute("COMMIT")
                except BaseException:
                    db.execute("ROLLBACK")
                    raise
                if item_dir.is_dir():
                    self._write_meta(item_dir, updated)
                pruned_ids.append(row["id"])

        return {"pruned": len(pruned_ids), "ids": pruned_ids, "freed_bytes": freed_bytes}

    def rebuild_index_from_meta(self) -> int:
        """Recover SQLite rows from self-contained `items/*/*/meta.json` snapshots."""
        restored = 0
        if not self.items_dir.is_dir():
            return 0
        with closing(self._connect()) as db:
            for meta_path in sorted(self.items_dir.glob("*/*/meta.json")):
                if meta_path.is_symlink() or not meta_path.is_file():
                    continue
                try:
                    data = json.loads(meta_path.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                if not isinstance(data, dict):
                    continue
                reel_id = data.get("id")
                status = data.get("status")
                if not isinstance(reel_id, str) or not REEL_ID_RE.fullmatch(reel_id) or status not in STATUSES:
                    continue
                rel_dir = meta_path.parent.relative_to(self.root).as_posix()
                try:
                    self._resolve_item_dir(rel_dir, must_exist=True)
                except ReelStoreError:
                    continue
                raw_tid = data.get("topic_id")
                topic_id_val = raw_tid if type(raw_tid) is int and raw_tid > 0 else None
                cursor = db.execute(
                    """INSERT OR IGNORE INTO reels (
                        id, created_at, updated_at, dna, actor_email, slot, topic_id, topic_source, angle,
                        title, caption, hashtags, status, revision, rel_dir, video_sha256,
                        video_bytes, duration_sec, provider, model, estimated_usd, review_note,
                        approved_at, published_at, published_id, published_url, error_reason,
                        error_screenshot, ux_status, media_pruned
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        reel_id,
                        str(data.get("created_at") or now_vn().isoformat()),
                        str(data.get("updated_at") or now_vn().isoformat()),
                        str(data.get("dna") or "dna"),
                        str(data.get("actor_email") or ""),
                        str(data.get("slot") or "recovered"),
                        topic_id_val,
                        str(data.get("topic_source") or ""),
                        str(data.get("angle") or ""),
                        str(data.get("title") or ""),
                        str(data.get("caption") or ""),
                        str(data.get("hashtags") or ""),
                        status,
                        int(data.get("revision") or 1),
                        rel_dir,
                        str(data.get("video_sha256") or ""),
                        int(data.get("video_bytes") or 0),
                        float(data.get("duration_sec") or 0.0),
                        str(data.get("provider") or ""),
                        str(data.get("model") or ""),
                        data.get("estimated_usd"),
                        str(data.get("review_note") or ""),
                        data.get("approved_at"),
                        data.get("published_at"),
                        str(data.get("published_id") or ""),
                        str(data.get("published_url") or ""),
                        str(data.get("error_reason") or ""),
                        str(data.get("error_screenshot") or ""),
                        str(data.get("ux_status") or ""),
                        1 if data.get("media_pruned") else 0,
                    ),
                )
                if cursor.rowcount > 0:
                    restored += 1
        return restored
