"""Systemd status, safe user-unit controls, and journalctl log reader."""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .activity import valid_unit
from .timeutil import iso, local_text

CALENDAR_EXPR = re.compile(r"^[A-Za-z0-9 *:,./_-]{1,160}$")
SCHEDULE_DROPIN = "90-bothub-schedule.conf"

PROPERTIES = (
    "ActiveState,SubState,Result,ActiveEnterTimestamp,InactiveEnterTimestamp,ExecMainStartTimestamp,"
    "LastTriggerUSec,NextElapseUSecRealtime,Unit,LoadState,Type,NRestarts,UnitFileState"
)
TIMEOUT = 5
CACHE_SECONDS = 15
CONTROL_ACTIONS = ("enable", "disable", "start", "stop", "run_now")


def paired_service(unit: str) -> str:
    return unit[:-6] + ".service" if unit.endswith(".timer") else unit


def _parse_enabled(value: str) -> bool | None:
    if value in ("enabled", "enabled-runtime"):
        return True
    if value in ("disabled", "masked", "masked-runtime", "static"):
        return False
    return None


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
    enabled: bool | None = None


def run_command(argv: list[str]) -> tuple[int, str, str]:
    env = dict(os.environ, TZ="UTC", LC_ALL="C")  # makes timestamps parseable
    try:
        done = subprocess.run(
            argv, capture_output=True, text=True, errors="replace", timeout=TIMEOUT, env=env, check=False
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return 1, "", type(exc).__name__
    return done.returncode, done.stdout, done.stderr


def run_systemctl(argv: list[str]) -> str | None:
    code, stdout, _ = run_command(argv)
    return stdout if code == 0 else None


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
    def __init__(self, runner=run_systemctl, clock=time.monotonic, cmd_runner=run_command) -> None:
        self._runner = runner
        self._clock = clock
        self._cmd = cmd_runner
        self._cache: dict[tuple[str, str], tuple[float, dict[str, str] | None]] = {}
        self._lock = threading.Lock()

    def invalidate(self, unit: str, scope: str) -> None:
        with self._lock:
            self._cache.pop((scope, unit), None)
            self._cache.pop((scope, paired_service(unit)), None)

    def control(self, unit: str, scope: str, action: str) -> tuple[bool, str]:
        if scope != "user":
            return False, "Chỉ cho phép điều khiển dịch vụ scope user."
        if not valid_unit(unit) or unit == "bot-hub.service":
            return False, "Unit không được phép điều khiển."
        if action not in CONTROL_ACTIONS:
            return False, "Hành động không hợp lệ."
        target = paired_service(unit)
        if action == "enable":
            argv = ["systemctl", "--user", "enable", "--now", unit]
            ok_msg = f"Đã bật lịch {unit}."
        elif action == "disable":
            argv = ["systemctl", "--user", "disable", "--now", unit]
            ok_msg = f"Đã tắt lịch {unit}."
        elif action == "start":
            argv = ["systemctl", "--user", "start", "--no-block", unit]
            ok_msg = f"Đã gửi lệnh chạy {unit}."
        elif action == "stop":
            argv = ["systemctl", "--user", "stop", target]
            if unit != target:
                self._cmd(["systemctl", "--user", "stop", unit])
            ok_msg = f"Đã dừng {target}."
        else:  # run_now
            argv = ["systemctl", "--user", "start", "--no-block", target]
            ok_msg = f"Đã kích hoạt chạy ngay {target}."
        code, _, stderr = self._cmd(argv)
        self.invalidate(unit, scope)
        if code != 0:
            detail = (stderr or "").strip().splitlines()
            msg = detail[-1][:200] if detail else f"mã thoát {code}"
            return False, f"Lệnh systemctl thất bại: {msg}"
        return True, ok_msg

    def logs(self, unit: str, scope: str, lines: int = 80) -> tuple[bool, list[str], str]:
        if not valid_unit(unit):
            return False, [], unit
        count = max(10, min(200, int(lines)))
        target = paired_service(unit)
        argv = ["journalctl"] + (["--user"] if scope == "user" else []) + [
            "-u", target, "-n", str(count), "--no-pager", "--output=short-iso"
        ]
        code, stdout, stderr = self._cmd(argv)
        if code != 0:
            msg = (stderr or stdout or "Không đọc được nhật ký.").strip().splitlines()
            return False, [line[:500] for line in msg[-10:]], target
        cleaned = [line[:500] for line in stdout.splitlines() if line.strip()]
        return True, cleaned, target

    @staticmethod
    def _parse_timer_file(path: Path) -> tuple[str | None, bool | None]:
        """Parse last non-empty OnCalendar and Persistent inside [Timer]."""
        if not path.is_file():
            return None, None
        on_calendar: str | None = None
        persistent: bool | None = None
        in_timer = False
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return None, None
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith(("#", ";")):
                continue
            if line.startswith("[") and line.endswith("]"):
                in_timer = line == "[Timer]"
                continue
            if not in_timer or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key = key.strip()
            val = val.strip()
            if key == "OnCalendar" and val:
                on_calendar = val
            elif key == "Persistent":
                lower = val.lower()
                if lower in ("true", "yes", "1", "on"):
                    persistent = True
                elif lower in ("false", "no", "0", "off"):
                    persistent = False
        return on_calendar, persistent

    def preview_calendar(self, expr: object) -> dict:
        if not isinstance(expr, str):
            return {"valid": False, "normalized": "", "next_runs": [], "error": "Biểu thức lịch phải là chuỗi."}
        cleaned = " ".join(expr.strip().split())
        if not cleaned or not CALENDAR_EXPR.fullmatch(cleaned):
            return {
                "valid": False,
                "normalized": "",
                "next_runs": [],
                "error": "Biểu thức OnCalendar chỉ nhận chữ, số và ký tự * : , . / _ - (tối đa 160 ký tự).",
            }
        code, stdout, stderr = self._cmd(["systemd-analyze", "calendar", "--iterations=3", cleaned])
        if code != 0:
            msg = (stderr or stdout or "Biểu thức lịch không hợp lệ.").strip().splitlines()
            return {
                "valid": False,
                "normalized": "",
                "next_runs": [],
                "error": msg[-1][:240] if msg else "Biểu thức lịch không hợp lệ.",
            }
        normalized = ""
        next_runs: list[str] = []
        for raw_line in stdout.splitlines():
            line = raw_line.strip()
            if line.startswith("Normalized form:"):
                normalized = line.split(":", 1)[1].strip()
            elif line.startswith(("Next elapse:", "Iter.", "Iteration ")):
                value = line.split(":", 1)[1].strip() if ":" in line else line
                if value and value != "never":
                    stamp = parse_stamp(value)
                    next_runs.append(local_text(stamp) if stamp else value[:120])
        return {"valid": True, "normalized": normalized or cleaned, "next_runs": next_runs[:3], "error": ""}

    def schedule_info(self, unit: str, user_dir: Path) -> dict:
        if not valid_unit(unit) or not unit.endswith(".timer"):
            raise ValueError("Chỉ hỗ trợ chỉnh lịch cho .timer unit hợp lệ.")
        base_path = Path(user_dir) / unit
        dropin_path = Path(user_dir) / f"{unit}.d" / SCHEDULE_DROPIN
        default_cal, default_persist = self._parse_timer_file(base_path)
        override_cal, override_persist = self._parse_timer_file(dropin_path)
        st = self.state(unit, "user")
        return {
            "unit": unit,
            "on_calendar": override_cal or default_cal or "",
            "default_on_calendar": default_cal or "",
            "persistent": override_persist if override_persist is not None else bool(default_persist),
            "default_persistent": bool(default_persist),
            "has_override": dropin_path.is_file(),
            "enabled": st.enabled if st.known else None,
            "active": bool(st.known and st.active),
            "next_run": iso(st.next_run) if st.next_run else None,
            "last_run": iso(st.last_run) if st.last_run else None,
        }

    def save_schedule(self, unit: str, user_dir: Path, on_calendar: object, persistent: object) -> dict:
        if not valid_unit(unit) or not unit.endswith(".timer"):
            raise ValueError("Unit timer không hợp lệ.")
        if not isinstance(persistent, bool):
            raise ValueError("persistent phải là boolean.")
        preview = self.preview_calendar(on_calendar)
        if not preview["valid"]:
            raise ValueError(preview["error"] or "Biểu thức lịch không hợp lệ.")
        expr = preview["normalized"]
        dropin_dir = Path(user_dir) / f"{unit}.d"
        dropin_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        dropin_path = dropin_dir / SCHEDULE_DROPIN
        content = (
            "[Timer]\n"
            "OnCalendar=\n"
            f"OnCalendar={expr}\n"
            f"Persistent={'true' if persistent else 'false'}\n"
        )
        was_active = self.state(unit, "user").active
        fd, tmp = tempfile.mkstemp(dir=dropin_dir, prefix=".sched-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(content)
            os.chmod(tmp, 0o600)
            os.replace(tmp, dropin_path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        code, _, stderr = self._cmd(["systemctl", "--user", "daemon-reload"])
        if code != 0:
            detail = (stderr or "").strip().splitlines()
            raise RuntimeError(f"daemon-reload thất bại: {detail[-1][:180] if detail else code}")
        # Never enable or start a disabled timer; only refresh next elapse if already active.
        if was_active:
            self._cmd(["systemctl", "--user", "restart", unit])
        self.invalidate(unit, "user")
        info = self.schedule_info(unit, user_dir)
        info["preview"] = preview
        return info

    def reset_schedule(self, unit: str, user_dir: Path) -> dict:
        if not valid_unit(unit) or not unit.endswith(".timer"):
            raise ValueError("Unit timer không hợp lệ.")
        dropin_path = Path(user_dir) / f"{unit}.d" / SCHEDULE_DROPIN
        was_active = self.state(unit, "user").active
        if dropin_path.is_file():
            dropin_path.unlink()
        code, _, stderr = self._cmd(["systemctl", "--user", "daemon-reload"])
        if code != 0:
            detail = (stderr or "").strip().splitlines()
            raise RuntimeError(f"daemon-reload thất bại: {detail[-1][:180] if detail else code}")
        if was_active:
            self._cmd(["systemctl", "--user", "restart", unit])
        self.invalidate(unit, "user")
        return self.schedule_info(unit, user_dir)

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
            enabled=_parse_enabled(props.get("UnitFileState", "")),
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
            enabled=_parse_enabled(props.get("UnitFileState", "")),
        )
