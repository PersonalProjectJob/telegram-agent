"""Which model does which task of the bots, on the Hub's own machine.

The bots read the choice themselves at the start of a run: Deals from agent.json, Community from models.json. The Hub
only writes these files. A trial starts the bot's own `try-model`, so it takes the same path as a real call.
"""
from __future__ import annotations

import http.client
import json
import re
import shlex
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agentfleet_common import spend

from .agent_accounts import AccountError, AgentAccounts
from .deals_admin import _atomic_write_json, _read_json
from .systemd import parse_show, run_systemctl

LIMIT = 100  # seconds for one trial
CACHE = 600  # seconds a model list is kept
MODEL = re.compile(r"[A-Za-z0-9._:/-]{1,80}")
EFFORT = re.compile(r"[a-z]{0,10}")
LEVELS = ["low", "medium", "high", "xhigh", "max"]
FIXED = re.compile(r"-(?:low|medium|high|xhigh|max)$")  # an agy id that carries its level; agy refuses a second one
TASKS = {
    "deals.research": ("Tìm Grand Opening", "Nexora Deals", ("codex", "claude", "agy", "deepseek", "gemini"),
                       "Model tìm trang web về cửa hàng sắp khai trương tại Mỹ và trích dẫn nguồn. Bot tự mở lại từng trang "
                       "để kiểm tra. Model chính lỗi hoặc hết hạn mức thì chuyển sang dự phòng."),
    "community.plan": ("Điều phối", "Nexora Community", ("codex", "claude", "agy", "deepseek", "gemini"),
                       "Đọc hướng dẫn điều phối và chọn DNA nào làm gì, với bài nào, theo góc nhìn nào. Chỉ chạy khi đã bật Agent "
                       "điều phối trong Cài đặt hoạt động của Community. Chưa chọn thì dùng model của Soạn nội dung."),
    "community.draft": ("Soạn nội dung", "Nexora Community", ("codex", "claude", "agy", "deepseek", "gemini"),
                        "Viết bình luận, câu trả lời và bài chia sẻ theo từng persona. Nội dung luồng được gửi tới hãng bạn chọn."),
    "community.review": ("Duyệt nội dung", "Nexora Community", ("codex", "claude", "agy", "deepseek", "gemini"),
                         "Kiểm tra bản nháp trước khi đăng. Bản nháp chưa được duyệt thì không đăng."),
    "community.similarity": ("Kiểm tra trùng ý", "Nexora Community", ("codex", "claude", "agy", "deepseek", "gemini"),
                             "So các bản nháp với nhau và với luồng để tìm ý trùng."),
    "community.trends": ("Tìm xu hướng và nguồn", "Nexora Community", ("agy", "deepseek", "gemini"),
                         "Tìm trên web các xu hướng để gợi ý chủ đề, và nguồn cho chủ đề OWNER thêm. Chưa chọn thì dùng model của Soạn nội dung nếu model đó tìm được web. Antigravity dùng hạn mức gói và chỉ tìm kiếm, nên bot tự mở trang nguồn để đối chiếu."),
    "community.reel": ("Kịch bản Reel", "Nexora Community", ("codex", "claude", "agy", "deepseek", "gemini"),
                       "Viết kịch bản, caption, phụ đề và mô tả cảnh cho Reel. Chưa chọn thì dùng model của Soạn nội dung."),
    "community.video": ("Tạo video Reel", "Nexora Community", ("gemini",),
                        "Dựng video từ kịch bản, khoảng $0,07 mỗi giây, tính vào trần chi phí tháng của khóa Gemini. Chỉ hiện model đã có giá "
                        "để giữ được trần. Không có chạy thử vì mỗi lần thử là một video trả tiền."),
}
# These draw instead of answering: their own list, one choice, no trial.
MEDIA = {"community.video": ["gemini-omni-1.2-flash"]}
# DeepSeek searches the web with this model alone; the others answer HTTP 400.
ONLY = {task: {"deepseek": ["deepseek-flash"]} for task in ("deals.research", "community.trends")}
# Claude Code has no list command. Its aliases always mean the newest model.
CLAUDE = [dict(id="opus", efforts=LEVELS), dict(id="sonnet", efforts=LEVELS), dict(id="haiku", efforts=[]),
          dict(id="fable", efforts=LEVELS)]
REASONS = {"cap": "Đã chạm trần chi phí tháng của khóa này", "quota": "Hết hạn mức", "auth": "Chưa đăng nhập hoặc phiên đã hết hạn", "timeout": "Quá thời gian chờ", "busy": "Hãng đang quá tải, thử lại sau",
           "not_installed": "Máy chủ chưa cài CLI của hãng này", "bad_answer": "Trả lời sai định dạng",
           "cli_failure": "Hãng từ chối hoặc CLI bị lỗi"}
