"""The monthly cost cap of each paid vendor, over all its keys and all bots together, and the prices it is counted with.
A key may have a cap of its own below that one: then another key takes over when it is reached.

Before a call its highest possible cost is set aside; when that no longer fits under the cap the call is not sent.
Afterwards the real cost takes its place. A call that was cut off keeps the highest cost, because nobody knows what
the vendor charged. When this file cannot be read or written nothing is sent at all.
"""
from contextlib import closing
import datetime as dt
from pathlib import Path
import re
import sqlite3
import time
import uuid

LEDGER = Path.home() / ".config/bot-agents/spend.sqlite3"
VENDORS = ("deepseek", "gemini")
DEFAULT = 10.0  # USD a month until the owner sets another in Bot Hub
HIGHEST = {"USD": 1000.0, "CNY": 7000.0}
# A DeepSeek account is billed in one of two currencies, each with its own price list. Every price of a model has the
# same ratio between the lists, so the ledger stays in USD and this gives the exact CNY price (2 / 0.30, 9 / 1.32).
CNY = {"deepseek-flash": 2 / 0.30, "deepseek-v4-pro": 9 / 1.32}
CURRENCIES = {"deepseek": ("USD", "CNY"), "gemini": ("USD",)}
VN = dt.timezone(dt.timedelta(hours=7))

# USD per million tokens: input, cached input, output. Read on 2026-12-30 from api-docs.deepseek.com and
# ai.google.dev. A model without a price cannot be held under a cap, so it is refused.
VERSION = "2026-12-30"
PEAK = {"deepseek-flash": (0.30, 0.006, 1.20), "deepseek-v4-pro": (1.32, 0.044, 3.96)}
GEMINI = {
    "gemini-4-hydrogen": (1.50, 0.075, 7.50), "gemini-helium": (1.50, 0.075, 7.50),
    "gemini-4-carbon": (4, 0.20, 20), "gemini-4-neon": (3, 0.15, 15),
    "gemini-3.8-flash": (1.50, 0.15, 7.50), "gemini-3.6-flash": (1.50, 0.15, 7.50),
    "gemini-3.5-flash-lite": (0.30, 0.03, 2.50), "gemini-3.1-flash-lite": (0.25, 0.025, 1.50),
}
# Models that draw: input, text and thinking, pictures or video (USD per million tokens), and the tokens of one unit:
# a second of 720p video, a 1K picture.
MEDIA = {"gemini-omni-1.2-flash": (1.50, 9, 12, 5792), "gemini-nano-banana-3": (1.50, 7.50, 30, 1120)}
HALF_UNTIL = dt.datetime(2027, 1, 1, tzinfo=dt.timezone.utc).timestamp()  # launch price of two models
CACHE_WRITES = dt.datetime(2027, 1, 12, tzinfo=dt.timezone.utc).timestamp()  # Gemini 4 input may then cost 1.25 times
FREE_SEARCHES, SEARCH = 5000, 0.014  # Google Search: free ones a month, then USD each

OUTPUT, WEB_OUTPUT = 16_384, 32_768  # the most a call may answer, thinking included; sent with the request
WEB_INPUT, WEB_SEARCHES = 300_000, 100  # set aside for pages the vendor reads by itself; both send no limit for these


class Capped(Exception):
    """The month's cap leaves no room for this call."""


class KeyCapped(Capped):
    """Only this key has no room left. Another key of the vendor may."""


def _name(model: str) -> str:
    name = re.sub(r"-\d{3}$", "", model.lower().rsplit("/", 1)[-1])
    if name.startswith("deepseek"):
        return "deepseek-flash" if "flash" in name else "deepseek-v4-pro" if "v4-pro" in name else name
    return name


def _in(currency: str, model: str, usd: float) -> float:
    return usd * CNY[_name(model)] if currency == "CNY" else usd


