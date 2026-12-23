from __future__ import annotations

import ipaddress
import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .activity import MAX_STALE_HOURS, clean_text, valid_bot_id, valid_unit

TAILSCALE = ipaddress.ip_network("100.64.0.0/10")


class ConfigError(Exception):
    """Startup refusal; the message is safe to print."""


@dataclass
class BotEntry:
    id: str
    name: str = ""
    description: str = ""
    schedule: str = ""
    stale_after_hours: float | None = None
    unit: str = ""
    unit_scope: str = "user"
    link: str = ""


@dataclass
class Config:
    host: str = "127.0.0.1"
    port: int = 8790
    activity_dir: Path = field(default_factory=lambda: Path("~/bot-activity").expanduser())
    password_file: Path | None = None
    bots: list[BotEntry] = field(default_factory=list)


def safe_link(value: object) -> str:
    if not isinstance(value, str) or len(value) > 500 or any(c.isspace() or not c.isprintable() for c in value):
        return ""
    try:
        parts = urlsplit(value)
    except ValueError:
        return ""
    return value if parts.scheme in ("http", "https") and parts.netloc else ""


def parse_bind(value: object) -> tuple[str, int]:
    """Accept only loopback or a Tailscale address."""
    if not isinstance(value, str) or ":" not in value:
        raise ConfigError("bind must look like 127.0.0.1:8790")
    host, _, port_text = value.rpartition(":")
    host = host.strip("[]")
    if host == "localhost":
        host = "127.0.0.1"
    try:
        address = ipaddress.ip_address(host)
        port = int(port_text)
    except ValueError:
        raise ConfigError("bind must be an IP address and a port") from None
    if not 0 <= port <= 65535:
        raise ConfigError("bind port out of range")
    if not address.is_loopback and not (address.version == 4 and address in TAILSCALE):
        raise ConfigError("bind must be loopback or a Tailscale 100.64.0.0/10 address")
    return str(address), port


def is_loopback(host: str) -> bool:
    return ipaddress.ip_address(host).is_loopback


def _bot(raw: object) -> BotEntry:
    if not isinstance(raw, dict) or not valid_bot_id(raw.get("id")):
        raise ConfigError("every entry in bots needs a valid id")
    entry = BotEntry(raw["id"])
    for key, limit in (("name", 80), ("description", 300), ("schedule", 80)):
        if isinstance(raw.get(key), str):
            setattr(entry, key, clean_text(raw[key], limit))
    hours = raw.get("stale_after_hours")
    if hours is not None:
        if type(hours) not in (int, float) or not 0 < hours <= MAX_STALE_HOURS:
            raise ConfigError(f"bot {entry.id}: stale_after_hours must be a positive number")
        entry.stale_after_hours = hours
    if raw.get("unit"):
        if not valid_unit(raw["unit"]):
            raise ConfigError(f"bot {entry.id}: invalid unit name")
        entry.unit = raw["unit"]
    entry.unit_scope = raw.get("unit_scope", "user")
    if entry.unit_scope not in ("user", "system"):
        raise ConfigError(f"bot {entry.id}: unit_scope must be user or system")
    if raw.get("link"):
        entry.link = safe_link(raw["link"])
        if not entry.link:
            raise ConfigError(f"bot {entry.id}: link must be http or https")
    return entry


def load(path: str | os.PathLike) -> Config:
    source = Path(path)
    try:
        raw = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        raise ConfigError("config file is missing or not valid JSON") from None
    if not isinstance(raw, dict):
        raise ConfigError("config must be a JSON object")
    config = Config()
    if "bind" in raw:
        config.host, config.port = parse_bind(raw["bind"])
    for key in ("activity_dir", "password_file"):
        if key in raw:
            if not isinstance(raw[key], str) or not raw[key]:
                raise ConfigError(f"{key} must be a path")
            resolved = Path(raw[key]).expanduser()
            setattr(config, key, resolved if resolved.is_absolute() else source.resolve().parent / resolved)
    bots = raw.get("bots", [])
    if not isinstance(bots, list):
        raise ConfigError("bots must be a list")
    config.bots = [_bot(item) for item in bots]
    if len({b.id for b in config.bots}) != len(config.bots):
        raise ConfigError("bot ids in config must be unique")
    return config
