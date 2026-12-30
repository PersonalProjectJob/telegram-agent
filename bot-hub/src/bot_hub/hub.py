"""Joins config, activity files and systemd into the payloads the page shows."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, timezone

from . import activity, status
from .config import BotEntry, Config
from .local_costs import folders
from .systemd import Systemd
from .timeutil import VN, iso, local_text

HISTORY_DAYS = 14
STATUS_LABELS = {
    "error": "Lỗi",
    "action": "Cần xử lý",
    "stale": "Quá hạn",
    "stopped": "Đã dừng",
    "warning": "Cảnh báo",
    "ok": "Ổn",
    "unknown": "Chưa rõ",
}
URGENT = ("error", "stale", "stopped")


def _day_status(data: activity.DayData | None) -> str:
    if data is None:
        return "none"
    if data.bad:
        return "unreadable"
    found = {run["status"] for run in data.runs}
    return next((s for s in ("failed", "warning", "running", "ok") if s in found), "none")


def _run_out(run: dict) -> dict:
    return dict(run, started_at=iso(run["started_at"]), finished_at=iso(run["finished_at"]))


class Hub:
    def __init__(self, config: Config, systemd: Systemd | None = None, now=None) -> None:
        self.config = config
        self.systemd = systemd or Systemd()
        self._now = now or (lambda: datetime.now(timezone.utc))
        self._days: dict[tuple[str, str], tuple[tuple[int, int], activity.DayData | None]] = {}

    def today(self) -> date:
        return self._now().astimezone(VN).date()

    def _read_day(self, folder: str, bot_id: str, text: str) -> activity.DayData | None:
        """Parse a day file once per version; history needs fourteen of them per bot."""
        try:
            info = os.stat(os.path.join(folder, f"{text}.json"))
        except OSError:
            return activity.read_day(folder, bot_id, text)
        version, key = (info.st_mtime_ns, info.st_size), (folder, text)
        hit = self._days.get(key)
        if hit and hit[0] == version:
            return hit[1]
        data = activity.read_day(folder, bot_id, text)
        if len(self._days) > 3000:
            self._days.clear()
        self._days[key] = (version, data)
        return data

    def _sources(self) -> tuple[list[tuple[str, str | None, BotEntry | None]], bool]:
        folders, readable = activity.bot_folders(self.config.activity_dir)
        entries = {entry.id: entry for entry in self.config.bots}
        ids = list(entries) + [i for i in folders if i not in entries]
        return [(i, folders.get(i), entries.get(i)) for i in ids[: activity.MAX_BOTS]], readable

    def _capabilities(self, bot_id: str, controllable: bool, unit_name: str) -> list[str]:
        caps: list[str] = []
        if controllable:
            caps.append("controls")
        if unit_name:
            caps.append("logs")
        if controllable and unit_name.endswith(".timer"):
            caps.append("schedule")
        mgmt = self.config.management
        if mgmt.enabled:
            if mgmt.deals and mgmt.deals.data_dir and bot_id == mgmt.deals.bot_id:
                caps.extend(["deals_batches", "deals_config"])
            if mgmt.community and mgmt.community.roster_path and bot_id == mgmt.community.bot_id:
                caps.extend(["community_roster", "community_runtime"])
        return caps

    def manageable_timers(self) -> list[dict]:
        """Allowlisted user-scoped timers editable via the Schedule Editor."""
        timers: list[dict] = []
        seen: set[str] = set()
        for entry in self.config.bots:
            if (
                entry.controllable
                and entry.unit_scope == "user"
                and entry.unit
                and entry.unit.endswith(".timer")
                and entry.unit not in seen
            ):
                seen.add(entry.unit)
                timers.append({
                    "unit": entry.unit,
                    "label": entry.name or entry.id,
                    "bot_id": entry.id,
                    "description": entry.description,
                })
        mgmt = self.config.management
        if mgmt.enabled and mgmt.community and mgmt.community.draft_timer:
            draft_unit = mgmt.community.draft_timer
            if draft_unit not in seen:
                seen.add(draft_unit)
                timers.append({
                    "unit": draft_unit,
                    "label": "Nexora Community (Draft AGY)",
                    "bot_id": mgmt.community.bot_id,
                    "description": "Lịch chạy batch soạn nháp AGY tự động.",
                })
        return timers

    def bot_target(self, bot_id: str) -> tuple[BotEntry, str, str] | None:
        """Return (config_entry, unit_name, unit_scope) for a known bot id."""
        sources, _ = self._sources()
        source = next((s for s in sources if s[0] == bot_id), None)
        if source is None:
            return None
        _, folder, entry = source
        entry = entry or BotEntry(bot_id)
        meta = activity.read_meta(folder, bot_id) if folder else activity.Meta()
        unit_name = entry.unit or meta.unit
        scope = entry.unit_scope if entry.unit else meta.unit_scope
        return entry, unit_name, scope

    def _bot(self, bot_id: str, folder: str | None, entry: BotEntry | None, day: date) -> dict:
        """One bot as of `day`. Today is live; a past day is judged from its file only."""
        now = self._now()
        live = day == self.today()
        entry = entry or BotEntry(bot_id)
        meta = activity.read_meta(folder, bot_id) if folder else activity.Meta()
        days, list_failed = activity.day_list(folder) if folder else ([], False)
        cache: dict[str, activity.DayData | None] = {}

        def load(text: str) -> activity.DayData | None:
            if text not in cache:
                cache[text] = self._read_day(folder, bot_id, text) if folder else None
            return cache[text]

        selected = load(day.isoformat())
        earlier = [d for d in days if d <= day.isoformat()]
        latest = load(earlier[-1]) if live and earlier else selected
        unreadable = meta.bad or list_failed or any(d is not None and d.bad for d in (selected, latest))

        # A run can cross midnight or today's file may not exist yet: look at both.
        runs = latest.runs if latest else []
        if live and not runs:
            for text in reversed(earlier[-HISTORY_DAYS:]):
                data = load(text)
                if data and data.runs:
                    runs = data.runs
                    break
        last_run = runs[-1] if runs else None

        unit_name = entry.unit or meta.unit
        scope = entry.unit_scope if entry.unit else meta.unit_scope
        unit = self.systemd.state(unit_name, scope) if unit_name and live else None
        hours = entry.stale_after_hours or meta.stale_after_hours

        moments = []
        if latest:
            moments.append(latest.updated_at)
        if last_run:
            moments += [last_run["started_at"], last_run["finished_at"]]
        if unit and not latest:  # a bot that writes files is judged by what it wrote
            # A service that stays up is active now, however long ago it started.
            moments.append(now if unit.active and unit_name.endswith(".service") else unit.last_run)
        last_activity = max((m for m in moments if m and m <= now + timedelta(minutes=5)), default=None)

        attention = latest.attention if latest else []
        actions = [a for a in attention if a["level"] == "action"]
        warnings = [a for a in attention if a["level"] == "warning"]
        reference = now if live else datetime.combine(day, time(23, 59, 59), VN).astimezone(timezone.utc)
        state, reason = status.evaluate(
            status.Facts(
                now=reference,
                unreadable=unreadable,
                unit=unit,
                last_run_status=last_run["status"] if last_run else None,
                last_run_summary=last_run["summary"] if last_run else "",
                last_run_started=last_run["started_at"] if last_run else None,
                live=live,
                last_activity=last_activity,
                stale_after_hours=hours if live else None,
                action_text=actions[0]["text"] if actions else "",
                warning_text=warnings[0]["text"] if warnings else "",
            )
        )
        if not live and selected is None and not unreadable:
            state, reason = "unknown", "Không có dữ liệu cho ngày này."

        history = []
        for offset in range(HISTORY_DAYS - 1, -1, -1):
            text = (day - timedelta(days=offset)).isoformat()
            history.append({"day": text, "status": _day_status(load(text) if text in days else None)})

        shown_run = dict(_run_out(last_run)) if last_run else None
        if shown_run is None and unit and unit.last_run:
            shown_run = {"id": "", "started_at": iso(unit.last_run), "finished_at": None,
                         "status": "failed" if unit.failed else "", "summary": "", "agent": None}
        controllable = bool(
            self.config.management.enabled
            and entry.controllable
            and scope == "user"
            and unit_name
            and unit_name != "bot-hub.service"
        )
        return {
            "id": bot_id,
            "name": meta.name or entry.name or bot_id,
            "description": meta.description or entry.description,
            "schedule": meta.schedule or entry.schedule,
            "link": entry.link,
            "status": state,
            "status_label": STATUS_LABELS[state],
            "reason": reason,
            "next_step": status.next_step(state, unit, scope, unreadable, actions[0]["hint"] if actions else ""),
            "unreadable": unreadable,
            "unit": unit_name,
            "unit_scope": scope,
            "unit_enabled": unit.enabled if unit and unit.known else None,
            "unit_running": bool(unit and unit.running),
            "controllable": controllable,
            "can_logs": bool(unit_name),
            "capabilities": self._capabilities(bot_id, controllable, unit_name),
            "last_run": shown_run,
            "next_run": iso(unit.next_run) if unit else None,
            "metrics": selected.metrics if selected else [],
            "attention": attention,
            "attention_day": latest.day if latest and attention else None,
            "history": history,
            "_selected": selected,
        }

    def _prefetch(self, sources, day: date) -> list[dict]:
        if not sources:
            return []
        with ThreadPoolExecutor(max_workers=8) as pool:
            return list(pool.map(lambda s: self._bot(*s, day), sources))

    def overview(self, day: date) -> dict:
        sources, readable = self._sources()
        bots = self._prefetch(sources, day)
        for bot in bots:
            del bot["_selected"]
        return self.summarize(day, bots, readable)

    def summarize(self, day: date, bots: list[dict], readable: bool) -> dict:
        bots.sort(key=lambda b: (status.ORDER.index(b["status"]), b["name"].casefold()))
        todo = []
        for bot in bots:
            base = {"bot": bot["id"], "name": bot["name"]}
            if bot["status"] in URGENT or (bot.get("dna") and bot["status"] == "action"):
                todo.append(dict(base, kind=bot["status"], label=bot["status_label"],
                                 text=bot["reason"], step=bot["next_step"]))
            for item in bot["attention"]:
                if item["level"] == "action":
                    todo.append(dict(base, kind="action", label=STATUS_LABELS["action"], text=item["text"],
                                     step=item["hint"] or "Mở chi tiết bot để xử lý."))
        todo.sort(key=lambda t: status.ORDER.index(t["kind"]))
        mgmt = self.config.management
        result = {
            "day": day.isoformat(),
            "today": self.today().isoformat(),
            "generated_at": iso(self._now()),
            "activity_readable": readable,
            "management": {
                "enabled": mgmt.enabled,
                "deals_bot": mgmt.deals.bot_id if mgmt.enabled and mgmt.deals and mgmt.deals.data_dir else None,
                "community_bot": (
                    mgmt.community.bot_id if mgmt.enabled and mgmt.community and mgmt.community.roster_path else None
                ),
            },
            "todo": todo,
            "bots": bots,
        }
        result["ai_enabled"] = bool(self.config.demo or self.config.ai)
        result["ai_costs"] = result["ai_enabled"] or bool(folders(self.config))
        result["report"] = report(result)
        if self.config.demo:
            result["demo"] = True
            result["report"] = "DỮ LIỆU MINH HỌA\n" + result["report"]
        return result

    def detail(self, bot_id: str, day: date) -> dict | None:
        sources, _ = self._sources()
        source = next((s for s in sources if s[0] == bot_id), None)
        if source is None:
            return None
        bot = self._bot(*source, day)
        selected = bot.pop("_selected")
        bot["day"] = day.isoformat()
        bot["runs"] = [_run_out(r) for r in reversed(selected.runs)] if selected else []
        bot["sections"] = selected.sections if selected else []
        return bot


def _metric_text(metric: dict) -> str:
    gap = " " if metric["unit"] not in ("", "%") else ""
    return f"{metric['label']}: {metric['value']}{gap}{metric['unit']}"


def report(overview: dict) -> str:
    """Plain text summary of one day, built from the overview payload only."""
    day = date.fromisoformat(overview["day"])
    live = overview["day"] == overview["today"]
    generated = datetime.fromisoformat(overview["generated_at"].replace("Z", "+00:00"))
    lines = [f"BÁO CÁO BOT ngày {day:%d/%m/%Y}", f"Lập lúc {local_text(generated)} (giờ Việt Nam)", ""]
    bots = overview["bots"]
    counts = [f"{STATUS_LABELS[s]} {n}" for s in status.ORDER if (n := sum(b["status"] == s for b in bots))]
    lines.append(f"Tổng {len(bots)} bot: {', '.join(counts) or 'chưa có bot'}")
    lines.append("")
    lines.append("CẦN XỬ LÝ")
    if overview["todo"]:
        lines += [f"- {t['name']} [{t['label']}]: {t['text']} -> {t['step']}" for t in overview["todo"]]
    else:
        lines.append("- Không có việc cần xử lý.")
    for bot in bots:
        lines += ["", f"{bot['name']} [{bot['status_label']}]", f"  {bot['reason']}"]
        run = bot["last_run"]
        if run and run["summary"]:
            when = datetime.fromisoformat(run["started_at"].replace("Z", "+00:00"))
            prefix = "Lần chạy gần nhất" if live else "Lần chạy cuối trong ngày"
            lines.append(f"  {prefix} {local_text(when)}: {run['summary']}")
        if bot["metrics"]:
            lines.append("  " + "; ".join(map(_metric_text, bot["metrics"])))
        lines += [f"  Cảnh báo: {a['text']}" for a in bot["attention"] if a["level"] == "warning"]
    return "\n".join(lines) + "\n"
