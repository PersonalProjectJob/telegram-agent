"""Nexora Community AI Personas roster CRUD, settings, and streaming activity sync."""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

from agentfleet_common import decision, topics, trends
from agentfleet_common.reels_store import ReelStore, ReelStoreError

from .timeutil import iso

BOT_ID = "nexora-community"
VN = ZoneInfo("Asia/Ho_Chi_Minh")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MODEL_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,80}$")
TYPES = ("Business", "Personal")
ACTIVATIONS = ("verified_on_prod", "pilot", "pending", "disabled")
DISCLOSURES = ("verified_in_profile_or_page", "needs_recheck", "pending")
REEL_PROVIDERS = ("omni", "kling", "seedance", "mock")
RUNTIME_DEFAULTS = {
    "parallel": 5,
    "post_cooldown_minutes": 60,
    "reply_cooldown_minutes": 30,
    "activity_lookback_hours": 24,
    "feed_pages": 4,
    "agy_model": "gemini-4-hydrogen-medium",
    "priority_dnas": ["Hương", "Bảo", "Anh Ba"],
    "comment_disabled_posts": {
        "7accba8f-23e2-43ff-aa20-19c766f5db10": "Cần mua số lượng lớn iPad, iMac, máy tính và iPhone cũ",
        "d82a70a0-439c-4a8d-8e11-a28a29393d14": "Ra mắt NEXORA Community",
    },
    "reel_enabled": False,
    "reel_max_pending": 5,
    "reel_max_per_day": 2,
    "reel_storage_limit_mb": 5120,
    "reel_video_provider": "omni",
}
RUNTIME_BOUNDS = {
    "parallel": (1, 10),
    "post_cooldown_minutes": (5, 1440),
    "reply_cooldown_minutes": (5, 1440),
    "activity_lookback_hours": (1, 168),
    "feed_pages": (1, 12),
    "reel_max_pending": (1, 20),
    "reel_max_per_day": (1, 10),
    "reel_storage_limit_mb": (512, 51200),
}
MAX_BACKUPS = 20
TAIL_BYTES = 256 * 1024
TIME_PREFIX = re.compile(r'"time"\s*:\s*"(\d{4}-\d{2}-\d{2})')
ERROR_STATUSES = frozenset({
    "inbox_unavailable",
    "feed_unavailable",
    "draft_error",
    "publish_error",
    "identity_error",
    "not_reviewed",
    "no_session",
})
NOTES = frozenset({"already_covered", "duplicate"})  # remarks written after a round, not what became of a draft
UI_TIMEOUT_STATUSES = frozenset({"inbox_unavailable", "feed_unavailable"})
MAX_RUNS = 100
MAX_ROWS = 100


def _atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _clean_line(value: object, label: str, limit: int, required: bool = False) -> str:
    if value is None:
        if required:
            raise ValueError(f"{label} không được để trống.")
        return ""
    if not isinstance(value, str):
        raise ValueError(f"{label} phải là chuỗi.")
    text = "".join(ch if ch.isprintable() else " " for ch in value).strip()
    if required and not text:
        raise ValueError(f"{label} không được để trống.")
    if len(text) > limit:
        raise ValueError(f"{label} tối đa {limit} ký tự.")
    return text


def _account_key(account: dict) -> str:
    email = str(account.get("email") or "")
    return email.split("@", 1)[0] if "@" in email else str(account.get("dna") or "").lower()


def _parse_iso(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=VN)


def _session_state(updated: str | None, last_event: dict | None) -> str:
    """missing, expired or ready. Expired is what the bot found the last time it opened the site."""
    if not updated:
        return "missing"
    if last_event and last_event["status"] == "no_session":
        seen, saved = _parse_iso(last_event["time"]), _parse_iso(updated)
        if seen and saved and seen > saved:
            return "expired"
    return "ready"


def _short_time(value: str | None) -> str:
    dt = _parse_iso(value)
    return dt.astimezone(VN).strftime("%H:%M %d/%m") if dt else "—"


def _tail_last_events(events_path: Path | None) -> dict[str, dict]:
    if not events_path or not events_path.is_file():
        return {}
    try:
        size = events_path.stat().st_size
        with events_path.open("rb") as handle:
            if size > TAIL_BYTES:
                handle.seek(size - TAIL_BYTES)
                handle.readline()  # discard partial first line
            chunk = handle.read().decode("utf-8", errors="replace")
    except OSError:
        return {}
    latest: dict[str, dict] = {}
    for line in chunk.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        identity = str(event.get("identity") or "")
        if not identity or identity == "Lượt chạy":
            continue
        latest[identity] = {
            "time": str(event.get("time") or ""),
            "status": str(event.get("status") or ""),
            "action": str(event.get("action") or ""),
            "reason": str(event.get("reason") or "")[:180],
        }
    return latest


