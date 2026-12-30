"""Sign the Agent CLIs of this user in and out from the Hub: open a link, confirm or paste a code, done.

The bots run as the same user, so they use the login the CLI saves. Links, codes and answers stay in memory:
they reach no file, log or audit entry. The Hub never reads a credential. It only moves a finished Codex login.
"""
from __future__ import annotations

import codecs
import http.client
import json
import math
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from agentfleet_common import spend

SIGN_IN = 15 * 60  # seconds; a Codex device code lives this long
CHECK = 12  # below the 20 seconds after which the page gives up
CACHE = 60
OUTPUT = 64 * 1024
# Any of these would silently replace the subscription login that is being checked or made.
KEYS = ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL", "CLAUDE_CODE_OAUTH_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY")

# The versions are pinned by scripts/install-agents.sh.
PINNED = {"DISABLE_UPDATES": "1", "AGY_CLI_DISABLE_AUTO_UPDATE": "true"}

_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\))|[\x00-\x08\x0b-\x1f\x7f]")
_LINK = re.compile(r"https://([\w.-]+)(?=[/?#\s])[^\s\"'<>]*(?=\s)")  # complete: something follows it
_CODE = re.compile(r"\b[A-Z0-9]{4,5}-[A-Z0-9]{4,5}\b")
_EMAIL = re.compile(r"([\w.+-])[\w.+-]*@([\w-]+\.[\w.-]*\w)")


class AccountError(Exception):
    def __init__(self, status: int, message: str) -> None:
        self.status = status
        super().__init__(message)


@dataclass(frozen=True)
class Vendor:
    id: str
    label: str
    used_by: str
    command: tuple[str, ...]
    login: tuple[str, ...]
    status: tuple[str, ...]
    logout: tuple[str, ...]
    hosts: tuple[str, ...]  # the only sites a link may lead to
    device: bool = False  # the site asks for a code, instead of showing one to paste here
    key: bool = False  # an API key and no CLI, see KeyStore


VENDORS = (
    # `codex login` deletes the login in use before it starts, so it runs in a home of its own, see Job.
    Vendor("codex", "Codex (ChatGPT)", "Community · Deals", ("codex",), ("login", "--device-auth"), ("login", "status"),
           ("logout",), ("auth.openai.com",), device=True),
    Vendor("claude", "Claude", "Community · Deals", ("claude",), ("auth", "login"), ("auth", "status", "--json"),
           ("auth", "logout"), ("claude.ai", "claude.com")),
    Vendor("agy", "Antigravity (agy)", "Community · Deals", ("agy",), ("login", "--no-browser"), ("login", "--status"),
           ("logout",), ("accounts.google.com",)),
    Vendor("deepseek", "DeepSeek", "Community · Deals", (), (), (), (), (), key=True),
    Vendor("gemini", "Gemini API (AI Studio)", "Community · Deals", (), (), (), (), (), key=True),
)


def plain(raw: str) -> str:
    return _ANSI.sub("", raw)


def masked(text: str) -> str | None:
    found = _EMAIL.search(text)
    return f"{found[1]}***@{found[2]}" if found else None


def read_status(vendor: str, code: int, output: str) -> dict:
    """state: on, off or unknown. An answer that is not understood is never shown as signed out."""
    text = plain(output)
    low = text.lower()
    method = ""
    if vendor == "claude":
        try:
            data = json.loads(text[text.index("{"):text.rindex("}") + 1])
            signed = data["loggedIn"]
        except (ValueError, KeyError, TypeError):
            return dict(state="unknown", method="", account=None)
        state = "on" if signed is True else "off"
        if signed is True:
            method = "Gói thuê bao" if data.get("authMethod") == "claude.ai" else "Khóa API hoặc cách khác"
    else:
        state = "on" if code == 0 else "off" if re.search(r"not (?:logged|signed) in", low) else "unknown"
        if state == "on" and vendor == "codex":
            method = "Gói thuê bao" if "using chatgpt" in low else "Khóa API hoặc cách khác"
    return dict(state=state, method=method, account=masked(text) if state == "on" else None)


