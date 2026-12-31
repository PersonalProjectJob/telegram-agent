"""Several subscription accounts of one vendor CLI, and which one a bot uses next.

`main` is the login the CLI has by itself. Every other account has a folder of its own, which the CLI takes for its home.
Bot Hub adds, orders and removes accounts. A bot takes the first one that does not rest and lets it rest when the vendor
says that its quota is used up or that it is signed out. Nothing here reads or copies a credential.
The API keys of DeepSeek and Gemini take turns by the same list. A further key is a file here instead of a folder, see paid.py.
"""
import json
import os
from pathlib import Path
import re
import tempfile
import time

VENDORS = ("codex", "claude", "agy")
ROOT = Path.home() / ".config/bot-agents/accounts"
MAIN = "main"
ID = re.compile(r"[0-9a-f]{8}")
PROBE = 3600  # an account is tried again this often, because a quota may come back early
SHORT = 600  # after a rate limit without a time, or a failed sign-in

_SPAN = re.compile(r"(\d+)\s*(days?|d|hours?|hrs?|h|minutes?|mins?|m|seconds?|secs?|s)(?![a-z])", re.I)
_UNIT = {"d": 86400, "h": 3600, "m": 60, "s": 1}


def home(vendor: str, account: str) -> Path:
    if vendor not in VENDORS or not ID.fullmatch(account):
        raise ValueError("unknown account")
    return ROOT / vendor / account


def env(vendor: str, account: str) -> dict:
    """What a CLI needs in its environment to use this account."""
    if account == MAIN:
        return {}
    folder = str(home(vendor, account))
    if vendor == "agy":  # the keyring holds one login for the whole user; without a bus agy keeps it in its home
        return {"HOME": folder, "DBUS_SESSION_BUS_ADDRESS": "disabled:"}
    return {"CODEX_HOME" if vendor == "codex" else "CLAUDE_CONFIG_DIR": folder}


def key_file(vendor: str, account: str) -> Path:
    """Where a further API key of a paid vendor lies."""
    if not re.fullmatch(r"[a-z]+", vendor) or not ID.fullmatch(account):
        raise ValueError("unknown account")
    return ROOT / vendor / f"{account}.json"


def order(vendor: str) -> list[str]:
    """The accounts, the preferred one first. OSError or ValueError when the list cannot be read."""
    try:
        found = json.loads((ROOT / vendor / "order.json").read_text("ascii"))
    except FileNotFoundError:
        return [MAIN]
    if not isinstance(found, list) or not all(isinstance(a, str) and (a == MAIN or ID.fullmatch(a)) for a in found):
        raise ValueError("damaged account list")
    return list(dict.fromkeys(found)) or [MAIN]


def _write(path: Path, value: object) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".new-")
    try:
        with os.fdopen(handle, "w", encoding="ascii") as out:
            json.dump(value, out)
        os.replace(temp, path)
    except OSError:
        os.unlink(temp)
        raise


def save_order(vendor: str, accounts: list[str]) -> None:
    _write(ROOT / vendor / "order.json", accounts)


def _note(vendor: str, account: str, model: str) -> Path:
    # One file for each model: agy counts its groups of models apart, and parallel calls never write over each other.
    return ROOT / vendor / f"{account}.{re.sub(r'[^A-Za-z0-9_-]', '_', model or 'default')}.rest"


def _resting(path: Path, now: float) -> dict | None:
    try:
        row = json.loads(path.read_text("ascii"))
        return row if now < row["until"] <= now + PROBE and row["why"] in ("quota", "auth") else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def rests(vendor: str, account: str, now: float | None = None) -> list[dict]:
    """Why this account is passed over at the moment, one row for each model."""
    now = time.time() if now is None else now
    found = [_resting(path, now) for path in sorted((ROOT / vendor).glob(account + ".*.rest"))]
    return [row for row in found if row]


def ready(vendor: str, model: str = "", now: float | None = None) -> list[str]:
    """The accounts to try for this model, in order. An unreadable list leaves the login the bots always had."""
    now = time.time() if now is None else now
    try:
        accounts = order(vendor)
    except (OSError, ValueError):
        return [MAIN]
    if len(accounts) < 2:  # nothing to switch to
        return accounts
    return [a for a in accounts if not any(
        (row["why"] == "auth" or row["model"] == (model or "default")) for row in rests(vendor, a, now))]


def reset(hint: str, now: float) -> float | None:
    """When the vendor says the quota comes back: "Resets in 151h10m45s", "try again in 3 days 4 hours", "|1767200000"."""
    if found := re.search(r"\|(\d{10})\b", hint):
        return float(found[1])
    if found := re.search(r"(?:resets?|try again|retry|refresh\w*)\s+(?:in|after)\s+([^.\n]{1,60})", hint, re.I):
        seconds = sum(int(n) * _UNIT[unit[0].lower()] for n, unit in _SPAN.findall(found[1]))
        return now + seconds if seconds else None
    return None


def reason(hint: str) -> str | None:
    """quota or auth when another account may do better, None for every other failure."""
    if re.search(r"\b429\b|quota|rate.limit|(?:usage|session|weekly).limit|resource.exhausted|hit your limit", hint, re.I):
        return "quota"
    if re.search(r"authenticat|unauthorized|\b401\b|(?:required|please).*(?:sign|log).?in|not (?:logged|signed) in", hint, re.I):
        return "auth"
    return None


def rest(vendor: str, account: str, model: str, why: str, hint: str = "", now: float | None = None) -> None:
    """Passes this account over for a while. Without a second account nothing changes for the bots."""
    now = time.time() if now is None else now
    back = reset(hint, now) if why == "quota" else None
    try:
        if len(order(vendor)) > 1:
            _write(_note(vendor, account, model), dict(why=why, model=model or "default", reset=back,
                                                       until=now + min(PROBE, max(30, back - now) if back else SHORT)))
    except (OSError, ValueError):
        pass  # the next call finds out again


def wake(vendor: str, account: str) -> None:
    for path in (ROOT / vendor).glob(account + ".*.rest"):
        path.unlink(missing_ok=True)
