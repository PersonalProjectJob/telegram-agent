"""General Bot Hub administration: audit log, host health, and emergency pause."""

from __future__ import annotations

import json
import os
import platform
import shutil
import socket
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from .systemd import run_command
from .timeutil import iso

MAX_AUDIT_BYTES = 2 * 1024 * 1024
KEEP_AUDIT_LINES = 2000

SOURCE_MIRROR_DAEMONS = frozenset({
    "nailhub-source-mirror.service",
    "nailhub-source-mirror-agy.service",
    "nailhub-source-mirror-official-agy.service",
    "nailhub-source-mirror-official-cover.service",
    "nailhub-source-mirror-scratch-cover.service",
})
SOURCE_MIRROR_WATCH = ("nailhub-source-mirror.service", "nailhub-source-mirror-agy.service")


def _clean(value: object, limit: int) -> str:
    text = str(value or "")
    text = "".join(ch if ch.isprintable() else " " for ch in text).strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


class AuditLog:
    """Thread-safe append-only JSONL audit log for operator mutations."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()

    def record(self, client: str, action: str, target: str, ok: bool, summary: str) -> None:
        entry = {
            "time": iso(datetime.now(timezone.utc)),
            "client": _clean(client, 64),
            "action": _clean(action, 64),
            "target": _clean(target, 120),
            "ok": bool(ok),
            "summary": _clean(summary, 300),
        }
        line = json.dumps(entry, ensure_ascii=False) + "\n"
        with self._lock:
            try:
                self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND
                fd = os.open(self.path, flags, 0o600)
                try:
                    os.write(fd, line.encode("utf-8"))
                finally:
                    os.close(fd)
                self._trim_if_needed()
            except OSError:
                pass

    def _trim_if_needed(self) -> None:
        try:
            if self.path.stat().st_size <= MAX_AUDIT_BYTES:
                return
            lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
            kept = "\n".join(lines[-KEEP_AUDIT_LINES:]) + "\n"
            fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".audit-")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(kept)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except OSError:
            pass

    def recent(self, limit: int = 100) -> list[dict]:
        cap = max(1, min(500, int(limit)))
        with self._lock:
            if not self.path.is_file():
                return []
            try:
                lines = self.path.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                return []
        entries: list[dict] = []
        for raw in reversed(lines):
            if len(entries) >= cap:
                break
            try:
                obj = json.loads(raw)
            except ValueError:
                continue
            if isinstance(obj, dict):
                entries.append(obj)
        return entries


def _meminfo() -> dict:
    total_kib = avail_kib = 0
    mem_path = Path("/proc/meminfo")
    if mem_path.is_file():
        try:
            for line in mem_path.read_text(encoding="utf-8").splitlines():
                if line.startswith("MemTotal:"):
                    total_kib = int(line.split()[1])
                elif line.startswith("MemAvailable:"):
                    avail_kib = int(line.split()[1])
        except (OSError, ValueError, IndexError):
            total_kib = avail_kib = 0
    total_mb = round(total_kib / 1024)
    avail_mb = round(avail_kib / 1024)
    used_mb = max(0, total_mb - avail_mb)
    pct = round((used_mb / total_mb) * 100, 1) if total_mb > 0 else 0.0
    return {"total_mb": total_mb, "available_mb": avail_mb, "used_mb": used_mb, "used_percent": pct}


def _uptime_seconds() -> int | None:
    up_path = Path("/proc/uptime")
    if not up_path.is_file():
        return None
    try:
        return int(float(up_path.read_text(encoding="utf-8").split()[0]))
    except (OSError, ValueError, IndexError):
        return None


def _loadavg() -> tuple[float, float, float]:
    try:
        l1, l5, l15 = os.getloadavg()
        return round(l1, 2), round(l5, 2), round(l15, 2)
    except (OSError, AttributeError):
        return 0.0, 0.0, 0.0


def _existing_anchor(path: Path) -> Path:
    cur = Path(path)
    while not cur.exists() and cur.parent != cur:
        cur = cur.parent
    return cur


def _mount_label(path: Path) -> str:
    cur = path.resolve()
    while not cur.is_mount() and cur.parent != cur:
        cur = cur.parent
    return str(cur)


def _disk_usage(disk_path: Path) -> dict:
    anchor = _existing_anchor(disk_path)
    label = _mount_label(anchor)
    try:
        usage = shutil.disk_usage(anchor)
    except OSError:
        return {"path": label, "total_gb": 0.0, "free_gb": 0.0, "used_percent": 0.0}
    total_gb = round(usage.total / (1024**3), 1)
    free_gb = round(usage.free / (1024**3), 1)
    used_pct = round(((usage.total - usage.free) / usage.total) * 100, 1) if usage.total > 0 else 0.0
    return {"path": label, "total_gb": total_gb, "free_gb": free_gb, "used_percent": used_pct}


def source_mirror_status(cmd_runner=run_command) -> dict:
    if os.name != "posix":
        return {"state": "unknown", "reason": "Không kiểm tra được trên hệ điều hành này."}
    code, stdout, _ = cmd_runner([
        "systemctl", "list-units", "nailhub-source-mirror*.service",
        "--all", "--no-legend", "--no-pager", "--plain", "--full",
    ])
    if code != 0:
        return {"state": "unknown", "reason": "Không gọi được systemctl kiểm tra Source Mirror."}
    for line in stdout.splitlines():
        fields = line.split()
        if len(fields) >= 4 and fields[0].endswith(".service") and fields[0] not in SOURCE_MIRROR_DAEMONS:
            if fields[2] in {"active", "activating", "reloading", "deactivating"}:
                return {"state": "busy", "reason": f"Đang chạy {fields[0]}."}
    code, show_out, _ = cmd_runner(["systemctl", "show", *SOURCE_MIRROR_WATCH, "-p", "ActiveState,ControlGroup"])
    process_ids: set[str] = set()
    if code == 0:
        for block in show_out.strip().split("\n\n"):
            row = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
            group = row.get("ControlGroup")
            if row.get("ActiveState") == "active" and group:
                cg_path = Path("/sys/fs/cgroup") / group.lstrip("/") / "cgroup.procs"
                try:
                    pids = set(cg_path.read_text(encoding="utf-8").split())
                    if len(pids) > 1:
                        return {"state": "busy", "reason": "Source Mirror worker hoặc AGY broker đang có tiến trình con."}
                    process_ids.update(pids)
                except OSError:
                    pass
    locks_path = Path("/proc/locks")
    if process_ids and locks_path.is_file():
        try:
            for line in locks_path.read_text(encoding="utf-8").splitlines():
                fields = line.split()
                if len(fields) > 4 and fields[1] == "FLOCK" and fields[4] in process_ids:
                    return {"state": "busy", "reason": "Source Mirror đang giữ khóa file (FLOCK)."}
        except OSError:
            pass
    return {"state": "idle", "reason": "Rảnh — không có khóa hay tiến trình con đang chạy."}


def host_health(
    started_at: float,
    bind_label: str,
    auth_enabled: bool,
    cmd_runner=run_command,
    disk_path: Path | None = None,
) -> dict:
    l1, l5, l15 = _loadavg()
    target_disk = disk_path or (Path("/data") if Path("/data").is_dir() else Path.cwd())
    return {
        "hostname": socket.gethostname(),
        "platform": platform.platform(terse=True),
        "uptime_seconds": _uptime_seconds(),
        "hub_uptime_seconds": max(0, int(time.monotonic() - started_at)),
        "bind": bind_label,
        "auth_enabled": bool(auth_enabled),
        "cpu": {"cores": os.cpu_count() or 1, "load_1m": l1, "load_5m": l5, "load_15m": l15},
        "memory": _meminfo(),
        "disk": _disk_usage(target_disk),
        "source_mirror": source_mirror_status(cmd_runner),
    }


def emergency_pause_all(hub) -> dict:
    """Disable and stop every allowlisted controllable user unit (never bot-hub.service)."""
    units: list[str] = []
    for entry in hub.config.bots:
        if entry.controllable and entry.unit_scope == "user" and entry.unit and entry.unit != "bot-hub.service":
            if entry.unit not in units:
                units.append(entry.unit)
    mgmt = hub.config.management
    if mgmt.enabled and mgmt.community and mgmt.community.draft_timer:
        dt_unit = mgmt.community.draft_timer
        if dt_unit != "bot-hub.service" and dt_unit not in units:
            units.append(dt_unit)
    results = []
    all_ok = True
    for unit in units:
        if unit.endswith(".timer"):
            ok_dis, msg_dis = hub.systemd.control(unit, "user", "disable")
            ok_stp, msg_stp = hub.systemd.control(unit, "user", "stop")
            ok = ok_dis and ok_stp
            msg = msg_dis if ok else f"{msg_dis} | {msg_stp}"
        else:
            ok, msg = hub.systemd.control(unit, "user", "stop")
        if not ok:
            all_ok = False
        results.append({"unit": unit, "ok": ok, "message": msg})
    stopped_count = sum(1 for r in results if r["ok"])
    return {
        "ok": all_ok,
        "paused": results,
        "summary": f"Đã tạm dừng khẩn cấp {stopped_count}/{len(results)} unit điều khiển được.",
    }
