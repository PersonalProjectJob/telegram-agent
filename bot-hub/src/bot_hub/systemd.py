"""Read-only view of systemd units. Only `systemctl show` is ever executed."""

from __future__ import annotations

import os
import subprocess
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone

from .activity import valid_unit

PROPERTIES = (
    "ActiveState,SubState,Result,ActiveEnterTimestamp,InactiveEnterTimestamp,ExecMainStartTimestamp,"
    "LastTriggerUSec,NextElapseUSecRealtime,Unit,LoadState,Type,NRestarts"
)
TIMEOUT = 5
CACHE_SECONDS = 15


@dataclass(frozen=True)
class UnitState:
    name: str
    known: bool = False
    failed: bool = False
    active: bool = False
    running: bool = False
    stopped: bool = False  # something that should stay up is not
    succeeded: bool = False  # a oneshot job ran and ended well
    last_run: datetime | None = None
    next_run: datetime | None = None
    stopped_at: datetime | None = None
    restarts: int = 0


def run_systemctl(argv: list[str]) -> str | None:
    env = dict(os.environ, TZ="UTC", LC_ALL="C")  # makes timestamps parseable
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, errors="replace", timeout=TIMEOUT, env=env, check=False
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def parse_show(output: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in output.splitlines() if "=" in line)


def parse_stamp(value: str) -> datetime | None:
    """'Tue 2026-12-22 23:00:03 UTC' -> aware datetime; empty or 'n/a' -> None."""
    parts = value.split()
    if len(parts) < 4 or parts[-1] != "UTC":
        return None
    try:
        moment = datetime.strptime(f"{parts[1]} {parts[2].split('.')[0]}", "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return None
    return moment.replace(tzinfo=timezone.utc)


def _failed(props: dict[str, str]) -> bool:
    return props.get("ActiveState") == "failed" or props.get("Result", "") not in ("", "success")


class Systemd:
    def __init__(self, runner=run_systemctl, clock=time.monotonic) -> None:
        self._runner = runner
        self._clock = clock
        self._cache: dict[tuple[str, str], tuple[float, dict[str, str] | None]] = {}
        self._lock = threading.Lock()

    def _show(self, unit: str, scope: str) -> dict[str, str] | None:
        key = (scope, unit)
        with self._lock:
            hit = self._cache.get(key)
        if hit and self._clock() - hit[0] < CACHE_SECONDS:
            return hit[1]
        argv = ["systemctl"] + (["--user"] if scope == "user" else []) + ["show", unit, "-p", PROPERTIES]
        output = self._runner(argv)
        props = None if output is None else parse_show(output)
        with self._lock:
            self._cache[key] = (self._clock(), props)
        return props

    def state(self, unit: str, scope: str) -> UnitState:
        if not valid_unit(unit):
            return UnitState(unit)
        props = self._show(unit, scope)
        if not props or props.get("LoadState") != "loaded" or not props.get("ActiveState"):
            return UnitState(unit)
        active_state = props["ActiveState"]
        up = active_state in ("active", "activating", "reloading")
        if unit.endswith(".timer"):
            return self._timer(unit, scope, props, up)
        oneshot = props.get("Type") == "oneshot"
        started = parse_stamp(props.get("ExecMainStartTimestamp", ""))
        failed = _failed(props)
        return UnitState(
            unit,
            known=True,
            failed=failed,
            active=active_state == "active",
            running=up and (oneshot and active_state == "activating"),
            stopped=not oneshot and not up,
            succeeded=oneshot and not failed and started is not None,
            last_run=started or parse_stamp(props.get("ActiveEnterTimestamp", "")),
            restarts=int(count) if (count := props.get("NRestarts", "")).isdecimal() else 0,
            stopped_at=parse_stamp(props.get("InactiveEnterTimestamp", "")),
        )

    def _timer(self, unit: str, scope: str, props: dict[str, str], up: bool) -> UnitState:
        triggered = props.get("Unit", "")
        service = self._show(triggered, scope) if valid_unit(triggered) and triggered.endswith(".service") else None
        service = service or {}
        failed = _failed(props) or _failed(service)
        last = parse_stamp(props.get("LastTriggerUSec", "")) or parse_stamp(service.get("ExecMainStartTimestamp", ""))
        return UnitState(
            unit,
            known=True,
            failed=failed,
            active=up,
            running=service.get("ActiveState") in ("activating", "active") and service.get("SubState") in ("start", "running"),
            stopped=not up or props.get("SubState") == "elapsed",  # elapsed: it will never fire again
            succeeded=not failed and last is not None,
            last_run=last,
            next_run=parse_stamp(props.get("NextElapseUSecRealtime", "")),
            stopped_at=parse_stamp(props.get("InactiveEnterTimestamp", "")),
        )