def deepseek_balance(key: str) -> tuple[int, object]:
    """Tells whether the key works and starts no model. The key goes to this one address, a redirect is not followed."""
    connection = http.client.HTTPSConnection("api.deepseek.com", timeout=8)
    try:
        connection.request("GET", "/user/balance", headers={"Authorization": "Bearer " + key, "Accept": "application/json"})
        response = connection.getresponse()
        return response.status, json.loads(response.read(OUTPUT)) if response.status == 200 else None
    finally:
        connection.close()


def gemini_models(key: str) -> tuple[int, object]:
    """Lists the models, which costs nothing and tells whether Google knows the key. Its credit cannot be read this way."""
    connection = http.client.HTTPSConnection("generativelanguage.googleapis.com", timeout=8)
    try:
        connection.request("GET", "/v1beta/models?pageSize=1000", headers={"x-goog-api-key": key, "Accept": "application/json"})
        response = connection.getresponse()
        raw = response.read(2 * 1024 * 1024)
        # Google answers 400 to a wrong key of the older kind and 401 to one of the newer kind.
        code = 401 if response.status == 400 and b"API_KEY_INVALID" in raw else response.status
        return code, json.loads(raw) if code == 200 else None
    finally:
        connection.close()


class KeyStore:
    """The DeepSeek key of the bots, in the format agentfleet_common.ai_transport.read_key takes."""

    SCOPE = "deepseek|https://api.deepseek.com"
    NAME = "DeepSeek"
    SHAPE, SHAPED = re.compile(r"sk-[A-Za-z0-9_-]{16,200}"), "phải bắt đầu bằng sk-"

    def __init__(self, path: Path | None = None, ask=deepseek_balance) -> None:
        self.path, self.ask = path or Path.home() / ".config/bot-agents/deepseek.json", ask

    def look(self, key: str) -> dict:
        try:
            code, data = self.ask(key)
            if code == 200:
                rows = data["balance_infos"]
                rows = [row for row in rows if float(row["total_balance"]) > 0] or rows[:1]  # one for each currency
                method = "Khóa API · Số dư " + " + ".join(
                    f"{float(row['total_balance']):.2f} {str(row['currency'])[:3]}" for row in rows)
                return dict(state="on", method=method + ("" if data["is_available"] else " · Cần nạp thêm"), account=None)
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, IndexError, RecursionError):
            code = 0
        return dict(state="invalid" if code == 401 else "unknown", method="", account=None)

    def status(self) -> dict:
        try:
            key = json.loads(self.path.read_text("ascii"))["key"]
        except FileNotFoundError:
            return dict(state="off", method="", account=None)
        except (OSError, ValueError, KeyError, TypeError):
            return dict(state="unknown", method="", account=None)
        return self.look(key)

    def save(self, key: object) -> None:
        key = key.strip() if isinstance(key, str) else ""
        if not self.SHAPE.fullmatch(key):
            raise AccountError(400, f"Khóa {self.NAME} không đúng dạng, {self.SHAPED}.")
        state = self.look(key)["state"]
        if state != "on":  # the key in use stays
            raise AccountError(400 if state == "invalid" else 503, f"{self.NAME} không nhận khóa này." if state == "invalid"
                               else f"Chưa kiểm tra được khóa với {self.NAME}. Hãy thử lại sau.")
        self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=self.path.parent, prefix=".key-")  # created 0600
        try:
            with os.fdopen(handle, "w", encoding="ascii") as out:
                json.dump(dict(key=key, scope=self.SCOPE), out)
            os.replace(temp, self.path)
        except OSError:
            os.unlink(temp)
            raise


