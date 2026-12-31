"""Sign the Agent CLIs of this user in and out from the Hub: open a link, confirm or paste a code, done.

The bots run as the same user, so they use the login the CLI saves. Links, codes and answers stay in memory:
they reach no file, log or audit entry. The Hub never reads a credential. It only moves a finished Codex login.

Every vendor takes several accounts, or API keys, see agentfleet_common.logins. A new one joins the list when it is complete.
"""
from __future__ import annotations

import codecs
from datetime import datetime
import hashlib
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

from agentfleet_common import logins, spend

SIGN_IN = 15 * 60  # seconds; a Codex device code lives this long
CHECK = 12  # below the 20 seconds after which the page gives up
CACHE = 60
MOST = 6  # accounts or keys of one vendor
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


def person(text: str) -> str | None:
    """Tells the same account from another one with the same masked address. Never leaves this process."""
    found = _EMAIL.search(plain(text))
    return hashlib.sha256(found[0].lower().encode()).hexdigest() if found else None


def read_usage(output: str) -> list[dict]:
    """What `agy usage --json` says is left, one row for each group of models. It costs nothing."""
    try:
        groups = json.loads(output[output.index("{"):])["command"]["data"]["groups"]
        rows = []
        for group in groups[:6]:
            bucket = min(group["buckets"], key=lambda b: float(b["remaining_fraction"]))
            when = bucket.get("reset_time")
            rows.append(dict(name=str(group["name"])[:40], left=round(100 * min(1, max(0, float(bucket["remaining_fraction"])))),
                             reset=datetime.fromisoformat(when.replace("Z", "+00:00")).timestamp() if when else None))
        return rows
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return []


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
    """The DeepSeek keys of the bots, in the format agentfleet_common.ai_transport.read_key takes."""

    ID = "deepseek"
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

    def file(self, account: str = logins.MAIN) -> Path:
        return self.path if account == logins.MAIN else logins.key_file(self.ID, account)

    def read(self, account: str = logins.MAIN) -> str | None:
        """None when there is no such key; one that cannot be read raises."""
        try:
            return str(json.loads(self.file(account).read_text("ascii"))["key"])
        except FileNotFoundError:
            return None
        except (KeyError, TypeError):
            raise ValueError("damaged key file") from None

    def status(self, account: str = logins.MAIN) -> dict:
        try:
            key = self.read(account)
        except (OSError, ValueError):
            return dict(state="unknown", method="", account=None)
        if key is None:
            return dict(state="off", method="", account=None)
        return dict(self.look(key), account="…" + key[-4:])  # the vendor's own page shows the same four

    def save(self, key: object, account: str = logins.MAIN, others: tuple[str, ...] = ()) -> None:
        key = key.strip() if isinstance(key, str) else ""
        if not self.SHAPE.fullmatch(key):
            raise AccountError(400, f"Khóa {self.NAME} không đúng dạng, {self.SHAPED}.")
        for other in others:
            try:
                if self.read(other) == key:
                    raise AccountError(409, f"Khóa {self.NAME} này đã có trong danh sách.")
            except (OSError, ValueError):
                pass
        state = self.look(key)["state"]
        if state != "on":  # the key in use stays
            raise AccountError(400 if state == "invalid" else 503, f"{self.NAME} không nhận khóa này." if state == "invalid"
                               else f"Chưa kiểm tra được khóa với {self.NAME}. Hãy thử lại sau.")
        path = self.file(account)
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".key-")  # created 0600
        try:
            with os.fdopen(handle, "w", encoding="ascii") as out:
                json.dump(dict(key=key, scope=self.SCOPE), out)
            os.replace(temp, path)
        except OSError:
            os.unlink(temp)
            raise