FAILED = "Chưa chạy thử được. Hãy thử lại."


def codex_models(output: str) -> list[dict]:
    rows = json.loads(output[output.index("{"):output.rindex("}") + 1])["models"]
    return [dict(id=row["slug"], efforts=[level["effort"] for level in row.get("supported_reasoning_levels", [])
                                          if EFFORT.fullmatch(level["effort"])])
            for row in rows if row.get("visibility") == "list" and MODEL.fullmatch(row["slug"])]


def agy_models(output: str) -> list[dict]:
    names = re.findall(r"(?m)^[\s*>-]*((?:gemini|claude|gpt)-[a-z0-9.-]*[a-z0-9])(?=\s|$)", output)
    return [dict(id=name, efforts=[] if FIXED.search(name) else LEVELS) for name in dict.fromkeys(names)]


def level_of(vendor: str, model: str, effort: str) -> str:
    return "" if vendor == "agy" and FIXED.search(model) else effort


def deepseek_models(key: str) -> list[dict]:
    connection = http.client.HTTPSConnection("api.deepseek.com", timeout=8)
    try:
        connection.request("GET", "/models", headers={"Authorization": "Bearer " + key, "Accept": "application/json"})
        response = connection.getresponse()
        rows = json.loads(response.read(65536))["data"] if response.status == 200 else []
        return [dict(id=row["id"], efforts=[]) for row in rows if MODEL.fullmatch(row["id"])]
    finally:
        connection.close()


def gemini_models(data: dict) -> list[dict]:
    """The text models among those of a Google AI Studio key. Every one that thinks takes these three levels."""
    rows = [(row["name"].removeprefix("models/"), row) for row in data["models"]]
    return [dict(id=name, efforts=LEVELS[:3] if row.get("thinking") else []) for name, row in rows
            if name.startswith("gemini-") and spend.rates(name, time.time()) and MODEL.fullmatch(name) and "generateContent" in row.get("supportedGenerationMethods", [])
            and not re.search(r"image|tts|audio|live|embedding|robotics|computer|omni", name)]


def unit_command(unit: str) -> tuple[list[str], dict]:
    """`python -m module` and the environment of a bot, as its unit has them."""
    props = parse_show(run_systemctl(["systemctl", "--user", "show", unit, "-p", "Environment", "-p", "ExecStart"]) or "")
    found = re.search(r"argv\[\]=(\S+ -m \w+) ", props.get("ExecStart", ""))
    if not found:
        raise AccountError(503, "Máy chủ chưa cài bot này.")
    env = dict(item.split("=", 1) for item in shlex.split(props.get("Environment", "")) if "=" in item)
    return shlex.split(found[1]), {"PATH": "/usr/local/bin:/usr/bin:/bin", **env}  # not the PATH of the Hub