class GeminiKeys(KeyStore):
    """The key of Google AI Studio, saved the same way."""

    SCOPE = "gemini|https://generativelanguage.googleapis.com"
    NAME = "Gemini"
    SHAPE, SHAPED = re.compile(r"[A-Za-z0-9._-]{20,200}"), "hãy sao chép lại toàn bộ khóa từ Google AI Studio"

    def __init__(self, path: Path, ask=gemini_models) -> None:
        super().__init__(path, ask)

    def look(self, key: str) -> dict:
        try:
            code, _ = self.ask(key)
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            code = 0
        return dict(state="on" if code == 200 else "invalid" if code in (401, 403) else "unknown",
                    method="Khóa API" if code == 200 else "", account=None)


class Launcher:
    """Starts a CLI the way the bots get it.

    Under systemd each run is a transient user unit. It then has the environment of the bot units and not the
    sandbox of bot-hub.service, whose MemoryDenyWriteExecute stops JavaScript CLIs from starting.
    """

    def __init__(self) -> None:
        self.units = bool(os.name == "posix" and os.environ.get("INVOCATION_ID") and shutil.which("systemd-run"))
        home = Path.home()
        self.path = os.pathsep.join([os.environ.get("PATH", os.defpath), str(home / ".local/bin"), "/usr/local/bin"])

    def codex_home(self) -> Path:
        return Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")

    def find(self, vendor: Vendor) -> list[str] | None:
        program = shutil.which(vendor.command[0], path=self.path)
        return [program, *vendor.command[1:]] if program else None

    def argv(self, command: list[str], extra: dict, limit: int, unit: str) -> list[str]:
        if not self.units:
            return command
        return ["systemd-run", "--user", "--quiet", "--wait", "--pipe", "--collect", "--unit=" + unit,
                f"--property=RuntimeMaxSec={limit}", "--property=UMask=0077",
                "--property=UnsetEnvironment=" + " ".join(KEYS),
                *(f"--setenv={key}={value}" for key, value in {"PATH": self.path, **PINNED, **extra}.items()), "--", *command]

    def start(self, command: list[str], extra: dict, limit: int, unit: str) -> subprocess.Popen:
        env = {key: value for key, value in os.environ.items() if key.upper() not in KEYS}
        env.update({**PINNED, **extra}, PATH=self.path)
        options = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {"start_new_session": True}
        return subprocess.Popen(self.argv(command, extra, limit, unit), env=env, cwd=Path.home(), bufsize=0,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, **options)

    def kill(self, process: subprocess.Popen, unit: str) -> None:
        """The whole tree: a CLI may be a wrapper script, or have opened a browser."""
        if process.poll() is not None:
            return
        try:
            if self.units:  # ending systemd-run alone would leave the CLI waiting
                subprocess.run(["systemctl", "--user", "stop", unit], capture_output=True, timeout=10, check=False)
            if os.name == "nt":
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, timeout=10,
                               check=False, creationflags=subprocess.CREATE_NO_WINDOW)
            else:
                os.killpg(process.pid, 15)
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            process.wait(3)
        except subprocess.TimeoutExpired:
            process.kill()

    def run(self, command: list[str], limit: int = CHECK) -> tuple[int, str]:
        unit = "bothub-agent-" + uuid.uuid4().hex
        process = self.start(command, {}, limit, unit)
        try:
            output, _ = process.communicate(timeout=limit)
            return process.returncode, output.decode("utf-8", "replace")
        except subprocess.TimeoutExpired:
            self.kill(process, unit)
            return 1, ""
        finally:
            for pipe in (process.stdin, process.stdout):
                pipe.close()