def rates(model: str, ts: float) -> tuple[tuple, str] | None:
    name = _name(model)
    if name.startswith("deepseek"):
        if name not in PEAK:
            return None
        at = dt.datetime.fromtimestamp(ts, dt.timezone.utc)
        # Chinese public holidays are off-peak as well. They are not known here, so those days read too high.
        if at.weekday() < 5 and (1 <= at.hour < 4 or 6 <= at.hour < 10):
            return PEAK[name], "giờ cao điểm"
        return tuple(rate / 2 for rate in PEAK[name]), "giờ thấp điểm"
    if name not in GEMINI:
        return None
    fresh, cached, out = GEMINI[name]
    if name in ("gemini-3.8-flash", "gemini-3.6-flash") and ts < HALF_UNTIL:
        return (fresh / 2, cached / 2, out / 2), "giá đến hết 2026"
    if ts >= CACHE_WRITES and not name.startswith("gemini-3"):
        return (fresh * 1.25, cached, out), "gồm phí ghi cache"
    return (fresh, cached, out), ""


def cost(model: str, ts: float, incoming: int, cached: int, out: int) -> float | None:
    found = rates(model, ts)
    if not found:
        return None
    fresh, hit, answer = found[0]
    return ((incoming - cached) * fresh + cached * hit + out * answer) / 1_000_000


def media_cost(model: str, incoming: int, text: int, media: int) -> float:
    fresh, words, frames, _ = MEDIA[model]
    return (incoming * fresh + text * words + media * frames) / 1_000_000


def month(now: float) -> float:
    return dt.datetime.fromtimestamp(now, VN).replace(day=1, hour=0, minute=0, second=0, microsecond=0).timestamp()


def _open() -> sqlite3.Connection:
    LEDGER.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(LEDGER, timeout=15, isolation_level=None)
    try:
        LEDGER.chmod(0o600)
        db.execute("CREATE TABLE IF NOT EXISTS limits (vendor TEXT PRIMARY KEY, amount REAL NOT NULL, currency TEXT NOT NULL)")
        db.execute("""CREATE TABLE IF NOT EXISTS calls (id TEXT PRIMARY KEY, vendor TEXT NOT NULL, at REAL NOT NULL,
            model TEXT NOT NULL, usd REAL NOT NULL, searches INTEGER NOT NULL DEFAULT 0, settled INTEGER NOT NULL DEFAULT 0)""")
        db.execute("""CREATE TABLE IF NOT EXISTS key_limits (vendor TEXT NOT NULL, account TEXT NOT NULL, amount REAL NOT NULL,
            currency TEXT NOT NULL, PRIMARY KEY (vendor, account))""")
        if "account" not in [row[1] for row in db.execute("PRAGMA table_info(calls)")]:
            try:
                db.execute("ALTER TABLE calls ADD COLUMN account TEXT NOT NULL DEFAULT 'main'")
            except sqlite3.OperationalError as error:  # another bot was faster
                if "duplicate column" not in str(error):
                    raise
    except BaseException:
        db.close()
        raise
    return db


def _cap(db, vendor: str) -> tuple[float, str]:
    return db.execute("SELECT amount, currency FROM limits WHERE vendor=?", (vendor,)).fetchone() or (DEFAULT, "USD")


def _own_cap(db, vendor: str, account: str) -> tuple[float, str] | None:
    return db.execute("SELECT amount, currency FROM key_limits WHERE vendor=? AND account=?", (vendor, account)).fetchone()


def _used(db, vendor: str, now: float, currency: str = "USD", account: str | None = None) -> tuple[float, int]:
    """Of all keys, or of one."""
    rows = db.execute("SELECT model, SUM(usd), SUM(searches) FROM calls WHERE vendor=? AND at>=? AND account=COALESCE(?,account) "
                      "GROUP BY model", (vendor, month(now), account)).fetchall()
    return sum(_in(currency, model, usd) for model, usd, _ in rows), sum(row[2] for row in rows)


def _searching(before: int, more: int) -> float:
    return SEARCH * (max(0, before + more - FREE_SEARCHES) - max(0, before - FREE_SEARCHES))


def set_cap(vendor: str, amount: float, currency: str = "USD", account: str | None = None) -> None:
    """Of the vendor as a whole, or of one key."""
    if currency not in CURRENCIES.get(vendor, ()) or not 0 <= amount <= HIGHEST[currency]:
        raise ValueError("cap out of range")
    with closing(_open()) as db:
        if account is None:
            db.execute("INSERT OR REPLACE INTO limits VALUES (?,?,?)", (vendor, amount, currency))
        else:
            db.execute("INSERT OR REPLACE INTO key_limits VALUES (?,?,?,?)", (vendor, account, amount, currency))


