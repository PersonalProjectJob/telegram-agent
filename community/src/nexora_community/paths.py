"""Configurable runtime paths with backwards-compatible defaults for gw-01."""

from __future__ import annotations

import os
from pathlib import Path


DEFAULT_DATA_ROOT = Path("/data/repos/nexora-bot-hub/data")


def _env_path(name: str, default: Path) -> Path:
    value = os.environ.get(name, "").strip()
    return Path(value).expanduser() if value else default


def data_root() -> Path:
    return _env_path("NEXORA_COMMUNITY_DATA_ROOT", DEFAULT_DATA_ROOT)


def draft_dir() -> Path:
    return _env_path("NEXORA_COMMUNITY_DRAFT_DIR", data_root() / "community-draft")


def prod_dir() -> Path:
    return _env_path("NEXORA_COMMUNITY_PROD_DIR", data_root() / "community-prod")


def roster_path() -> Path:
    return _env_path("NEXORA_COMMUNITY_ROSTER", draft_dir() / "roster.json")


def sessions_dir() -> Path:
    return prod_dir() / "sessions"


def rotation_dir() -> Path:
    return prod_dir() / "rotation"


def browsers_dir() -> Path:
    return prod_dir() / "browsers"


def activity_dir() -> Path:
    return _env_path("NEXORA_COMMUNITY_ACTIVITY_DIR", data_root() / "bot-activity")


def runtime_config_path() -> Path:
    return _env_path("NEXORA_COMMUNITY_RUNTIME_CONFIG", prod_dir() / "runtime-config.json")


def reels_dir() -> Path:
    return _env_path("NEXORA_COMMUNITY_REELS_DIR", prod_dir() / "reels")