class Job:
    """One sign-in. A reader thread collects what the CLI prints, a second one waits for its end."""

    def __init__(self, vendor: Vendor, command: list[str], launcher: Launcher, check, done) -> None:
        self.id, self.vendor, self.launcher = uuid.uuid4().hex, vendor, launcher
        self.unit = "bothub-login-" + self.id
        self.check, self.done = check, done
        self.lock = threading.Lock()
        self.raw, self.answered, self.cancelled, self.result = "", False, False, None
        self.home = self.stage = None
        extra = {}
        if vendor.id == "codex":
            self.home = launcher.codex_home()
            self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
            self.stage = Path(tempfile.mkdtemp(prefix=".bothub-login-", dir=self.home))  # 0700, same file system
            extra["CODEX_HOME"] = str(self.stage)
        self.deadline = time.monotonic() + SIGN_IN
        try:
            self.process = launcher.start([*command, *vendor.login], extra, SIGN_IN, self.unit)
        except BaseException:
            self._clean()
            raise
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()
        self.waiter = threading.Thread(target=self._wait, daemon=True)
        self.waiter.start()

    def _read(self) -> None:
        decode = codecs.getincrementaldecoder("utf-8")("replace").decode
        try:
            while data := os.read(self.process.stdout.fileno(), 65536):
                with self.lock:
                    self.raw = (self.raw + decode(data))[-OUTPUT:]
        except (OSError, ValueError):
            pass

    def _wait(self) -> None:
        label, late = self.vendor.label, False
        try:
            code = self.process.wait(max(0, self.deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            late, code = True, 1
            self.launcher.kill(self.process, self.unit)
        phase, message = "failed", f"{label} chưa nhận đăng nhập này. Hãy kết nối lại để lấy mã mới."
        try:
            with self.lock:  # a cancel is either before the login is put in place, or too late
                self.raw = ""
                cancelled = self.cancelled
                if not cancelled and code == 0 and self.stage:
                    os.replace(self.stage / "auth.json", self.home / "auth.json")
                if not cancelled and code == 0:
                    self.answered = True
                    phase = "checking"
            if cancelled:
                phase, message = "cancelled", "Đã hủy. Chưa có gì thay đổi."
            elif late:
                message = "Quá 15 phút chưa đăng nhập xong nên đã dừng."
            elif phase == "checking":
                if self.check(self.vendor)["state"] == "on":
                    phase, message = "done", f"Đã kết nối {label}."
                else:
                    phase, message = "failed", f"Đăng nhập xong nhưng chưa xác nhận được trạng thái {label}. Hãy bấm Kiểm tra lại."
        except Exception:  # noqa: BLE001 - the page must learn that it ended
            phase, message = "failed", f"Chưa lưu được đăng nhập {label} trên máy chủ."
        finally:
            self._clean()
        self.result = dict(phase=phase, message=message)
        self.reader.join(1)
        if not self.reader.is_alive():  # a browser the CLI opened may still hold the pipe
            self.process.stdout.close()
        self.process.stdin.close()
        self.done(self, phase)

    def _clean(self) -> None:
        if self.stage:
            shutil.rmtree(self.stage, ignore_errors=True)

    def _look(self) -> dict:
        """Call with the lock held."""
        if self.cancelled:
            return dict(phase="stopping")
        if self.answered:
            return dict(phase="checking")
        text = plain(self.raw)
        link = next((m[0] for m in _LINK.finditer(text) if m[1] in self.vendor.hosts), None)
        code = _CODE.search(text.replace(link, "")) if link and self.vendor.device else None
        if not link or self.vendor.device and not code:
            return dict(phase="starting")
        return dict(phase="waiting", url=link, code=code and code[0], needs_answer=not self.vendor.device)

    def view(self) -> dict:
        with self.lock:
            look = self.result or self._look()
        return dict(look, id=self.id, vendor=self.vendor.id, label=self.vendor.label,
                    seconds=max(0, int(self.deadline - time.monotonic())))

    def answer(self, text: object) -> None:
        text = text.strip() if isinstance(text, str) else ""
        if not 0 < len(text) <= 4096 or not text.isprintable():
            raise AccountError(400, "Mã vừa dán không đúng dạng.")
        with self.lock:
            if self.result or not self._look().get("needs_answer"):
                raise AccountError(409, "Bước này đã qua. Trang đang tải lại trạng thái.")
            self.answered = True
            try:
                os.write(self.process.stdin.fileno(), (text + "\n").encode())
            except OSError:
                raise AccountError(409, "Phiên đăng nhập đã kết thúc. Hãy kết nối lại.") from None

    def cancel(self) -> None:
        with self.lock:
            if self.result or self.cancelled:
                return
            self.cancelled = True
        self.launcher.kill(self.process, self.unit)


class AgentAccounts:
    def __init__(self, vendors: tuple[Vendor, ...] = VENDORS, launcher: Launcher | None = None,
                 keys: KeyStore | None = None, gemini: GeminiKeys | None = None) -> None:
        self.vendors = {vendor.id: vendor for vendor in vendors}
        self.launcher = launcher or Launcher()
        self.keys = keys or KeyStore()
        self.stores = dict(deepseek=self.keys, gemini=gemini or GeminiKeys(self.keys.path.with_name("gemini.json")))
        self.lock = threading.Lock()  # guards job and cache, never held while a CLI runs
        self.job: Job | None = None
        self.busy = False  # a start or a sign-out
        self.cache: dict[str, tuple[float, dict]] = {}
        self.versions = dict.fromkeys(self.vendors, 0)

    def check(self, vendor: Vendor) -> dict:
        with self.lock:
            version = self.versions[vendor.id]
        command = None if vendor.key else self.launcher.find(vendor)
        if vendor.key:
            found = self.stores[vendor.id].status()
        elif command is None:
            found = dict(state="missing", method="", account=None)
        else:
            try:
                code, output = self.launcher.run([*command, *vendor.status])
                found = read_status(vendor.id, code, output)
                if vendor.id == "agy" and 'unexpected argument "login"' in output:
                    # Before 1.6 only its terminal screen signs in. Listing the models still tells whether it is.
                    code, output = self.launcher.run([*command, "models"])
                    state = "on" if code == 0 else "off" if "sign in" in output.lower() else "unknown"
                    found = dict(state=state, method="", account=None, outdated=True)
            except (OSError, subprocess.SubprocessError):
                found = dict(state="unknown", method="", account=None)
        with self.lock:
            if version == self.versions[vendor.id]:  # not a reading from before a change
                self.cache[vendor.id] = (time.monotonic(), found)
        return found

    def _forget(self, vendor: Vendor) -> None:
        with self.lock:
            self.versions[vendor.id] += 1
            self.cache.pop(vendor.id, None)

    def view(self, fresh: bool = False) -> dict:
        now = time.monotonic()
        with self.lock:
            job = self.job
            known = {} if fresh else {key: value for key, (at, value) in self.cache.items() if now - at < CACHE}
        missing = [vendor for key, vendor in self.vendors.items() if key not in known]
        if missing:
            with ThreadPoolExecutor(len(missing)) as pool:
                known.update(zip([vendor.id for vendor in missing], pool.map(self.check, missing)))
        return dict(vendors=[dict(known[v.id], id=v.id, label=v.label, used_by=v.used_by, key=v.key, **(self.spending(v) if v.key else {})) for v in self.vendors.values()],
                    job=job.view() if job else None)

    @staticmethod
    def spending(vendor: Vendor) -> dict:
        try:
            return dict(currencies=spend.CURRENCIES[vendor.id], spend=spend.state(vendor.id))
        except (OSError, sqlite3.Error):
            return dict(currencies=spend.CURRENCIES[vendor.id], spend=None)  # the bots cannot read it either and send nothing

    @staticmethod
    def cap(vendor: Vendor | None, amount: object, currency: object) -> float:
        if vendor is None or not vendor.key:
            raise AccountError(400, "Hãng này không tính tiền theo khóa API.")
        if currency not in spend.CURRENCIES[vendor.id]:
            raise AccountError(400, f"{vendor.label} chỉ tính bằng {' hoặc '.join(spend.CURRENCIES[vendor.id])}.")
        if type(amount) not in (int, float) or not math.isfinite(amount) or not 0 <= amount <= spend.HIGHEST[currency]:
            raise AccountError(400, f"Cần đặt trần chi phí mỗi tháng, từ 0 đến {spend.HIGHEST[currency]:.0f} {currency}.")
        return float(amount)

    def set_cap(self, vendor_id: object, amount: object, currency: object = "USD") -> None:
        vendor = self.vendors.get(vendor_id) if isinstance(vendor_id, str) else None
        amount = self.cap(vendor, amount, currency)
        try:
            spend.set_cap(vendor.id, amount, currency)
        except (OSError, sqlite3.Error):
            raise AccountError(503, "Máy chủ chưa lưu được trần chi phí.") from None

    def connected(self, vendor_id: object) -> bool:
        """Whether connecting would replace a login or key. In doubt it would."""
        vendor = self.vendors.get(vendor_id) if isinstance(vendor_id, str) else None
        if vendor is None:
            return False
        if vendor.key:
            return self.stores[vendor.id].path.exists()
        return next(row for row in self.view()["vendors"] if row["id"] == vendor.id)["state"] not in ("off", "missing")

    def _claim(self, vendor_id: object) -> tuple[Vendor, list[str]]:
        vendor = self.vendors.get(vendor_id) if isinstance(vendor_id, str) else None
        if vendor is None:
            raise AccountError(400, "Hãng AI không hợp lệ.")
        command = [] if vendor.key else self.launcher.find(vendor)
        if command is None:
            raise AccountError(409, f"Máy chủ chưa cài {vendor.label}.")
        with self.lock:
            if self.cache.get(vendor.id, (0, {}))[1].get("outdated"):
                raise AccountError(409, f"{vendor.label} trên máy chủ là bản cũ, chưa hỗ trợ đăng nhập từ Bot Hub.")
            if self.busy or self.job and self.job.result is None:
                raise AccountError(409, "Đang kết nối một tài khoản khác. Hãy đợi xong rồi thử lại.")
            self.busy = True
        return vendor, command

    def connect(self, vendor_id: object, done=lambda vendor, phase: None, key: object = None,
                cap: object = None, currency: object = "USD") -> None:
        vendor, command = self._claim(vendor_id)
        if vendor.key:
            try:
                self.cap(vendor, cap, currency)  # no key without a cap
                self.stores[vendor.id].save(key)
                self.set_cap(vendor.id, cap, currency)
                self._forget(vendor)
            except OSError:
                raise AccountError(503, "Máy chủ chưa lưu được khóa.") from None
            finally:
                self.busy = False
            return done(vendor.id, "done")

        def check(vendor):
            self._forget(vendor)
            return self.check(vendor)

        try:
            job = Job(vendor, command, self.launcher, check, lambda job, phase: done(vendor.id, phase))
            with self.lock:
                self.job = job
        except OSError:
            raise AccountError(503, f"Máy chủ chưa mở được {vendor.label}.") from None
        finally:
            self.busy = False

    def logout(self, vendor_id: object) -> None:
        vendor, command = self._claim(vendor_id)
        try:
            self.job = None  # its last message no longer holds
            if vendor.key:
                self.stores[vendor.id].path.unlink(missing_ok=True)
            else:
                self.launcher.run([*command, *vendor.logout])
            self._forget(vendor)
            if self.check(vendor)["state"] != "off":
                raise AccountError(503, f"Chưa xác nhận được đã gỡ {vendor.label}. Hãy bấm Kiểm tra lại.")
        except (OSError, subprocess.SubprocessError):
            raise AccountError(503, f"Máy chủ chưa mở được {vendor.label}.") from None
        finally:
            self.busy = False

    def _current(self, job_id: object) -> Job:
        job = self.job
        if job is None or job.id != job_id:
            raise AccountError(409, "Phiên đăng nhập đã kết thúc. Hãy kết nối lại.")
        return job

    def answer(self, job_id: object, text: object) -> None:
        self._current(job_id).answer(text)

    def cancel(self, job_id: object) -> None:
        self._current(job_id).cancel()

    def close(self) -> None:
        if self.job and self.job.result is None:
            self.job.cancel()
            self.job.waiter.join(10)