def changes(vendor: str, amount: float, currency: str) -> bool:
    """Whether this would change a common cap that was set before."""
    with closing(_open()) as db:
        row = db.execute("SELECT amount, currency FROM limits WHERE vendor=?", (vendor,)).fetchone()
        return row is not None and row != (amount, currency)


def drop_cap(vendor: str, account: str) -> None:
    """The key was removed. What it has spent still counts for the vendor."""
    with closing(_open()) as db:
        db.execute("DELETE FROM key_limits WHERE vendor=? AND account=?", (vendor, account))


def state(vendor: str, account: str | None = None) -> dict:
    """What this month has used so far, calls still running at their highest cost, and the cap (None: a key without its own)."""
    with closing(_open()) as db:
        cap, currency = _cap(db, vendor)
        if account is not None:
            cap, currency = _own_cap(db, vendor, account) or (None, currency)
        return dict(used=round(_used(db, vendor, time.time(), currency, account)[0], 6), cap=cap, currency=currency)


def reserve(vendor: str, model: str, size: int, web: bool, account: str = "main") -> str:
    """Sets the highest cost of one call aside. `size` is the request in bytes, and a token is at least one byte."""
    now = time.time()
    # A long call may end in dearer hours than it began in.
    most = [cost(model, now + later, size + (WEB_INPUT if web else 0), 0, WEB_OUTPUT if web else OUTPUT) for later in (0, 900)]
    if None in most:
        raise Capped("no price for this model")
    return _hold(vendor, account, model, max(most), WEB_SEARCHES if web and vendor == "gemini" else 0)


def reserve_media(model: str, size: int, units: int, account: str = "main") -> str:
    """The same for one video or picture, under the caps of the Gemini key it is made with."""
    if model not in MEDIA:
        raise Capped("no price for this model")
    return _hold("gemini", account, model, media_cost(model, size, OUTPUT, (units + 1) * MEDIA[model][3]), 0)


def _hold(vendor: str, account: str, model: str, most: float, more_searches: int) -> str:
    now = time.time()
    with closing(_open()) as db:
        db.execute("BEGIN IMMEDIATE")  # two bots cannot both take the last of it
        cap, currency = _cap(db, vendor)
        used, searches = _used(db, vendor, now, currency)
        usd = most + _searching(searches, more_searches)
        if used + _in(currency, model, usd) > cap:
            db.execute("ROLLBACK")
            raise Capped("monthly cap")
        if own := _own_cap(db, vendor, account):
            if _used(db, vendor, now, own[1], account)[0] + _in(own[1], model, usd) > own[0]:
                db.execute("ROLLBACK")
                raise KeyCapped("monthly cap of this key")
        call = uuid.uuid4().hex
        db.execute("INSERT INTO calls(id,vendor,at,model,usd,account) VALUES (?,?,?,?,?,?)", (call, vendor, now, model, usd, account))
        db.execute("COMMIT")
    return call


def settle_media(call: str, usd: float) -> None:
    """Puts the real cost of a video or picture in place. 0: the vendor refused it."""
    with closing(_open()) as db:
        db.execute("UPDATE calls SET usd=?, settled=1 WHERE id=?", (usd, call))


def settle(call: str, usage: dict | None, searches: int = 0) -> None:
    """Puts the real cost in place. `usage` None: the vendor refused the call, so it cost nothing."""
    with closing(_open()) as db:
        db.execute("BEGIN IMMEDIATE")
        vendor, at, model = db.execute("SELECT vendor,at,model FROM calls WHERE id=?", (call,)).fetchone()
        usd = 0.0
        if usage is not None:
            cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
            counts = usage["prompt_tokens"], cached, usage["completion_tokens"]
            usd = max(cost(model, ts, *counts) for ts in (at, time.time()))
            if vendor == "gemini" and searches:
                usd += _searching(_used(db, vendor, at)[1], searches)
        db.execute("UPDATE calls SET usd=?, searches=?, settled=1 WHERE id=?", (usd, searches, call))
        db.execute("COMMIT")