class GeminiKeys(KeyStore):
    """The keys of Google AI Studio, saved the same way."""

    ID = "gemini"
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
        # systemd-run itself needs the real bus and home; the CLI gets `extra` from --setenv.
        env.update({**PINNED, **({} if self.units else extra)}, PATH=self.path)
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

    def run(self, command: list[str], limit: int = CHECK, extra: dict | None = None) -> tuple[int, str]:
        unit = "bothub-agent-" + uuid.uuid4().hex
        process = self.start(command, extra or {}, limit, unit)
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

    def __init__(self, vendor: Vendor, command: list[str], launcher: Launcher, check, done, account: str = logins.MAIN) -> None:
        self.id, self.vendor, self.launcher = uuid.uuid4().hex, vendor, launcher
        self.unit = "bothub-login-" + self.id
        self.check, self.done = check, done
        self.lock = threading.Lock()
        self.raw, self.answered, self.cancelled, self.result = "", False, False, None
        self.home = self.stage = None
        extra = {} if account == logins.MAIN else logins.env(vendor.id, account)
        if vendor.id == "codex":
            self.home = Path(extra.get("CODEX_HOME") or launcher.codex_home())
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
                found = self.check(self.vendor)
                if found.get("twice"):
                    phase, message = "failed", f"Tài khoản {label} này đã có trong danh sách. Hãy đăng nhập bằng tài khoản khác."
                elif found["state"] == "on":
                    phase, message = "done", f"Đã kết nối {label}."
                else:
                    phase, message = "failed", f"Đăng nhập xong nhưng chưa xác nhận được trạng thái {label}. Hãy " + (
                        "kết nối lại." if found.get("dropped") else "bấm Kiểm tra lại.")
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
        self.cache: dict[tuple[str, str], tuple[float, dict]] = {}
        self.versions = dict.fromkeys(self.vendors, 0)

    @staticmethod
    def order(vendor: Vendor) -> list[str]:
        try:
            return logins.order(vendor.id)
        except (OSError, ValueError):
            raise AccountError(503, f"Không đọc được danh sách tài khoản {vendor.label} trên máy chủ.") from None

    def _save_order(self, vendor: Vendor, accounts: list[str]) -> None:
        try:
            logins.save_order(vendor.id, accounts)
        except OSError:
            raise AccountError(503, f"Máy chủ chưa lưu được danh sách tài khoản {vendor.label}.") from None

    def check(self, vendor: Vendor, account: str = logins.MAIN) -> dict:
        with self.lock:
            version = self.versions[vendor.id]
        extra = {} if vendor.key else logins.env(vendor.id, account)
        command = None if vendor.key else self.launcher.find(vendor)
        if vendor.key:
            found = self.stores[vendor.id].status(account)
        elif command is None:
            found = dict(state="missing", method="", account=None)
        else:
            try:
                with ThreadPoolExecutor(1) as pool:  # both at the same time, the page waits for them
                    left = pool.submit(self._usage, vendor, account)
                    code, output = self.launcher.run([*command, *vendor.status], CHECK, extra)
                    found = read_status(vendor.id, code, output)
                    found["usage"] = left.result() if found["state"] == "on" else []
                if found["state"] == "on":
                    found["person"] = person(output)
                if vendor.id == "agy" and 'unexpected argument "login"' in output:
                    # Before 1.6 only its terminal screen signs in. Listing the models still tells whether it is.
                    code, output = self.launcher.run([*command, "models"], CHECK, extra)
                    state = "on" if code == 0 else "off" if "sign in" in output.lower() else "unknown"
                    found = dict(state=state, method="", account=None, outdated=True)
            except (OSError, subprocess.SubprocessError):
                found = dict(state="unknown", method="", account=None)
        with self.lock:
            if version == self.versions[vendor.id]:  # not a reading from before a change
                self.cache[vendor.id, account] = (time.monotonic(), found)
        return found

    def _usage(self, vendor: Vendor, account: str) -> list[dict]:
        """Only agy tells how much is left without a call to a model."""
        command = self.launcher.find(vendor) if vendor.id == "agy" else None
        try:
            return read_usage(self.launcher.run([*command, "usage", "--json"], CHECK, logins.env(vendor.id, account))[1]) if command else []
        except (OSError, subprocess.SubprocessError):
            return []


    def _forget(self, vendor: Vendor) -> None:
        with self.lock:
            self.versions[vendor.id] += 1
            for key in [key for key in self.cache if key[0] == vendor.id]:
                del self.cache[key]

    def view(self, fresh: bool = False) -> dict:
        now = time.monotonic()
        with self.lock:
            job = self.job
            known = {} if fresh else {key: value for key, (at, value) in self.cache.items() if now - at < CACHE}
        orders, damaged = {}, set()
        for vendor in self.vendors.values():
            try:
                orders[vendor.id] = self.order(vendor)
            except AccountError:  # the bots use this one then
                orders[vendor.id] = [logins.MAIN]
                damaged.add(vendor.id)
        missing = [(vendor, a) for vendor in self.vendors.values() for a in orders[vendor.id] if (vendor.id, a) not in known]
        if missing:
            with ThreadPoolExecutor(min(8, len(missing))) as pool:
                known.update(zip([(vendor.id, a) for vendor, a in missing], pool.map(lambda pair: self.check(*pair), missing)))
        return dict(vendors=[self._row(v, orders[v.id], known, v.id in damaged) for v in self.vendors.values()],
                    job=job.view() if job else None)

    def _row(self, vendor: Vendor, order: list[str], known: dict, damaged: bool) -> dict:
        accounts = [dict({key: value for key, value in known[vendor.id, a].items() if key != "person"}, id=a) for a in order]
        best = next((row for row in accounts if row["state"] == "on"), accounts[0])
        row = {key: value for key, value in best.items() if key not in ("id", "usage")}
        row.update(id=vendor.id, label=vendor.label, used_by=vendor.used_by, key=vendor.key)
        if vendor.key:
            row.update(self.spending(vendor), account=None, method="")
            for account in accounts:
                account["spend"] = self.spending(vendor, account["id"])["spend"]
        for account in accounts:
            account["rest"] = [dict(why=r["why"], model=r["model"], until=r["until"], reset=r.get("reset"))
                               for r in logins.rests(vendor.id, account["id"])] if len(order) > 1 else []
        return dict(row, accounts=accounts, damaged=damaged)

    def signed_in(self, vendor_id: str) -> dict:
        """The environment of the first signed-in account, to ask the CLI something."""
        row = next(row for row in self.view()["vendors"] if row["id"] == vendor_id)
        return next((logins.env(vendor_id, a["id"]) for a in row.get("accounts", ()) if a["state"] == "on"), {})

    @staticmethod
    def spending(vendor: Vendor, account: str | None = None) -> dict:
        try:
            return dict(currencies=spend.CURRENCIES[vendor.id], spend=spend.state(vendor.id, account))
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

    def set_cap(self, vendor_id: object, amount: object, currency: object = "USD", account: object = None) -> None:
        """Of all keys of the vendor together, or of one key."""
        vendor = self.vendors.get(vendor_id) if isinstance(vendor_id, str) else None
        amount = self.cap(vendor, amount, currency)
        if account is not None:
            account = self._account(vendor, account)
        self._save_cap(vendor, amount, currency, account)

    @staticmethod
    def _save_cap(vendor: Vendor, amount: float, currency: str, account: str | None) -> None:
        try:
            spend.set_cap(vendor.id, amount, currency, account)
        except (OSError, sqlite3.Error):
            raise AccountError(503, "Máy chủ chưa lưu được trần chi phí.") from None

    def credit(self) -> dict:
        """What is left on each DeepSeek key, for the cost page. Not added up: two keys may share one balance."""
        try:
            order = logins.order("deepseek")
        except (OSError, ValueError):
            order = [logins.MAIN]
        left = [(row["method"].partition("Số dư ")[2], row["account"]) for row in map(self.keys.status, order) if row["state"] == "on"]
        return dict(state="on" if left else "off", method="Số dư " + ", ".join(
            f"{amount} ({account})" if len(left) > 1 else amount for amount, account in left))

    def connected(self, vendor_id: object, account: object = None, cap: object = None, currency: object = "USD") -> bool:
        """Whether connecting would replace a login or key, or the common cap of an earlier one. In doubt it would."""
        vendor = self.vendors.get(vendor_id) if isinstance(vendor_id, str) else None
        if vendor is None:
            return False
        if vendor.key:
            try:
                if not self._first(vendor):
                    return account != "new" and self.stores[vendor.id].file(self._account(vendor, account)).exists()
                return spend.changes(vendor.id, self.cap(vendor, cap, currency), currency)
            except (AccountError, OSError, sqlite3.Error):  # connect() then says what is wrong
                return True
        if account == "new":
            return False
        row = next(row for row in self.view()["vendors"] if row["id"] == vendor.id)
        return any(a["state"] not in ("off", "missing") for a in row["accounts"] if a["id"] == (account or logins.MAIN))

    def _account(self, vendor: Vendor, account: object) -> str:
        """One that is in the list. Without an id it is the login the CLI has by itself."""
        account = logins.MAIN if account is None else account
        if account not in self.order(vendor):
            raise AccountError(400, "Tài khoản này không còn trong danh sách. Hãy bấm Kiểm tra lại.")
        return account

    def _place(self, vendor: Vendor) -> str:
        """Where a new login goes: the default one when it is free, else a folder of its own."""
        order = self.order(vendor)
        if logins.MAIN not in order or self.check(vendor)["state"] == "off":
            return logins.MAIN
        if len(order) >= MOST:
            raise AccountError(409, f"{vendor.label} đã có {MOST} tài khoản. Hãy gỡ bớt một tài khoản trước.")
        root = logins.ROOT / vendor.id
        for path in root.glob("*") if root.is_dir() else ():  # a sign-in that a restart of the Hub cut off
            if logins.ID.fullmatch(path.name) and path.name not in order:
                shutil.rmtree(path, ignore_errors=True)
        account = uuid.uuid4().hex[:8]
        logins.home(vendor.id, account).mkdir(mode=0o700, parents=True)
        return account

    def _claim(self, vendor_id: object) -> tuple[Vendor, list[str]]:
        vendor = self.vendors.get(vendor_id) if isinstance(vendor_id, str) else None
        if vendor is None:
            raise AccountError(400, "Hãng AI không hợp lệ.")
        command = [] if vendor.key else self.launcher.find(vendor)
        if command is None:
            raise AccountError(409, f"Máy chủ chưa cài {vendor.label}.")
        with self.lock:
            if self.cache.get((vendor.id, logins.MAIN), (0, {}))[1].get("outdated"):
                raise AccountError(409, f"{vendor.label} trên máy chủ là bản cũ, chưa hỗ trợ đăng nhập từ Bot Hub.")
            if self.busy or self.job and self.job.result is None:
                raise AccountError(409, "Đang kết nối một tài khoản khác. Hãy đợi xong rồi thử lại.")
            self.busy = True
        return vendor, command

    def connect(self, vendor_id: object, done=lambda vendor, phase: None, key: object = None,
                cap: object = None, currency: object = "USD", account: object = None) -> None:
        """`account` is one of the list, or "new". Without it the login the CLI has by itself is made or replaced."""
        vendor, command = self._claim(vendor_id)
        if vendor.key:
            try:
                self._connect_key(vendor, key, self.cap(vendor, cap, currency), currency, account)  # no key without a cap
            except OSError:
                raise AccountError(503, "Máy chủ chưa lưu được khóa.") from None
            finally:
                self.busy = False
            return done(vendor.id, "done")

        place, added = None, False

        def check(vendor):
            nonlocal added
            self._forget(vendor)
            found, order = self.check(vendor, place), self.order(vendor)
            if found["state"] != "on":
                return dict(found, dropped=place not in order)
            if account == "new":
                others = [self.check(vendor, a).get("person") for a in order if a != place]
                if found.get("person") and found["person"] in others:
                    if place == logins.MAIN:  # the others lose their folder in ended()
                        self.launcher.run([*command, *vendor.logout], CHECK)
                        self._forget(vendor)
                    return dict(found, twice=True)
            logins.wake(vendor.id, place)
            if place not in order:
                self._save_order(vendor, [*order, place])
                added = True
            return found

        def ended(job, phase):
            if account == "new" and place != logins.MAIN and not added:
                shutil.rmtree(logins.home(vendor.id, place), ignore_errors=True)
            done(vendor.id, phase)

        try:
            place = self._place(vendor) if account == "new" else self._account(vendor, account)
            job = Job(vendor, command, self.launcher, check, ended, place)
            with self.lock:
                self.job = job
        except OSError:
            raise AccountError(503, f"Máy chủ chưa mở được {vendor.label}.") from None
        finally:
            self.busy = False

    def _first(self, vendor: Vendor) -> bool:
        return self.order(vendor) == [logins.MAIN] and not self.stores[vendor.id].file().exists()

    def _connect_key(self, vendor: Vendor, key: object, cap: float, currency: str, account: object) -> None:
        """The cap is that of the vendor for its only key. Beside others a key gets its own, and the common one stays."""
        order, store = self.order(vendor), self.stores[vendor.id]
        first = self._first(vendor)
        if adding := account == "new" and not first:
            if len(order) >= MOST:
                raise AccountError(409, f"{vendor.label} đã có {MOST} khóa. Hãy gỡ bớt một khóa trước.")
            account = uuid.uuid4().hex[:8]
        else:
            account = logins.MAIN if first else self._account(vendor, account)
        store.save(key, account, tuple(a for a in order if a != account))
        try:
            self._save_cap(vendor, cap, currency, account if adding or len(order) > 1 else None)
            logins.wake(vendor.id, account)
            if adding:  # last: the bots never see a key without its cap
                self._save_order(vendor, [*order, account])
        except (AccountError, OSError):
            if adding:  # nobody would see it or could remove it
                store.file(account).unlink(missing_ok=True)
            raise
        self._forget(vendor)

    def _remove_key(self, vendor: Vendor, account: str) -> None:
        order = self.order(vendor)
        self.stores[vendor.id].file(account).unlink(missing_ok=True)
        if order != (kept := [a for a in order if a != account] or [logins.MAIN]):
            self._save_order(vendor, kept)
        logins.wake(vendor.id, account)
        self._forget(vendor)
        try:
            spend.drop_cap(vendor.id, account)
        except sqlite3.Error:
            raise AccountError(503, "Đã gỡ khóa nhưng máy chủ chưa ghi được sổ chi phí.") from None

    def prefer(self, vendor_id: object, account: object) -> None:
        """Puts one account in front. The bots take the first that has quota left."""
        vendor, _ = self._claim(vendor_id)
        try:
            account = self._account(vendor, account)
            self._save_order(vendor, [account, *(a for a in self.order(vendor) if a != account)])
        finally:
            self.busy = False

    def wake(self, vendor_id: object, account: object) -> None:
        """The bots try this account again at once, for example after its plan was raised."""
        vendor, _ = self._claim(vendor_id)
        try:
            logins.wake(vendor.id, self._account(vendor, account))
        except OSError:
            raise AccountError(503, "Máy chủ chưa lưu được thay đổi.") from None
        finally:
            self.busy = False

    def logout(self, vendor_id: object, account: object = None) -> None:
        vendor, command = self._claim(vendor_id)
        try:
            account = self._account(vendor, account)
            self.job = None  # its last message no longer holds
            if vendor.key:
                return self._remove_key(vendor, account)
            self.launcher.run([*command, *vendor.logout], CHECK, logins.env(vendor.id, account))
            self._forget(vendor)
            if account != logins.MAIN:  # without its folder the login is gone, whatever the CLI said
                shutil.rmtree(logins.home(vendor.id, account))
            elif self.check(vendor)["state"] != "off":
                raise AccountError(503, f"Chưa xác nhận được đã gỡ {vendor.label}. Hãy bấm Kiểm tra lại.")
            logins.wake(vendor.id, account)
            order = self.order(vendor)
            if order != (kept := [a for a in order if a != account] or [logins.MAIN]):
                self._save_order(vendor, kept)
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
