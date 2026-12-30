"""Cost of the AI calls the bots recorded themselves (agentfleet_common.usage), for a Hub without a Listener.

DeepSeek and the Gemini API are paid per token, so their figure is money spent by the price list. agy, Codex and Claude run on
subscriptions: theirs is what the same tokens would have cost through the API, never a bill.
"""
import datetime as dt
import json
import re
import sqlite3
import threading
import time
from pathlib import Path

from agentfleet_common import spend

from .ai_authority import TASKS, VN, dna_id, identifier, interval, report

# The models of subscriptions, USD per million tokens: input, cached input, output. Read on 2026-12-30 from
# developers.openai.com. The paid keys and all Gemini models are priced in agentfleet_common.spend.
OPENAI = {
    # Requests above 272,000 input tokens cost more. The totals of a call do not tell, so this is the least.
    "gpt-6.3-astra": (8, 0.40, 40), "gpt-6.2-astra": (8, 0.40, 40), "gpt-6-astra": (10, 1, 50),
    "gpt-6.2-sol": (2, 0.10, 10), "gpt-6.1-sol": (2, 0.10, 10), "gpt-6-sol": (2, 0.20, 10),
    "gpt-6.1-terra": (1, 0.05, 5), "gpt-6-luna": (0.10, 0.01, 0.50), "gpt-5.3-codex": (1.75, 0.175, 14),
}
SCOPE = "0" * 64  # one admin sees everything; the page only needs it to stay the same
COUNTS = ("input", "output", "cache", "reasoning")


def rates(model: str, ts: float) -> tuple[tuple, str] | None:
    name = re.sub(r"-(?:low|medium|high|xhigh|max)$", "", model.lower().rsplit("/", 1)[-1])
    return (OPENAI[name], "") if name in OPENAI else spend.rates(name, ts)


def price(row: dict) -> dict:
    mode = "api" if row["provider"] in spend.VENDORS else "oauth_equivalent"
    if row.get("cost") is not None:
        return dict(cost_usd=row["cost"], price_version="Claude CLI" if row["provider"] == "claude" else spend.VERSION, billing_mode=mode)
    found = rates(row["model"], row["ts"])
    if not found or None in (row["input"], row["output"]):
        return dict(cost_usd=None, price_version=None, billing_mode=mode)
    (fresh, cached, out), note = found
    hit = row["cache"] or 0
    cost = ((row["input"] - hit) * fresh + hit * cached + row["output"] * out) / 1_000_000
    return dict(cost_usd=round(cost, 8), price_version=spend.VERSION + (" · " + note if note else ""), billing_mode=mode)


def read(line: str, service: str) -> dict | None:
    """One recorded call, or None for a line that is cut off or not of this kind."""
    try:
        raw = json.loads(line)
        row = {key: raw[key] for key in ("id", "run_id", "service", "task", "dna", "ts", "ms", "result", "revision",
                                         "provider", "account", "requested", "model", *COUNTS)}
        row["model"] = row["model"] or row["requested"]  # agy does not say which model answered
        for key in ("id", "run_id", "provider", "account", "requested", "model"):
            identifier(row[key])
        if row["dna"] is not None:
            dna_id(row["dna"])
        cost = raw.get("cost")
        if (row["service"] != service or row["task"] not in (*TASKS[service], "plan", "trends", "reel", "video", "image") or row["result"] not in ("ok", "error", "timeout")
                or type(row["ts"]) not in (int, float) or type(row["ms"]) is not int
                or any(row[key] is not None and (type(row[key]) is not int or row[key] < 0) for key in COUNTS)
                or cost is not None and (type(cost) not in (int, float) or cost < 0)
                or (row["cache"] or 0) > (row["input"] or 0)):
            return None
        row.update(price(dict(row, cost=cost)), source="bot-" + service,
                   scope="dna" if row["dna"] else "shared" if service == "community" else "service",
                   day=dt.datetime.fromtimestamp(row["ts"], VN).date().isoformat())
        return row
    except Exception:  # noqa: BLE001 - one bad line must not hide the others
        return None


def folders(config) -> dict[str, Path]:
    """Where the bots of this Hub record, next to the files that hold their model choice."""
    mgmt, found = config.management, {}
    if mgmt.deals and mgmt.deals.data_dir:
        found["deals"] = mgmt.deals.data_dir / "ai-usage"
    if mgmt.community and mgmt.community.runtime_config_path:
        found["community"] = mgmt.community.runtime_config_path.with_name("ai-usage")
    return found


class LocalCosts:
    def __init__(self, places: dict[str, Path], balance=None, clock=time.time) -> None:
        self.places, self.ask, self.clock = places, balance, clock
        self.lock, self.balance = threading.Lock(), (float("-inf"), None)

    def rows(self, start: float, end: float) -> list[dict]:
        first, found = time.strftime("%Y-%m", time.gmtime(start)), []
        for service, folder in self.places.items():
            for path in folder.glob("????-??.jsonl"):
                if path.stem < first:
                    continue
                with path.open(encoding="ascii", errors="replace") as lines:
                    found += [row for row in (read(line, service) for line in lines) if row and start <= row["ts"] < end]
        return sorted(found, key=lambda row: -row["ts"])

    def since(self) -> float | None:
        """The first call on record: there is no cost before it, which is not the same as no calls."""
        times = []
        for service, folder in self.places.items():
            for path in sorted(folder.glob("????-??.jsonl"))[:1]:
                with path.open(encoding="ascii", errors="replace") as lines:
                    times += [row["ts"] for row in (read(line, service) for line in lines) if row][:1]
        return min(times, default=None)

    def left(self) -> str | None:
        """The DeepSeek balance, asked for at most every five minutes."""
        if not self.ask:
            return None
        with self.lock:
            if time.monotonic() - self.balance[0] > 300:
                state = self.ask()
                text = state["method"].partition("Số dư ")[2] if state["state"] == "on" else ""
                self.balance = time.monotonic(), text or None
            return self.balance[1]

    @staticmethod
    def month(vendor: str) -> dict | None:
        try:
            return spend.state(vendor)
        except (OSError, sqlite3.Error):
            return None

    def costs(self, query: dict) -> dict:
        now = self.clock()
        start, end = interval(query, now)
        result = report(self.rows(start, end), query, start, end, now)
        spent = lambda rows, wanted: round(sum(row["cost_usd"] or 0 for row in rows if wanted(row["provider"])), 8)
        return dict(result, local=True, paid_usd=spent(result["rows"], spend.VENDORS.__contains__),
                    plan_usd=spent(result["rows"], lambda name: name not in spend.VENDORS),
                    paid={name: spent(result["rows"], name.__eq__) for name in spend.VENDORS},
                    month={name: self.month(name) for name in spend.VENDORS},
                    since=self.since(), balance=self.left(), demo=False, stale=False, scope_id=SCOPE)