class BotModels:
    def __init__(self, accounts: AgentAccounts, previous: Path, deals: Path | None, community: Path | None,
                 default_model=lambda: "", units: dict | None = None, managed=frozenset(), command=unit_command,
                 deepseek=deepseek_models) -> None:
        self.accounts, self.previous, self.default_model = accounts, previous, default_model
        self.units, self.command, self.deepseek = units or {}, command, deepseek
        self.files = {name: path for name, path in (("deals", deals), ("community", community))
                      if path and name not in managed}
        self.lock = threading.Lock()  # guards the files and the two dicts below
        self.lists: dict[str, tuple[float, str, list]] = {}
        self.trials: dict[tuple, dict] = {}
        self.pool = ThreadPoolExecutor(2)
        self.running: dict[str, subprocess.Popen] = {}
        self.closed = False

    # The choices

    def _task(self, task: object) -> tuple[str, str]:
        service, _, name = task.partition(".") if isinstance(task, str) and task in TASKS else ("", "", "")
        if service not in self.files:
            raise AccountError(404, "Không tìm thấy tác vụ này.")
        return service, name

    def _refs(self, task: str, raw: object) -> list[dict]:
        if not isinstance(raw, list) or len(raw) > 2:
            raise AccountError(400, "Mỗi tác vụ có một model chính và tối đa một dự phòng.")
        refs = []
        for item in raw:
            if (not isinstance(item, dict) or item.keys() - {"vendor", "model", "effort"} or item.get("vendor") not in TASKS[task][2]
                    or not isinstance(item.get("model"), str) or not MODEL.fullmatch(item["model"])
                    or not isinstance(item.get("effort", ""), str) or not EFFORT.fullmatch(item.get("effort", ""))):
                raise AccountError(400, "Hãng, model hoặc mức suy luận không hợp lệ.")
            if task in MEDIA:
                if item["model"] not in MEDIA[task] or item["model"] not in spend.MEDIA:
                    raise AccountError(400, f"{item['model']} không tạo được video hoặc chưa có giá.")
                refs.append(dict(vendor=item["vendor"], model=item["model"], effort=""))
                continue
            if item["model"] not in ONLY.get(task, {}).get(item["vendor"], [item["model"]]):
                raise AccountError(400, f"{item['model']} không tìm được web nên không dùng được cho tác vụ này.")
            if item["vendor"] in spend.VENDORS and not spend.rates(item["model"], time.time()):
                raise AccountError(400, f"Chưa có giá của {item['model']} nên không giữ được trần chi phí. Hãy chọn model khác.")
            refs.append(dict(vendor=item["vendor"], model=item["model"],
                             effort=level_of(item["vendor"], item["model"], item.get("effort", ""))))
        if task in MEDIA and len(refs) > 1:
            raise AccountError(400, "Tác vụ này chỉ có một model.")
        if len(refs) == 2 and refs[0] == refs[1]:
            raise AccountError(400, "Model dự phòng trùng model chính.")
        return refs

    def _saved(self, task: str) -> list[dict]:
        service, name = task.split(".")
        raw = _read_json(self.files[service], {})
        rows = (raw.get("vendors") if service == "deals" else raw.get(name)) if isinstance(raw, dict) else None
        rows = [dict(vendor=row["vendor"], model=str(row.get("model") or ""),
                     effort=level_of(row["vendor"], str(row.get("model") or ""), str(row.get("effort") or "")))
                for row in rows if isinstance(row, dict) and row.get("vendor") in TASKS[task][2]] if isinstance(rows, list) else []
        if not rows and task in MEDIA:
            return [dict(vendor=TASKS[task][2][0], model=MEDIA[task][0], effort="")]
        if not rows and name in ("plan", "reel"):
            return self._saved("community.draft")
        if not rows and name == "trends":
            return [row for row in self._saved("community.draft") if row["vendor"] in TASKS[task][2]
                    and row["model"] in ONLY[task].get(row["vendor"], [row["model"]])]
        if not rows and service == "community":
            return [dict(vendor="agy", model=self.default_model(), effort="")]
        return rows

    def _write(self, task: str, refs: list[dict]) -> None:
        service, name = task.split(".")
        raw = _read_json(self.files[service], {})
        raw = raw if isinstance(raw, dict) else {}
        raw["vendors" if service == "deals" else name] = refs
        _atomic_write_json(self.files[service], raw)

    def save(self, changes: object) -> dict[str, list[dict]]:
        """Saves one or more tasks. Nothing is written when one of them is refused."""
        if not isinstance(changes, dict) or not changes:
            raise AccountError(400, "Chưa có thay đổi để lưu.")
        wanted = {}
        for task, raw in changes.items():
            service, _ = self._task(task)
            try:
                wanted[task] = self._refs(task, raw)
                if not wanted[task] and service == "community":
                    raise AccountError(400, "Tác vụ này cần một model chính.")
            except AccountError as error:
                raise AccountError(error.status, f"{TASKS[task][0]}: {error}") from None
        with self.lock:
            old = {task: self._saved(task) for task in wanted}
            changed = {task: refs for task, refs in old.items() if refs != wanted[task]}
            if changed:
                kept = _read_json(self.previous, {})
                _atomic_write_json(self.previous, {**(kept if isinstance(kept, dict) else {}), **changed})
            for task in sorted(wanted, key=("community.plan", "community.trends", "community.reel").__contains__):  # last: without their own choice they follow the draft
                if wanted[task] != self._saved(task):
                    self._write(task, wanted[task])
        return wanted

    def restore(self, task: object) -> list[dict]:
        """Back to the choice before the last save. Doing it twice returns to where it was."""
        self._task(task)
        kept = _read_json(self.previous, {})
        if not isinstance(kept, dict) or task not in kept:
            raise AccountError(409, "Chưa có lần lưu trước.")
        return self.save({task: kept[task]})[task]

    # What can be chosen

    def _list(self, vendor: str) -> list[dict]:
        if vendor == "claude":
            return CLAUDE
        if vendor == "deepseek":
            return self._by_key(vendor, self.deepseek)
        if vendor == "gemini":
            return self._by_key(vendor, lambda key: gemini_models(self.accounts.stores["gemini"].ask(key)[1]))
        command = self.accounts.launcher.find(self.accounts.vendors[vendor])
        if not command:
            return []
        code, output = self.accounts.launcher.run([*command, *(("debug", "models") if vendor == "codex" else ("models",))], 20, self.accounts.signed_in(vendor))
        return [] if code else (codex_models if vendor == "codex" else agy_models)(output)

    def _by_key(self, vendor: str, ask) -> list[dict]:
        """From the first API key that answers."""
        store = self.accounts.stores[vendor]
        for account in self.accounts.order(self.accounts.vendors[vendor]):
            try:
                if (key := store.read(account)) and (found := ask(key)):
                    return found
            except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
                pass  # the next one
        return []

    def _models(self, vendor: str, account: str, fresh: bool) -> list[dict]:
        """`account` tells one sign-in from the next: another account may offer other models."""
        with self.lock:
            at, seen, found = self.lists.get(vendor, (0, "", []))
        if not fresh and found and seen == account and time.monotonic() - at < CACHE:
            return found
        try:
            found = self._list(vendor)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, http.client.HTTPException, subprocess.SubprocessError):
            found = []
        with self.lock:
            self.lists[vendor] = (time.monotonic(), account, found)
        return found

    def view(self, fresh: bool = False) -> dict:
        accounts = [row for row in self.accounts.view(fresh)["vendors"] if self.files]
        with ThreadPoolExecutor(5) as pool:
            lists = list(pool.map(lambda row: self._models(row["id"], f"{row['state']} {row['account']}", fresh)
                                  if row["state"] != "missing" else [], accounts))
        with self.lock:
            kept = _read_json(self.previous, {})
            tasks = [dict(id=task, title=title, bot=bot, note=note, vendors=vendors, only=ONLY.get(task, {}), media=MEDIA.get(task), refs=self._saved(task),
                          optional=task.startswith("deals"), previous=isinstance(kept, dict) and task in kept)
                     for task, (title, bot, vendors, note) in TASKS.items() if task.split(".")[0] in self.files]
            trials = [dict(state, service=key[0], vendor=key[1], model=key[2], effort=key[3]) for key, state in self.trials.items()]
        return dict(tasks=tasks, trials=trials, vendors=[dict(id=row["id"], label=row["label"], state=row["state"], models=models)
                                                         for row, models in zip(accounts, lists)])

    # Trials

    def trial(self, task: object, raw: object, done=lambda ok, message: None) -> None:
        service, _ = self._task(task)
        if task in MEDIA:
            raise AccountError(400, "Tác vụ này không có chạy thử vì mỗi lần thử là một video trả tiền.")
        refs = self._refs(task, raw)
        if not refs:
            raise AccountError(400, "Chọn model trước khi chạy thử.")
        command = self.command(self.units.get(service, ""))
        for ref in refs:
            key = (service, ref["vendor"], ref["model"], ref["effort"])
            with self.lock:
                if self.trials.get(key, {}).get("phase") == "running":
                    continue
                self.trials[key] = dict(phase="running", message="", at=time.time())
            self.pool.submit(self._run, key, ref, command, done)

    def _run(self, key: tuple, ref: dict, command: tuple, done) -> None:
        ok, message, begun = False, FAILED, time.monotonic()
        try:
            ok, message = self._try(ref, *command)
        except Exception:  # noqa: BLE001 - the page must learn that it ended
            pass
        if ok:
            message = f"Trả lời đúng sau {time.monotonic() - begun:.0f} giây"
        with self.lock:
            self.trials[key] = dict(phase="ok" if ok else "failed", message=message, at=time.time())
        done(ok, " ".join(filter(None, key[1:])) + " · " + message)

    def _try(self, ref: dict, argv: list[str], env: dict) -> tuple[bool, str]:
        unit = "bothub-model-" + uuid.uuid4().hex
        launcher = self.accounts.launcher
        with self.lock:
            if self.closed:
                return False, FAILED
            process = self.running[unit] = launcher.start([*argv, "try-model"], env, LIMIT, unit)
        try:
            output, _ = process.communicate(json.dumps(ref).encode(), timeout=LIMIT)
        except subprocess.TimeoutExpired:
            launcher.kill(process, unit)
            return False, REASONS["timeout"]
        finally:
            with self.lock:
                self.running.pop(unit, None)
            for pipe in (process.stdin, process.stdout):
                pipe.close()
        for line in reversed(output.decode("utf-8", "replace").splitlines()):
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict) and isinstance(row.get("ok"), bool):
                reason = str(row.get("reason") or "")
                return row["ok"], REASONS.get(reason, reason[:200] or FAILED)
        return False, FAILED

    def close(self) -> None:
        with self.lock:
            self.closed, running = True, list(self.running.items())
        self.pool.shutdown(wait=False, cancel_futures=True)
        for unit, process in running:
            self.accounts.launcher.kill(process, unit)
