"""Which model does which Community task: a primary and at most one fallback, written by Bot Hub."""

from __future__ import annotations

import json
import re
from pathlib import Path

from . import paths

TASKS = ("draft", "review", "similarity", "plan", "trends", "reel", "video")
VENDORS = ("codex", "claude", "agy", "deepseek", "gemini")
MODEL_RE = re.compile(r"[A-Za-z0-9._:/-]{1,80}")
EFFORT_RE = re.compile(r"[a-z]{0,10}")


def choice(raw: object) -> dict | None:
    if (
        isinstance(raw, dict)
        and raw.get("vendor") in VENDORS
        and isinstance(raw.get("model"), str) and MODEL_RE.fullmatch(raw["model"])
        and isinstance(raw.get("effort", ""), str) and EFFORT_RE.fullmatch(raw.get("effort", ""))
    ):
        return {"vendor": raw["vendor"], "model": raw["model"], "effort": raw.get("effort", "")}
    return None


def load(path: Path | None = None) -> dict[str, list[dict]]:
    """Only tasks with a usable choice. The caller keeps agy_model for the others."""
    try:
        raw = json.loads((path or paths.prod_dir() / "models.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    found = {}
    for task in TASKS if isinstance(raw, dict) else ():
        rows = raw.get(task)
        chosen = [item for item in map(choice, rows[:2]) if item] if isinstance(rows, list) else []
        if chosen:
            found[task] = chosen
    return found