def _new_day_bucket() -> dict:
    return {"counts": Counter(), "runs": [], "open_runs": {}, "personas": {}, "last_time": ""}


class CommunityAdmin:
    def __init__(
        self,
        roster_path: Path,
        sessions_dir: Path | None = None,
        events_path: Path | None = None,
        activity_dir: Path | None = None,
        bot_id: str = BOT_ID,
        runtime_config_path: Path | None = None,
    ) -> None:
        self.roster_path = Path(roster_path)
        self.sessions_dir = Path(sessions_dir) if sessions_dir else None
        self.events_path = Path(events_path) if events_path else None
        self.activity_dir = Path(activity_dir) if activity_dir else None
        self.bot_id = bot_id
        self.runtime_config_path = (
            Path(runtime_config_path)
            if runtime_config_path
            else (self.sessions_dir.parent / "runtime-config.json" if self.sessions_dir else self.roster_path.parent / "runtime-config.json")
        )

    def _load_roster(self) -> dict:
        if not self.roster_path.is_file():
            return {
                "owner": "AlexChu",
                "host": "gw-01",
                "runbook_version": "v1.0.22",
                "accounts": [],
            }
        data = json.loads(self.roster_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("accounts"), list):
            raise ValueError("File roster.json không đúng định dạng.")
        return data

    def activity_accounts(self) -> list[dict]:
        accounts = self._load_roster()["accounts"]
        seen = set()
        for account in accounts:
            if not isinstance(account, dict):
                raise ValueError("Tài khoản DNA không hợp lệ.")
            for field in ("dna", "display_name"):
                _clean_line(account.get(field), field, 200, required=True)
            former = account.get("former_display_names") or []
            if not isinstance(former, list) or not all(isinstance(name, str) for name in former):
                raise ValueError("Tên cũ không hợp lệ.")
            if account["dna"] in seen:
                raise ValueError("Trùng DNA.")
            seen.add(account["dna"])
        return accounts

    def _backup_roster(self) -> None:
        if not self.roster_path.is_file():
            return
        backup_dir = self.roster_path.parent / ".roster-backups"
        backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        target = backup_dir / f"roster-{stamp}.json"
        shutil.copy2(self.roster_path, target)
        os.chmod(target, 0o600)
        backups = sorted(backup_dir.glob("roster-*.json"))
        for stale in backups[:-MAX_BACKUPS]:
            try:
                stale.unlink()
            except OSError:
                pass

    def _save_roster(self, data: dict) -> None:
        self._backup_roster()
        _atomic_write(self.roster_path, data)
        if self.activity_dir:
            try:
                self.sync_activity(days=2)
            except OSError:
                pass

    def _validate_persona(self, payload: object, existing: dict | None = None) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu persona không hợp lệ.")
        dna = _clean_line(payload.get("dna", existing.get("dna") if existing else None), "DNA", 40, required=True)
        if any(sep in dna for sep in ("/", "\\")):
            raise ValueError("DNA không được chứa dấu / hoặc \\.")
        display_name = _clean_line(
            payload.get("display_name", existing.get("display_name") if existing else None),
            "Tên hiển thị",
            80,
            required=True,
        )
        email = _clean_line(
            payload.get("email", existing.get("email") if existing else None),
            "Email",
            160,
            required=True,
        )
        if not EMAIL_RE.fullmatch(email):
            raise ValueError("Email không hợp lệ.")
        acc_type = payload.get("type", existing.get("type") if existing else "Personal")
        if acc_type not in TYPES:
            raise ValueError("Loại tài khoản phải là Business hoặc Personal.")
        handle_raw = payload.get("page_handle", existing.get("page_handle") if existing else None)
        page_handle = _clean_line(handle_raw, "Page handle", 60) or None
        activation = payload.get("activation", existing.get("activation") if existing else "pending")
        if activation not in ACTIVATIONS:
            raise ValueError("Trạng thái kích hoạt không hợp lệ.")
        disclosure = payload.get(
            "identity_disclosure", existing.get("identity_disclosure") if existing else "needs_recheck"
        )
        if disclosure not in DISCLOSURES:
            raise ValueError("Trạng thái identity_disclosure không hợp lệ.")
        raw_profile = payload.get("profile", existing.get("profile") if existing else {})
        if not isinstance(raw_profile, dict):
            raise ValueError("profile phải là object.")
        profile = {
            "motivation": _clean_line(raw_profile.get("motivation"), "Động cơ", 600, required=True),
            "voice": _clean_line(raw_profile.get("voice"), "Giọng viết", 600, required=True),
            "when_to_skip": _clean_line(raw_profile.get("when_to_skip"), "Khi bỏ lượt", 600, required=True),
        }
        style = _clean_line(raw_profile.get("image_style", ((existing or {}).get("profile") or {}).get("image_style")), "Phong cách hình", 600)
        if style:
            profile["image_style"] = style
        raw_former = payload.get("former_display_names", existing.get("former_display_names", []) if existing else [])
        if isinstance(raw_former, str):
            former = [_clean_line(x, "Tên cũ", 80) for x in raw_former.split(",") if x.strip()]
        elif isinstance(raw_former, list):
            former = [_clean_line(x, "Tên cũ", 80) for x in raw_former if str(x).strip()]
        else:
            raise ValueError("former_display_names không hợp lệ.")
        former = [name for name in former if name][:20]

        merged = dict(existing or {})
        merged.update({
            "dna": dna,
            "type": acc_type,
            "email": email,
            "display_name": display_name,
            "page_handle": page_handle,
            "activation": activation,
            "identity_disclosure": disclosure,
            "profile": profile,
            "former_display_names": former,
        })
        merged.setdefault("full_name", None)
        merged.setdefault("staff_id", None)
        merged.setdefault("prod_session", "not_provisioned")
        return merged

    def get_roster(self) -> dict:
        data = self._load_roster()
        accounts = data.get("accounts", [])
        last_events = _tail_last_events(self.events_path)
        enriched = []
        business = personal = sessions_ready = 0
        for acc in accounts:
            key = _account_key(acc)
            session_file = self.sessions_dir / f"{key}.json" if self.sessions_dir else None
            has_sess = bool(session_file and session_file.is_file())
            sess_updated = None
            if has_sess and session_file:
                try:
                    sess_updated = iso(datetime.fromtimestamp(session_file.stat().st_mtime, tz=timezone.utc))
                except OSError:
                    sess_updated = None
            if acc.get("type") == "Business":
                business += 1
            elif acc.get("type") == "Personal":
                personal += 1
            name = str(acc.get("display_name") or acc.get("dna") or "")
            session_state = _session_state(sess_updated, last_events.get(name))
            if session_state == "ready":
                sessions_ready += 1
            enriched.append({
                "dna": acc.get("dna"),
                "type": acc.get("type"),
                "email": acc.get("email"),
                "display_name": name,
                "page_handle": acc.get("page_handle"),
                "activation": acc.get("activation", "pending"),
                "identity_disclosure": acc.get("identity_disclosure", "needs_recheck"),
                "former_display_names": acc.get("former_display_names") or [],
                "profile": acc.get("profile") or {"motivation": "", "voice": "", "when_to_skip": ""},
                "account_key": key,
                "session_exists": has_sess,
                "session_state": session_state,
                "session_updated_at": sess_updated,
                "last_event": last_events.get(name),
            })
        return {
            "summary": {
                "total": len(enriched),
                "business": business,
                "personal": personal,
                "sessions_ready": sessions_ready,
            },
            "options": {
                "types": list(TYPES),
                "activations": list(ACTIVATIONS),
                "disclosures": list(DISCLOSURES),
            },
            "accounts": enriched,
        }

    def add_persona(self, payload: object) -> dict:
        data = self._load_roster()
        accounts = data["accounts"]
        persona = self._validate_persona(payload)
        dna_key = persona["dna"].casefold()
        email_key = persona["email"].casefold()
        if any(str(a.get("dna") or "").casefold() == dna_key for a in accounts):
            raise ValueError(f"DNA '{persona['dna']}' đã tồn tại.")
        if any(str(a.get("email") or "").casefold() == email_key for a in accounts):
            raise ValueError(f"Email '{persona['email']}' đã tồn tại.")
        accounts.append(persona)
        self._save_roster(data)
        return self.get_roster()

    def update_persona(self, dna: str, payload: object) -> dict:
        data = self._load_roster()
        accounts = data["accounts"]
        idx = next((i for i, a in enumerate(accounts) if str(a.get("dna") or "") == dna), None)
        if idx is None:
            raise KeyError(f"Không tìm thấy persona '{dna}'.")
        existing = accounts[idx]
        updated = self._validate_persona(payload, existing=existing)
        new_dna = updated["dna"].casefold()
        new_email = updated["email"].casefold()
        for i, other in enumerate(accounts):
            if i == idx:
                continue
            if str(other.get("dna") or "").casefold() == new_dna:
                raise ValueError(f"DNA '{updated['dna']}' đã tồn tại.")
            if str(other.get("email") or "").casefold() == new_email:
                raise ValueError(f"Email '{updated['email']}' đã tồn tại.")
        accounts[idx] = updated
        self._save_roster(data)
        return self.get_roster()

    def delete_persona(self, dna: str) -> dict:
        data = self._load_roster()
        accounts = data["accounts"]
        idx = next((i for i, a in enumerate(accounts) if str(a.get("dna") or "") == dna), None)
        if idx is None:
            raise KeyError(f"Không tìm thấy persona '{dna}'.")
        if len(accounts) <= 1:
            raise ValueError("Không thể xóa persona cuối cùng trong danh sách.")
        accounts.pop(idx)
        self._save_roster(data)
        return self.get_roster()

    def get_runtime_config(self) -> dict:
        cfg = {
            "parallel": RUNTIME_DEFAULTS["parallel"],
            "post_cooldown_minutes": RUNTIME_DEFAULTS["post_cooldown_minutes"],
            "reply_cooldown_minutes": RUNTIME_DEFAULTS["reply_cooldown_minutes"],
            "activity_lookback_hours": RUNTIME_DEFAULTS["activity_lookback_hours"],
            "feed_pages": RUNTIME_DEFAULTS["feed_pages"],
            "agy_model": RUNTIME_DEFAULTS["agy_model"],
            "priority_dnas": list(RUNTIME_DEFAULTS["priority_dnas"]),
            "comment_disabled_posts": dict(RUNTIME_DEFAULTS["comment_disabled_posts"]),
            "reel_enabled": RUNTIME_DEFAULTS["reel_enabled"],
            "reel_max_pending": RUNTIME_DEFAULTS["reel_max_pending"],
            "reel_max_per_day": RUNTIME_DEFAULTS["reel_max_per_day"],
            "reel_storage_limit_mb": RUNTIME_DEFAULTS["reel_storage_limit_mb"],
            "reel_video_provider": RUNTIME_DEFAULTS["reel_video_provider"],
        }
        has_override = self.runtime_config_path.is_file()
        if has_override:
            try:
                raw = json.loads(self.runtime_config_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}
            if isinstance(raw, dict):
                for key, (low, high) in RUNTIME_BOUNDS.items():
                    val = raw.get(key)
                    if type(val) is int and low <= val <= high:
                        cfg[key] = val
                model = raw.get("agy_model")
                if isinstance(model, str) and MODEL_RE.fullmatch(model.strip()):
                    cfg["agy_model"] = model.strip()
                if isinstance(raw.get("priority_dnas"), list):
                    cfg["priority_dnas"] = [str(x).strip()[:40] for x in raw["priority_dnas"] if str(x).strip()][:50]
                if isinstance(raw.get("comment_disabled_posts"), dict):
                    cleaned = {}
                    for k, v in raw["comment_disabled_posts"].items():
                        try:
                            cleaned[str(UUID(str(k).strip()))] = str(v).strip()[:200]
                        except ValueError:
                            continue
                    cfg["comment_disabled_posts"] = cleaned
                if isinstance(raw.get("reel_enabled"), bool):
                    cfg["reel_enabled"] = raw["reel_enabled"]
                provider = raw.get("reel_video_provider")
                if isinstance(provider, str) and provider.strip() in REEL_PROVIDERS:
                    cfg["reel_video_provider"] = provider.strip()
        try:
            dnas = [str(a.get("dna")) for a in self._load_roster().get("accounts", []) if a.get("dna")]
        except ValueError:
            dnas = []
        return {
            "config": cfg,
            "defaults": RUNTIME_DEFAULTS,
            "bounds": {k: {"min": lo, "max": hi} for k, (lo, hi) in RUNTIME_BOUNDS.items()},
            "reel_providers": list(REEL_PROVIDERS),
            "has_override": has_override,
            "dnas": dnas,
        }

    def save_runtime_config(self, payload: object) -> dict:
        if not isinstance(payload, dict):
            raise ValueError("Dữ liệu cài đặt hoạt động không hợp lệ.")
        existing_cfg = self.get_runtime_config()["config"]
        clean: dict = {}
        for key, (low, high) in RUNTIME_BOUNDS.items():
            if key not in payload:
                clean[key] = existing_cfg[key] if key.startswith("reel_") else RUNTIME_DEFAULTS[key]
                continue
            val = payload[key]
            if type(val) is not int or not low <= val <= high:
                raise ValueError(f"{key} phải là số nguyên từ {low} đến {high}.")
            clean[key] = val
        model = payload.get("agy_model", existing_cfg["agy_model"])  # chosen in AI & Provider
        if not isinstance(model, str) or not MODEL_RE.fullmatch(model.strip()):
            raise ValueError("agy_model không hợp lệ (chỉ chữ, số và . _ : / -).")
        clean["agy_model"] = model.strip()

        raw_dnas = payload.get("priority_dnas", [])
        if not isinstance(raw_dnas, list) or len(raw_dnas) > 50:
            raise ValueError("priority_dnas phải là danh sách tối đa 50 DNA.")
        dnas: list[str] = []
        for item in raw_dnas:
            name = _clean_line(item, "Priority DNA", 40, required=True)
            if name not in dnas:
                dnas.append(name)
        clean["priority_dnas"] = dnas

        raw_disabled = payload.get("comment_disabled_posts", {})
        if not isinstance(raw_disabled, dict) or len(raw_disabled) > 200:
            raise ValueError("comment_disabled_posts phải là object tối đa 200 mục.")
        disabled: dict[str, str] = {}
        for post_id, label in raw_disabled.items():
            try:
                uid = str(UUID(str(post_id).strip()))
            except ValueError:
                raise ValueError(f"Post ID không phải UUID hợp lệ: {post_id}") from None
            disabled[uid] = _clean_line(label, "Ghi chú bài chặn", 200)
        clean["comment_disabled_posts"] = disabled

        if "reel_enabled" in payload:
            if not isinstance(payload["reel_enabled"], bool):
                raise ValueError("reel_enabled phải là boolean.")
            clean["reel_enabled"] = payload["reel_enabled"]
        else:
            clean["reel_enabled"] = existing_cfg["reel_enabled"]

        if "reel_video_provider" in payload:
            provider = payload["reel_video_provider"]
            if not isinstance(provider, str) or provider.strip() not in REEL_PROVIDERS:
                raise ValueError(f"reel_video_provider phải thuộc: {', '.join(REEL_PROVIDERS)}.")
            clean["reel_video_provider"] = provider.strip()
        else:
            clean["reel_video_provider"] = existing_cfg["reel_video_provider"]

        _atomic_write(self.runtime_config_path, clean)
        return self.get_runtime_config()

    def get_decision(self) -> dict:
        """The guidance of the deciding agent; the bot reads it at the start of each batch."""
        return dict(decision.read(self.runtime_config_path.parent), longest=decision.LONGEST,
                    default=decision.DEFAULT.read_text("utf-8").strip())

    def save_decision(self, payload: object) -> dict:
        if not isinstance(payload, dict) or payload.keys() != {"text", "enabled"}:
            raise ValueError("Dữ liệu điều phối không hợp lệ.")
        decision.save(self.runtime_config_path.parent, payload["text"], payload["enabled"])
        return self.get_decision()

    def _video_topic_counts(self, folder: Path) -> dict[int, dict[str, int]]:
        reels_db = folder / "reels" / "reels.sqlite3"
        if not reels_db.is_file():
            return {}
        try:
            return ReelStore(folder / "reels").topic_counts()
        except (OSError, ReelStoreError):
            return {}

    def get_topics(self) -> dict:
        folder = self.runtime_config_path.parent
        video_counts = self._video_topic_counts(folder)
        return dict(topics.view(folder, video_counts=video_counts), trending=trends.view(folder),
                    image_style=dict(decision.load(folder, decision.IMAGES), default=decision.IMAGES.read_text("utf-8").strip(), longest=decision.LONGEST), deciding=decision.read(folder)["enabled"], dnas=self._dnas(),
                    limits=dict(title=topics.TITLE, brief=topics.BRIEF, note=topics.NOTE, post_title=topics.POST_TITLE, post_text=topics.POST_TEXT))

    def _dnas(self) -> list[str]:
        return [account["dna"] for account in self.activity_accounts()]

    def change_topics(self, method: str, part: str, key: int | None, payload: object) -> tuple[str, list[str]]:
        """Saves one change. Returns what was done, for the audit log, and the searches it calls for: trends, research."""
        done = self._change_topics(method, part, key, payload)
        folder = self.runtime_config_path.parent
        short = part in ("topics", "trends", "trend-settings") and trends.fill(folder) > 0
        if part == "topic-posts" and payload == {"action": "redraw"}:
            return done, ["images"]
        if part != "topics":
            return done, []
        if method == "DELETE":
            return done, ["trends"] if short else []
        return done, ["research"] if topics.unsourced(folder) else []

    def _change_topics(self, method: str, part: str, key: int | None, payload: object) -> str:
        folder = self.runtime_config_path.parent
        if part == "topic-settings" and method == "PUT" and key is None:
            topics.save_settings(folder, payload)
            return (f"{'Duyệt từng bài' if payload['review'] else 'Chỉ duyệt chủ đề'}, tối đa {payload['daily']} bài mỗi ngày, cách nhau {payload['gap']} giờ")
        if part == "topics" and method == "POST" and key is not None:
            if payload != {"action": "research"}:
                raise ValueError("Yêu cầu không hợp lệ.")
            topics.seek_again(folder, key)
            return "Tìm lại nguồn cho chủ đề"
        if part == "topics" and (method == "POST") == (key is None) and method in ("POST", "PUT"):
            # A topic keeps a persona that was removed later; the owner can still save it.
            old = next((row["dnas"] for row in topics.view(folder)["topics"] if row["id"] == key), []) if key else []
            topics.save_topic(folder, payload, {*self._dnas(), *old}, key)
            return f"{'Thêm' if key is None else 'Sửa'} chủ đề ({payload['state']}): {payload['title']}"[:200]
        if part == "topics" and method == "DELETE" and key is not None:
            if trends.refuse(folder, key):
                return "Từ chối chủ đề gợi ý"
            topics.delete_topic(folder, key)
            if (folder / "reels" / "reels.sqlite3").is_file():
                try:
                    ReelStore(folder / "reels").cancel_by_topic(key, "Chủ đề đã bị xóa")
                except (OSError, ReelStoreError):
                    pass
            return "Xóa chủ đề"
        if part == "image-style" and method == "PUT" and key is None:
            if not isinstance(payload, dict) or payload.keys() != {"text"}:
                raise ValueError("Dữ liệu style hình không hợp lệ.")
            decision.store(folder, decision.IMAGES, payload["text"])
            return "Đổi style hình (image-style.md)"
        if part == "topic-posts" and method == "PUT" and key is not None and isinstance(payload, dict) and payload.get("action") in ("redraw", "drop"):
            return topics.change_images(folder, key, payload)
        if part == "topic-posts" and method == "PUT" and key is not None:
            return "Duyệt bài" if topics.decide(folder, key, payload) == "approved" else "Từ chối bài"
        if part == "trend-settings" and method == "PUT" and key is None:
            trends.save_settings(folder, payload)
            return f"Tự cập nhật xu hướng {'bật' if payload['active'] else 'tắt'}, mỗi {payload['hours']} giờ"
        if part == "trends" and method == "POST" and key is not None:
            action = payload.get("action") if isinstance(payload, dict) else None
            trends.mark(folder, key, action)
            return "Dùng gợi ý xu hướng" if action == "used" else "Bỏ qua gợi ý xu hướng"
        raise KeyError("Không tìm thấy.")

    def reset_runtime_config(self) -> dict:
        if self.runtime_config_path.is_file():
            self.runtime_config_path.unlink()
        return self.get_runtime_config()

    def _scan_events(self, cutoff_day: str) -> tuple[dict[str, dict], dict[str, dict], str]:
        day_data: dict[str, dict] = {}
        last_persona_event: dict[str, dict] = {}
        latest_event_day = ""
        if not self.events_path or not self.events_path.is_file():
            return day_data, last_persona_event, latest_event_day
        with self.events_path.open("r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                match = TIME_PREFIX.search(line)
                if not match:
                    continue
                ev_day = match.group(1)
                if ev_day > latest_event_day:
                    latest_event_day = ev_day
                if ev_day < cutoff_day:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                ev_time = str(event.get("time") or "")
                status = str(event.get("status") or "")
                identity = str(event.get("identity") or "")
                slot = str(event.get("slot") or "")
                if identity and identity != "Lượt chạy":
                    last_persona_event[identity] = {
                        "time": ev_time,
                        "status": status,
                        "action": str(event.get("action") or ""),
                        "reason": str(event.get("reason") or "")[:180],
                    }
                bucket = day_data.setdefault(ev_day, _new_day_bucket())
                if ev_time > bucket["last_time"]:
                    bucket["last_time"] = ev_time
                if status:
                    bucket["counts"][status] += 1
                if identity and identity != "Lượt chạy":
                    pstats = bucket["personas"].setdefault(
                        identity,
                        {"verified": 0, "errors": 0, "last_status": "", "last_time": ""},
                    )
                    if status == "verified":
                        pstats["verified"] += 1
                    elif status in ERROR_STATUSES:
                        pstats["errors"] += 1
                    if ev_time >= pstats["last_time"] and status not in NOTES:
                        pstats["last_time"] = ev_time
                        pstats["last_status"] = status
                elif identity == "Lượt chạy":
                    if status == "started":
                        run_rec = {
                            "id": event.get("run_id") or f"{slot}:{ev_time}",
                            "started_at": ev_time,
                            "finished_at": None,
                            "status": "running",
                            "summary": str(event.get("reason") or f"Lượt {slot}")[:300],
                            "agent": {"vendor": "agy", "model": "Chưa xác định"},
                        }
                        bucket["open_runs"][slot] = run_rec
                        bucket["runs"].append(run_rec)
                    elif status in ("finished", "cycle_incomplete", "source_pause"):
                        run_rec = bucket["open_runs"].get(slot)
                        if run_rec is None:
                            continue
                        if isinstance(event.get("model"), str) and event["model"]:
                            run_rec["agent"]["model"] = event["model"][:80]
                        if status == "finished":
                            run_rec["status"] = "ok"
                            run_rec["finished_at"] = ev_time
                            run_rec["summary"] = str(event.get("reason") or "Hoàn tất lượt xoay vòng.")[:300]
                            bucket["open_runs"].pop(slot, None)
                        elif status == "cycle_incomplete":
                            run_rec["status"] = "warning"
                            run_rec["finished_at"] = ev_time
                            run_rec["summary"] = str(event.get("reason") or "Lượt chưa hoàn tất.")[:300]
                            bucket["open_runs"].pop(slot, None)
                        else:
                            run_rec["status"] = "warning"
                            run_rec["summary"] = f"Tạm dừng Source Mirror: {event.get('reason') or ''}"[:300]
        return day_data, last_persona_event, latest_event_day

    def _build_day(
        self,
        day_text: str,
        accounts: list[dict],
        bucket: dict | None,
        last_persona_event: dict[str, dict],
        updated_at: str,
        latest_ui_timeout_note: str = "",
    ) -> dict:
        session_ready = 0
        missing_dnas: list[str] = []
        persona_rows: list[list[str]] = []
        p_buckets = bucket["personas"] if bucket else {}
        for acc in accounts[:MAX_ROWS]:
            dna = str(acc.get("dna") or "")
            name = str(acc.get("display_name") or dna)
            has_sess = bool(self.sessions_dir and (self.sessions_dir / f"{_account_key(acc)}.json").is_file())
            if has_sess:
                session_ready += 1
            else:
                missing_dnas.append(dna)
            ps = p_buckets.get(name, {})
            last_ev = last_persona_event.get(name)
            last_label = (
                f"{ps['last_status']} ({_short_time(ps['last_time'])})"
                if ps.get("last_status")
                else (f"{last_ev['status']} ({_short_time(last_ev['time'])})" if last_ev else "—")
            )
            persona_rows.append([
                dna,
                name,
                str(acc.get("type") or ""),
                str(acc.get("page_handle") or "—"),
                "Sẵn sàng" if has_sess else "Thiếu",
                str(ps.get("verified", 0)),
                str(ps.get("errors", 0)),
                last_label,
            ])
        counts = bucket["counts"] if bucket else Counter()
        verified = int(counts.get("verified", 0))
        errors = sum(int(counts.get(k, 0)) for k in ERROR_STATUSES)
        pauses = int(counts.get("source_pause", 0))
        ui_timeouts = sum(int(counts.get(k, 0)) for k in UI_TIMEOUT_STATUSES)
        raw_runs = bucket["runs"] if bucket else []
        runs = []
        for rec in raw_runs[-MAX_RUNS:]:
            item = dict(rec)
            if item["status"] == "running" and not item["finished_at"]:
                item["status"] = "warning"
                item["finished_at"] = bucket["last_time"] or updated_at if bucket else updated_at
            runs.append(item)
        metrics = [
            {"key": "total", "label": "Tổng persona", "value": len(accounts), "unit": ""},
            {"key": "sessions", "label": "Session sẵn sàng", "value": session_ready, "unit": ""},
            {"key": "verified", "label": "Verified", "value": verified, "unit": ""},
            {"key": "errors", "label": "Lỗi/Timeout", "value": errors, "unit": ""},
            {"key": "source_pause", "label": "Source Mirror pause", "value": pauses, "unit": ""},
            {"key": "runs", "label": "Lượt chạy", "value": len(raw_runs), "unit": ""},
        ]
        attention = []
        if missing_dnas:
            attention.append({
                "level": "warning",
                "text": f"Thiếu file session cho {len(missing_dnas)} persona: {', '.join(missing_dnas[:10])}",
                "hint": "Mở tab Personas và bấm Đăng nhập Nexora.",
            })
        if ui_timeouts >= 5:
            attention.append({
                "level": "action",
                "text": f"Playwright timeout {ui_timeouts} lần khi mở Feed/Inbox trên Nexora Community.",
                "hint": "Kiểm tra lại UI locator Feed/Inbox hoặc hạn đăng nhập của session trước khi bật lịch.",
            })
        elif latest_ui_timeout_note and not bucket:
            attention.append({
                "level": "info",
                "text": latest_ui_timeout_note,
                "hint": "Kiểm tra lại UI locator Feed/Inbox trên Nexora Community trước khi bật lại lịch.",
            })
        if pauses >= 3:
            attention.append({
                "level": "warning",
                "text": f"Tạm dừng {pauses} lần do Source Mirror đang giữ khóa.",
                "hint": "Kiểm tra lịch chạy NailHub Source Mirror nếu lặp lại liên tục.",
            })
        sections = [{
            "title": f"Danh sách Persona ({len(accounts)})",
            "columns": ["DNA", "Tên hiển thị", "Loại", "Handle", "Session", "Verified", "Lỗi", "Gần nhất"],
            "rows": persona_rows,
        }]
        if counts:
            sections.append({
                "title": "Thống kê sự kiện trong ngày",
                "columns": ["Trạng thái", "Số lượt"],
                "rows": [[k, str(v)] for k, v in counts.most_common(MAX_ROWS)],
            })
        return {
            "schema": 1,
            "bot": self.bot_id,
            "day": day_text,
            "updated_at": updated_at,
            "runs": runs,
            "metrics": metrics,
            "attention": attention,
            "sections": sections,
        }

    def sync_activity(self, days: int = 14, now: datetime | None = None) -> dict:
        if not self.activity_dir:
            raise ValueError("Chưa cấu hình activity_dir.")
        current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        today_vn = current.astimezone(VN).date()
        cutoff_day = (today_vn - timedelta(days=max(1, days) - 1)).isoformat()
        accounts = self._load_roster().get("accounts", [])
        bot_dir = self.activity_dir / self.bot_id
        _atomic_write(bot_dir / "bot.json", {
            "schema": 1,
            "id": self.bot_id,
            "name": f"Nexora Community ({len(accounts)} Personas)",
            "description": "Đội AI Personas tương tác trên Nexora Community (xoay vòng draft, kiểm duyệt và phản hồi).",
            "schedule": "Mỗi 5 phút (rotation)",
            "stale_after_hours": 6,
            "unit": "nexora-community-live.timer",
            "unit_scope": "user",
        })
        day_data, last_persona_event, latest_event_day = self._scan_events(cutoff_day)
        latest_note = ""
        if latest_event_day and latest_event_day in day_data:
            timeouts = sum(int(day_data[latest_event_day]["counts"].get(k, 0)) for k in UI_TIMEOUT_STATUSES)
            if timeouts >= 5:
                d = date.fromisoformat(latest_event_day)
                latest_note = f"Ngày hoạt động gần nhất ({d:%d/%m/%Y}) có {timeouts} lỗi timeout Feed/Inbox."
        written: list[str] = []
        updated_iso = current.strftime("%Y-%m-%dT%H:%M:%SZ")
        for day_text in sorted(day_data):
            bucket = day_data[day_text]
            dt_stamp = _parse_iso(bucket["last_time"] or updated_iso)
            stamp_iso = dt_stamp.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if dt_stamp else updated_iso
            _atomic_write(bot_dir / f"{day_text}.json", self._build_day(day_text, accounts, bucket, last_persona_event, stamp_iso))
            written.append(day_text)
        today_text = today_vn.isoformat()
        if today_text not in day_data:
            _atomic_write(
                bot_dir / f"{today_text}.json",
                self._build_day(today_text, accounts, None, last_persona_event, updated_iso, latest_note),
            )
            written.append(today_text)
        return {"bot_id": self.bot_id, "personas": len(accounts), "days_written": written, "latest_event_day": latest_event_day or None}
