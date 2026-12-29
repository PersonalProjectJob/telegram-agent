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
    controllable: bool = False


@dataclass
class DealsConfig:
    bot_id: str = "nexora-deals"
    data_dir: Path | None = None
    rules_dir: Path | None = None


@dataclass
class CommunityConfig:
    bot_id: str = "nexora-community"
    roster_path: Path | None = None
    sessions_dir: Path | None = None
    events_path: Path | None = None
    runtime_config_path: Path | None = None
    draft_timer: str = "nexora-community-draft.timer"
    dryrun_service: str = "nexora-community-dryrun.service"
    audit_service: str = "nexora-community-audit.service"
    draft_service: str = "nexora-community-draft.service"


@dataclass
class ManagementConfig:
    enabled: bool = False
    deals: DealsConfig | None = None
    community: CommunityConfig | None = None
    audit_log_path: Path | None = None
    systemd_user_dir: Path = field(default_factory=lambda: Path("~/.config/systemd/user").expanduser())


@dataclass
class Config:
    host: str = "127.0.0.1"
    port: int = 8790
    activity_dir: Path = field(default_factory=lambda: Path("/data/repos/nexora-bot-hub/data/bot-activity"))
    password_file: Path | None = None
    bots: list[BotEntry] = field(default_factory=list)
    management: ManagementConfig = field(default_factory=ManagementConfig)
    demo: bool = False
    ai: dict | None = None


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
    if "controllable" in raw:
        if not isinstance(raw["controllable"], bool):
            raise ConfigError(f"bot {entry.id}: controllable must be a boolean")
        if raw["controllable"] and (entry.unit_scope != "user" or not entry.unit or entry.unit == "bot-hub.service"):
            raise ConfigError(f"bot {entry.id}: controllable requires a user unit other than bot-hub.service")
        entry.controllable = raw["controllable"]
    return entry


def _resolve_path(base: Path, raw: object, label: str) -> Path:
    if not isinstance(raw, str) or not raw:
        raise ConfigError(f"{label} must be a path")
    resolved = Path(raw).expanduser()
    return resolved if resolved.is_absolute() else base / resolved


def _management(raw: object, base: Path) -> ManagementConfig:
    if raw is None:
        return ManagementConfig()
    if not isinstance(raw, dict):
        raise ConfigError("management must be an object")
    enabled = raw.get("enabled", False)
    if not isinstance(enabled, bool):
        raise ConfigError("management.enabled must be a boolean")
    deals_cfg = None
    if isinstance(raw.get("deals"), dict):
        d = raw["deals"]
        bot_id = d.get("bot_id", "nexora-deals")
        if not valid_bot_id(bot_id):
            raise ConfigError("management.deals.bot_id must be a valid bot id")
        deals_cfg = DealsConfig(
            bot_id=bot_id,
            data_dir=_resolve_path(base, d["data_dir"], "management.deals.data_dir") if d.get("data_dir") else None,
            rules_dir=_resolve_path(base, d["rules_dir"], "management.deals.rules_dir") if d.get("rules_dir") else None,
        )
    elif raw.get("deals") is not None:
        raise ConfigError("management.deals must be an object")
    community_cfg = None
    if isinstance(raw.get("community"), dict):
        c = raw["community"]
        bot_id = c.get("bot_id", "nexora-community")
        if not valid_bot_id(bot_id):
            raise ConfigError("management.community.bot_id must be a valid bot id")
        unit_fields = {}
        for key, default_val, suffix in (
            ("draft_timer", "nexora-community-draft.timer", ".timer"),
            ("dryrun_service", "nexora-community-dryrun.service", ".service"),
            ("audit_service", "nexora-community-audit.service", ".service"),
            ("draft_service", "nexora-community-draft.service", ".service"),
        ):
            val = c.get(key, default_val)
            if not isinstance(val, str) or not valid_unit(val) or not val.endswith(suffix):
                raise ConfigError(f"management.community.{key} must be a valid {suffix} unit")
            unit_fields[key] = val
        community_cfg = CommunityConfig(
            bot_id=bot_id,
            roster_path=_resolve_path(base, c["roster_path"], "management.community.roster_path") if c.get("roster_path") else None,
            sessions_dir=_resolve_path(base, c["sessions_dir"], "management.community.sessions_dir") if c.get("sessions_dir") else None,
            events_path=_resolve_path(base, c["events_path"], "management.community.events_path") if c.get("events_path") else None,
            runtime_config_path=(
                _resolve_path(base, c["runtime_config_path"], "management.community.runtime_config_path")
                if c.get("runtime_config_path")
                else None
            ),
            **unit_fields,
        )
    elif raw.get("community") is not None:
        raise ConfigError("management.community must be an object")
    audit_log_path = (
        _resolve_path(base, raw["audit_log_path"], "management.audit_log_path")
        if raw.get("audit_log_path")
        else (base / "audit.jsonl" if enabled else None)
    )
    systemd_user_dir = (
        _resolve_path(base, raw["systemd_user_dir"], "management.systemd_user_dir")
        if raw.get("systemd_user_dir")
        else Path("~/.config/systemd/user").expanduser()
    )
    return ManagementConfig(
        enabled=enabled,
        deals=deals_cfg,
        community=community_cfg,
        audit_log_path=audit_log_path,
        systemd_user_dir=systemd_user_dir,
    )


def load(path: str | os.PathLike) -> Config:
    source = Path(path)
    base = source.resolve().parent
    try:
        raw = json.loads(source.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        raise ConfigError("config file is missing or not valid JSON") from None
    if not isinstance(raw, dict):
        raise ConfigError("config must be a JSON object")
    config = Config()
    config.demo = raw.get("demo") is True
    if raw.get("ai") is not None and not config.demo:
        if not isinstance(raw["ai"], dict):
            raise ConfigError("ai must be an object")
        config.ai = raw["ai"]
    if "bind" in raw:
        config.host, config.port = parse_bind(raw["bind"])
    for key in ("activity_dir", "password_file"):
        if key in raw:
            setattr(config, key, _resolve_path(base, raw[key], key))
    bots = raw.get("bots", [])
    if not isinstance(bots, list):
        raise ConfigError("bots must be a list")
    config.bots = [_bot(item) for item in bots]
    if len({b.id for b in config.bots}) != len(config.bots):
        raise ConfigError("bot ids in config must be unique")
    config.management = _management(raw.get("management"), base)
    return config
