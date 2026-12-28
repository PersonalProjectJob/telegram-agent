"""Source Mirror concurrency guard so Community bots yield when NailHub mirror runs."""

from __future__ import annotations

import subprocess
import time
from pathlib import Path

MAX_SECONDS = 8 * 60
HEADROOM_SECONDS = 30
DAEMONS = {
    "nailhub-source-mirror.service",
    "nailhub-source-mirror-agy.service",
    "nailhub-source-mirror-official-agy.service",
    "nailhub-source-mirror-official-cover.service",
    "nailhub-source-mirror-scratch-cover.service",
}
WATCH_PROCESSES = ("nailhub-source-mirror.service", "nailhub-source-mirror-agy.service")


def systemctl(*args: str) -> str:
    return subprocess.check_output(["systemctl", *args], text=True, timeout=4)


def groups(text: str):
    for block in text.strip().split("\n\n"):
        yield dict(line.split("=", 1) for line in block.splitlines() if "=" in line)


def busy_reason(now: float) -> str | None:
    units = systemctl(
        "list-units",
        "nailhub-source-mirror*.service",
        "--all",
        "--no-legend",
        "--no-pager",
        "--plain",
        "--full",
    )
    for line in units.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[0].endswith(".service") and fields[0] not in DAEMONS:
            if fields[2] in {"active", "activating", "reloading", "deactivating"}:
                return f"Source Mirror job busy: {fields[0]}"
    process_ids: set[str] = set()
    for row in groups(systemctl("show", *WATCH_PROCESSES, "-p", "ActiveState,ControlGroup")):
        group = row.get("ControlGroup")
        if row.get("ActiveState") == "active" and group:
            path = Path("/sys/fs/cgroup") / group.lstrip("/") / "cgroup.procs"
            pids = set(path.read_text(encoding="utf-8").split())
            if len(pids) > 1:
                return "Source Mirror worker or AGY broker has active child processes"
            process_ids.update(pids)
    for line in Path("/proc/locks").read_text(encoding="utf-8").splitlines():
        fields = line.split()
        if len(fields) > 4 and fields[1] == "FLOCK" and fields[4] in process_ids:
            return "Source Mirror process holds a file lock"
    timers = systemctl(
        "--timestamp=unix",
        "show",
        "nailhub-source-mirror-autostage.timer",
        "nailhub-source-mirror-official.timer",
        "-p",
        "Id,ActiveState,NextElapseUSecRealtime",
    )
    for row in groups(timers):
        if row.get("ActiveState") != "active":
            continue
        next_run = row.get("NextElapseUSecRealtime", "")
        if not next_run.startswith("@"):
            return f"Could not read next Source Mirror timer: {row.get('Id')}"
        if float(next_run[1:]) - now < MAX_SECONDS + HEADROOM_SECONDS:
            return f"Insufficient gap before {row.get('Id')}"
    return None


def main() -> int:
    try:
        reason = busy_reason(time.time())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        reason = f"Source Mirror check unavailable: {type(error).__name__}"
    if reason:
        print(f"Nexora draft skipped: {reason}", flush=True)
        return 1
    print("Nexora draft admitted: Source Mirror idle and time gap available", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
