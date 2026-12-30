"""Runtime operational settings loader for Nexora Community AI Personas."""

from __future__ import annotations

import json
import re
from pathlib import Path
from uuid import UUID

from . import paths

MODEL_RE = re.compile(r"^[A-Za-z0-9._:/-]{1,80}$")
REEL_VIDEO_PROVIDERS = ("omni", "kling", "seedance", "mock")

DEFAULTS = {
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

BOUNDS = {
    "parallel": (1, 10),
    "post_cooldown_minutes": (5, 1440),
    "reply_cooldown_minutes": (5, 1440),
    "activity_lookback_hours": (1, 168),
    "feed_pages": (1, 12),
    "reel_max_pending": (1, 30),
    "reel_max_per_day": (1, 20),
    "reel_storage_limit_mb": (256, 51200),
}


def _valid_uuid(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        return str(UUID(value.strip()))
    except (ValueError, AttributeError):
        return None


def load_runtime_config(path: Path | None = None) -> dict:
    """Merge validated overrides from runtime-config.json over DEFAULTS.

    Corrupt or out-of-range fields are ignored so automation never crashes at startup.
    """
    cfg = {
        "parallel": DEFAULTS["parallel"],
        "post_cooldown_minutes": DEFAULTS["post_cooldown_minutes"],
        "reply_cooldown_minutes": DEFAULTS["reply_cooldown_minutes"],
        "activity_lookback_hours": DEFAULTS["activity_lookback_hours"],
        "feed_pages": DEFAULTS["feed_pages"],
        "agy_model": DEFAULTS["agy_model"],
        "priority_dnas": list(DEFAULTS["priority_dnas"]),
        "comment_disabled_posts": dict(DEFAULTS["comment_disabled_posts"]),
        "reel_enabled": DEFAULTS["reel_enabled"],
        "reel_max_pending": DEFAULTS["reel_max_pending"],
        "reel_max_per_day": DEFAULTS["reel_max_per_day"],
        "reel_storage_limit_mb": DEFAULTS["reel_storage_limit_mb"],
        "reel_video_provider": DEFAULTS["reel_video_provider"],
    }
    target = Path(path) if path is not None else paths.runtime_config_path()
    if not target.is_file():
        return cfg
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return cfg
    if not isinstance(raw, dict):
        return cfg

    for key, (low, high) in BOUNDS.items():
        val = raw.get(key)
        if type(val) is int and low <= val <= high:
            cfg[key] = val

    model = raw.get("agy_model")
    if isinstance(model, str) and MODEL_RE.fullmatch(model.strip()):
        cfg["agy_model"] = model.strip()

    raw_dnas = raw.get("priority_dnas")
    if isinstance(raw_dnas, list) and len(raw_dnas) <= 50:
        dnas: list[str] = []
        for item in raw_dnas:
            if isinstance(item, str):
                name = item.strip()[:40]
                if name and name not in dnas:
                    dnas.append(name)
        cfg["priority_dnas"] = dnas

    raw_disabled = raw.get("comment_disabled_posts")
    if isinstance(raw_disabled, dict) and len(raw_disabled) <= 200:
        cleaned: dict[str, str] = {}
        for post_id, label in raw_disabled.items():
            uid = _valid_uuid(post_id)
            if uid and isinstance(label, str):
                cleaned[uid] = label.strip()[:200]
        cfg["comment_disabled_posts"] = cleaned

    if isinstance(raw.get("reel_enabled"), bool):
        cfg["reel_enabled"] = raw["reel_enabled"]

    provider = raw.get("reel_video_provider")
    if isinstance(provider, str) and provider.strip() in REEL_VIDEO_PROVIDERS:
        cfg["reel_video_provider"] = provider.strip()

    return cfg
