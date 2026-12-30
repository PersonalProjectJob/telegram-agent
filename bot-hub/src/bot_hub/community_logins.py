"""Sign the Community personas in to Nexora from the Hub.

The bot does the work: `runner --login` takes the password on stdin, opens the sign-in page, checks that the right
persona came up, and only then keeps the password for the next expiry. The Hub holds a password in memory until its
turn, and reads from the bot's files only whether there is one and whether Nexora refused it.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

from .agent_accounts import AccountError, Launcher
from .community_admin import CommunityAdmin, _account_key
from .systemd import parse_show, run_systemctl

LIMIT = 150  # seconds for one sign-in
FAILED = "Chưa đăng nhập được. Hãy thử lại."


def bot_command(unit: str) -> tuple[list[str], dict]:
    """Python, module and environment of the bot, as its audit unit has them."""
    props = parse_show(run_systemctl(["systemctl", "--user", "show", unit, "-p", "Environment", "-p", "ExecStart"]) or "")
    found = re.search(r"argv\[\]=(.+?) rotation --audit ;", props.get("ExecStart", ""))
    if not found:
        raise AccountError(503, "Máy chủ chưa cài bot Community.")
    return shlex.split(found[1]), dict(item.split("=", 1) for item in shlex.split(props.get("Environment", "")) if "=" in item)


class CommunityLogins:
    def __init__(self, admin: CommunityAdmin, unit: str, launcher: Launcher | None = None, command=bot_command) -> None:
        self.admin, self.unit, self.launcher, self.command = admin, unit, launcher or Launcher(), command
        self.store = admin.sessions_dir.parent / "credentials"
        self.lock = threading.Lock()
        self.jobs: dict[str, dict] = {}
        self.process = None  # with the unit it runs in
        self.closed = False
        self.pool = ThreadPoolExecutor(1)  # the bot takes one browser at a time

    def _file(self, account: dict):
        key = _account_key(account)
        return self.store / (key + ".json") if re.fullmatch(r"[\w.+-]+", key) else None

    def _password(self, account: dict) -> str:
        """none, saved or rejected. Never the password."""
        path = self._file(account)
        try:
            row = json.loads(path.read_text("utf-8")) if path else {}
        except (OSError, ValueError):
            return "none"
        if not isinstance(row, dict) or not row.get("password") or row.get("email") != account.get("email"):
            return "none"
        return "rejected" if row.get("rejected") else "saved"

    def view(self) -> dict:
        roster = self.admin.get_roster()["accounts"]
        with self.lock:
            jobs = {dna: dict(job) for dna, job in self.jobs.items()}
        return dict(accounts=[dict(dna=a["dna"], name=a["display_name"], email=a["email"], session=a["session_state"],
                                   password=self._password(a), job=jobs.get(a["dna"])) for a in roster],
                    running=any(job["phase"] in ("queued", "running") for job in jobs.values()))

    def saved(self, names: object) -> bool:
        """Whether a password is kept for one of these personas, so that signing in would replace it."""
        return isinstance(names, dict) and any(
            row["dna"] in names and row["password"] != "none" for row in self.view()["accounts"])

    def connect(self, passwords: object, done=lambda dna, ok, message: None) -> int:
        accounts = {a["dna"]: a for a in self.admin.activity_accounts()}
        if not isinstance(passwords, dict) or not passwords or passwords.keys() - accounts.keys():
            raise AccountError(400, "Danh sách tài khoản không hợp lệ.")
        if not all(isinstance(p, str) and 0 < len(p) <= 256 and p.isprintable() for p in passwords.values()):
            raise AccountError(400, "Mật khẩu Nexora không đúng dạng.")
        if any(self._file(accounts[dna]) is None for dna in passwords):
            raise AccountError(400, "Email của persona không hợp lệ.")
        command = self.command(self.unit)
        with self.lock:
            if any(self.jobs.get(dna, {}).get("phase") in ("queued", "running") for dna in passwords):
                raise AccountError(409, "Tài khoản này đang được đăng nhập.")
            self.jobs.update({dna: dict(phase="queued", message="") for dna in passwords})
        for dna, password in passwords.items():
            self.pool.submit(self._run, accounts[dna], password, command, done)
        return len(passwords)

    def _run(self, account: dict, password: str, command: tuple, done) -> None:
        dna, ok, message = account["dna"], False, FAILED
        try:
            with self.lock:
                self.jobs[dna] = dict(phase="running", message="")
            ok, message = self._login(account, password, *command)
        except Exception:  # noqa: BLE001 - the page must learn that it ended
            pass
        with self.lock:
            self.jobs[dna] = dict(phase="done" if ok else "failed", message=message)
        done(dna, ok, message)

    def _login(self, account: dict, password: str, argv: list[str], env: dict) -> tuple[bool, str]:
        unit = "bothub-login-" + uuid.uuid4().hex
        with self.lock:
            if self.closed:
                return False, FAILED
            process = self.launcher.start([*argv, "runner", "--login", _account_key(account), "--remember"], env, LIMIT, unit)
            self.process = (process, unit)
        try:
            output, _ = process.communicate(json.dumps(dict(password=password)).encode(), timeout=LIMIT)
        except subprocess.TimeoutExpired:
            self.launcher.kill(process, unit)
            return False, "Quá thời gian chờ Nexora. Hãy thử lại."
        finally:
            self.process = None
            for pipe in (process.stdin, process.stdout):
                pipe.close()
        for line in reversed(output.decode("utf-8", "replace").splitlines()):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and row.get("status") == "session_renewed" and process.returncode == 0:
                return True, "Đã đăng nhập."
            if isinstance(row, dict) and row.get("status") == "login_failed":
                return False, str(row.get("reason") or FAILED)[:200] + "."
        return False, FAILED

    def forget(self, dna: object) -> None:
        account = next((a for a in self.admin.activity_accounts() if a["dna"] == dna), None)
        path = account and self._file(account)
        if not path:
            raise AccountError(404, "Không tìm thấy persona.")
        with self.lock:
            if self.jobs.get(dna, {}).get("phase") in ("queued", "running"):
                raise AccountError(409, "Tài khoản này đang được đăng nhập.")
            self.jobs.pop(dna, None)
        path.unlink(missing_ok=True)

    def prune(self) -> None:
        """Drop the passwords of personas that were removed or got another email."""
        keep = {self._file(a) for a in self.admin.activity_accounts() if self._password(a) != "none"}
        for path in self.store.glob("*.json"):
            if path not in keep:
                path.unlink(missing_ok=True)

    def close(self) -> None:
        with self.lock:
            self.closed, running = True, self.process
        self.pool.shutdown(wait=False, cancel_futures=True)
        if running:
            self.launcher.kill(*running)
