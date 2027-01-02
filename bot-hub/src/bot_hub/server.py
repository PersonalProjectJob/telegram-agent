from __future__ import annotations

import json
import logging
import os
import re
import socket
import sqlite3
import tempfile
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from agentfleet_common import topics
from agentfleet_common.reels_store import MAX_VIDEO_BYTES

from . import admin_ops, auth
from .agent_accounts import AccountError, AgentAccounts
from .ai_gateway import Gateway, Fault, ERRORS
from .activity import valid_bot_id, valid_day
from .community_admin import CommunityAdmin
from .community_logins import CommunityLogins
from .community_activity import activity_bots
from .content_actions import ContentActions, ContentError
from .bot_models import BotModels
from .local_costs import LocalCosts, folders
from .config import Config, ConfigError, is_loopback, parse_bind
from .deals_admin import DealsAdmin
from .hub import Hub
from .reels_admin import ReelsAdmin, ReelStoreError, parse_byte_range

log = logging.getLogger("bot_hub")

STATIC = Path(__file__).parent / "static"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/agents.js": ("agents.js", "text/javascript; charset=utf-8"),
    "/static/models.js": ("models.js", "text/javascript; charset=utf-8"),
    "/static/topics.js": ("topics.js", "text/javascript; charset=utf-8"),
    "/static/reels.js": ("reels.js", "text/javascript; charset=utf-8"),
    "/static/reels.css": ("reels.css", "text/css; charset=utf-8"),
    "/static/logins.js": ("logins.js", "text/javascript; charset=utf-8"),
    "/static/ai.js": ("ai.js", "text/javascript; charset=utf-8"),
    "/static/ai.css": ("ai.css", "text/css; charset=utf-8"),
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/icon.svg": ("icon.svg", "image/svg+xml"),
    "/static/chevron.svg": ("chevron.svg", "image/svg+xml"),
    "/static/check.svg": ("check.svg", "image/svg+xml"),
    # The vendors' own logos, from @lobehub/icons-static-svg 1.107.0 (MIT).
    **{f"/static/vendor-{name}.svg": (f"vendor-{name}.svg", "image/svg+xml")
       for name in ("openai", "claude", "antigravity", "gemini", "deepseek")},
}
SECURITY_HEADERS = (
    ("Content-Security-Policy",
     "default-src 'self'; media-src 'self' blob:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
    ("Cache-Control", "no-store"),
)
COOKIE = "bothub_session"
MAX_BODY = 65536
STREAM_CHUNK = 64 * 1024
MAX_CONNECTIONS = 64
CONNECTION_SECONDS = 30  # for a whole connection, however slowly it sends
SEARCH = {"trends": "nexora-community-trends-now.service", "research": "nexora-community-research.service",
          "images": "nexora-community-images.service"}
REEL_WORK = "nexora-community-reel-work.service"  # writes scripts and makes the videos of approved ones; plans nothing


class HubServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = MAX_CONNECTIONS  # one page load opens more than the default 5

    def __init__(self, config: Config, hub: Hub | None = None) -> None:
        host, _ = parse_bind(f"[{config.host}]:{config.port}")  # refuse even a hand-built Config
        self.password = None
        if config.password_file is not None:
            self.password = auth.load_password(config.password_file)
            if self.password is None:
                raise ConfigError("password file is missing or unreadable; run set-password first")
        elif not is_loopback(host):
            raise ConfigError("a non-loopback bind needs password_file")
        self.passes = auth.Passes()
        self.address_family = socket.AF_INET6 if ":" in host else socket.AF_INET
        self.config = config
        self.started_at = time.monotonic()
        self.hub = hub or Hub(config)
        self.ai = Gateway(config)
        self.agents: AgentAccounts | None = None
        if config.management.enabled:
            if config.demo:  # never the real logins of this machine
                from .ai_demo import agent_accounts
                self.agents = agent_accounts()
            else:
                self.agents = AgentAccounts()
        if not config.demo and not config.ai and folders(config):
            self.ai.local = LocalCosts(folders(config), self.agents.credit if self.agents else None)
        self.content_actions = ContentActions(config.demo)
        self.deals_admin: DealsAdmin | None = None
        self.community_admin: CommunityAdmin | None = None
        self.reels_admin: ReelsAdmin | None = None
        self.audit_log: admin_ops.AuditLog | None = None
        mgmt = config.management
        if mgmt.enabled and mgmt.audit_log_path:
            self.audit_log = admin_ops.AuditLog(mgmt.audit_log_path)
        if mgmt.enabled and mgmt.deals and mgmt.deals.data_dir:
            self.deals_admin = DealsAdmin(mgmt.deals.data_dir, mgmt.deals.rules_dir)
        if mgmt.enabled and mgmt.community and mgmt.community.roster_path:
            self.community_admin = CommunityAdmin(
                roster_path=mgmt.community.roster_path,
                sessions_dir=mgmt.community.sessions_dir,
                events_path=mgmt.community.events_path,
                activity_dir=config.activity_dir,
                bot_id=mgmt.community.bot_id,
                runtime_config_path=mgmt.community.runtime_config_path,
            )
            self.reels_admin = ReelsAdmin(self.community_admin.runtime_config_path.parent, demo=config.demo)
        self.logins: CommunityLogins | None = None
        if self.community_admin and self.community_admin.sessions_dir:
            if config.demo:
                from .ai_demo import community_logins
                self.logins = community_logins(self.community_admin)
            else:
                self.logins = CommunityLogins(self.community_admin, mgmt.community.audit_service)
        self.models: BotModels | None = None
        if self.agents and mgmt.audit_log_path:
            runtime = self.community_admin and mgmt.community.runtime_config_path
            timer = next((bot.unit for bot in config.bots if mgmt.deals and bot.id == mgmt.deals.bot_id), "")
            self.models = BotModels(
                self.agents, mgmt.audit_log_path.with_name("model-previous.json"),
                self.deals_admin.agent_path if self.deals_admin else None,
                runtime.with_name("models.json") if runtime else None,
                lambda: self.community_admin.get_runtime_config()["config"]["agy_model"],
                {"deals": timer.replace(".timer", ".service"), "community": mgmt.community.audit_service if mgmt.community else ""},
                managed=self.ai.managed)
        self.sessions = auth.Sessions()
        self.limit = auth.RateLimit()
        self.hashing = threading.Lock()  # one scrypt at a time
        self.open: dict[socket.socket, float] = {}
        super().__init__((host, config.port), Handler)
        port = self.server_address[1]
        names = {f"[{host}]" if ":" in host else host}
        if is_loopback(host):
            names |= {"127.0.0.1", "localhost", "[::1]"}
        self.allowed_hosts = {f"{name}:{port}" for name in names}
        if port == 80:
            self.allowed_hosts |= names

    def server_close(self):
        super().server_close()
        if self.agents:
            self.agents.close()
        if self.logins:
            self.logins.close()
        if self.models:
            self.models.close()
        self.content_actions.close()

    def process_request(self, request, client_address) -> None:
        if len(self.open) >= MAX_CONNECTIONS:
            return self.shutdown_request(request)
        self.open[request] = time.monotonic()
        super().process_request(request, client_address)

    def shutdown_request(self, request) -> None:
        self.open.pop(request, None)
        super().shutdown_request(request)

    def touch_request(self, request) -> None:
        if request in self.open:
            self.open[request] = time.monotonic()

    def service_actions(self) -> None:  # called about twice a second by serve_forever
        limit = time.monotonic() - CONNECTION_SECONDS
        for request, since in list(self.open.items()):
            if since < limit:
                try:
                    request.shutdown(socket.SHUT_RDWR)  # wakes the thread, which then cleans up
                except OSError:
                    pass

    def handle_error(self, request, client_address) -> None:
        log.warning("connection error")  # never a traceback


class Handler(BaseHTTPRequestHandler):
    server: HubServer
    timeout = 15

    def version_string(self) -> str:
        return "bot-hub"

    def log_message(self, format, *args) -> None:  # request lines are untrusted; do not echo them
        pass

    def _send(self, code: int, body: bytes, content_type: str, extra=()) -> None:
        self.send_response(code)
        for name, value in SECURITY_HEADERS + tuple(extra):
            self.send_header(name, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _send_file(self, path: Path, content_type: str, *, allow_range: bool = False) -> None:
        if path.is_symlink() or not path.is_file():
            return self._error(404, "Không tìm thấy tệp.")
        total = path.stat().st_size
        extra: list[tuple[str, str]] = [("Accept-Ranges", "bytes")] if allow_range else []
        headers = SECURITY_HEADERS
        if allow_range:  # the player of Safari wants HTTP/1.1 answers in parts, and a file it may keep between them
            self.protocol_version = "HTTP/1.1"
            headers = tuple(row for row in headers if row[0] != "Cache-Control") + (("Cache-Control", "private, max-age=600"), ("Connection", "close"))
        start, end = 0, total - 1
        code = 200
        if allow_range and self.headers.get("Range"):
            parsed = parse_byte_range(self.headers.get("Range"), total)
            if parsed == "invalid":
                self.send_response(416)
                for name, value in headers + (("Content-Range", f"bytes */{total}"),):
                    self.send_header(name, value)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if isinstance(parsed, tuple):
                start, end = parsed
                code = 206
                extra.append(("Content-Range", f"bytes {start}-{end}/{total}"))
        length = max(0, end - start + 1) if total > 0 else 0
        self.send_response(code)
        for name, value in headers + tuple(extra):
            self.send_header(name, value)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.end_headers()
        if self.command == "HEAD" or length == 0:
            return
        remaining = length
        with path.open("rb") as handle:
            if start:
                handle.seek(start)
            while remaining > 0:
                chunk = handle.read(min(STREAM_CHUNK, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)
                if self.connection in self.server.open:  # a long file may take its time as long as it moves
                    self.server.open[self.connection] = time.monotonic()

    def _json(self, code: int, payload: object, extra=()) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(code, body, "application/json; charset=utf-8", extra)

    def _error(self, code: int, message: str) -> None:
        self._json(code, {"error": message})

    def send_error(self, code, message=None, explain=None) -> None:
        # Used by the base class for unknown methods and malformed requests.
        self.close_connection = True
        if code == HTTPStatus.NOT_IMPLEMENTED:
            code = HTTPStatus.METHOD_NOT_ALLOWED
        self._error(int(code), "Yêu cầu không hợp lệ.")

    def _host_ok(self) -> bool:
        hosts = self.headers.get_all("Host") or []
        return len(hosts) == 1 and hosts[0].lower() in self.server.allowed_hosts

    def _origin_ok(self) -> bool:
        origin = self.headers.get("Origin", "").lower()
        host = self.headers.get("Host", "").lower()
        return len(self.headers.get_all("Origin",[])) == 1 and origin in (f"http://{host}", f"https://{host}")

    def _token(self) -> str:
        # Other apps on this address share the cookie header, so read only our own part.
        for part in self.headers.get("Cookie", "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE:
                return value
        return ""

    def _signed_in(self) -> bool:
        return self.server.password is None or self.server.sessions.valid(self._token())

    def do_GET(self) -> None:
        try:
            self._get()
        except OSError:
            self.close_connection = True
        except Exception as error:  # noqa: BLE001 - reply without detail
            log.error("request failed: %s", type(error).__name__)
            self._error(500, "Lỗi máy chủ.")

    do_HEAD = do_GET

    def _ai(self, operation, payload):
        write = operation not in ("resources","costs")
        try:
            result = self.server.ai.call(operation,payload)
        except Fault as error:
            if write:
                self._audit("ai:"+operation,"listener",False,str(error.status))
            return self._error(error.status,ERRORS[error.status])
        if write:
            self._audit("ai:"+operation,"listener",True,"revision " + str(result.get("revision","")))
        if operation == "resources" and self.server.community_admin:
            try:
                result = dict(result,dna_count=len(self.server.community_admin.activity_accounts()))
            except (ValueError,OSError):
                pass
        return self._json(200,result)

    def _replaces(self, method: str, path: str, payload: object) -> bool:
        """Whether a request changes, replaces or deletes what is already there. Adding something new does not.

        Neither does running, stopping or trying a bot: an emergency stop must not wait for a password."""
        data = payload if isinstance(payload, dict) else {}
        if path == "/api/community/topics":  # a new draft changes nothing; an approved topic lets the bot write
            return method != "POST" or data.get("state") != "draft"
        if path == "/api/community/login/connect":
            return bool(self.server.logins) and self.server.logins.saved(data.get("accounts"))
        if path == "/api/agents/connect":
            return bool(self.server.agents) and self.server.agents.connected(
                data.get("vendor"), data.get("account"), data.get("cap"), data.get("currency", "USD"))
        if path.startswith("/api/community/reels"):
            return path != "/api/community/reels/draft"
        return method in ("PUT", "DELETE") or path.endswith("/reset") or path in (
            "/api/community/content", "/api/community/login/forget", "/api/agents/logout", "/api/agents/prefer", "/api/agents/cap", "/api/models/save",
            "/api/models/restore", "/api/ai/assignments", "/api/ai/rollback")

    def _reel_accounts(self) -> list[dict]:
        try:
            rows = self.server.community_admin.activity_accounts() if self.server.community_admin else []
        except (OSError, ValueError):
            return []
        return [row for row in rows if row.get("email") and row.get("activation") not in ("pending", "disabled")]

    def _start_reel_work(self) -> None:
        """At once; its timer would do it within five minutes."""
        started, message = self.server.hub.systemd.control(REEL_WORK, "user", "run_now")
        self._audit("community:reel-work", REEL_WORK, started, message)

    def _confirm(self, payload: object) -> None:
        """Takes the admin password once more; changes in this session then pass for CONFIRM_SECONDS."""
        password, client = payload.get("password") if isinstance(payload, dict) else None, self.client_address[0]
        if self.server.password is not None:
            if not isinstance(password, str) or not password:
                return self._error(400, "Cần nhập mật khẩu quản trị.")
            if not self.server.limit.take(client):
                self._audit("admin:confirm", "session", False, "Bị giới hạn tốc độ nhập mật khẩu")
                return self._error(429, "Thử sai quá nhiều. Đợi 5 phút rồi thử lại.")
            with self.server.hashing:
                matched = auth.verify_password(password, self.server.password)
            if not matched:
                self._audit("admin:confirm", "session", False, "Sai mật khẩu")
                return self._error(403, "Mật khẩu quản trị chưa đúng.")
            self.server.limit.clear(client)
            self.server.sessions.confirm(self._token())
            self._audit("admin:confirm", "session", True, "Xác nhận mật khẩu, có hiệu lực 15 phút")
        return self._json(200, {"ok": True, "seconds": auth.CONFIRM_SECONDS})

    def _logins(self, operation: str, payload: object) -> None:
        """Sign personas in to Nexora. Their passwords must not reach the audit log."""
        logins = self.server.logins
        fields = {"connect": {"accounts"}, "forget": {"dna"}}.get(operation)
        if logins is None or fields is None:
            return self._error(404, "Không tìm thấy.")
        if not isinstance(payload, dict) or payload.keys() - fields:
            return self._error(400, "Dữ liệu không hợp lệ.")
        action = "persona:login" if operation == "connect" else "persona:forget_password"
        try:
            if operation == "connect":
                count = logins.connect(payload.get("accounts"), lambda dna, ok, message: self._audit(action, dna, ok, message))
                self._audit(action, "community", True, f"Bắt đầu đăng nhập {count} persona")
            else:
                logins.forget(payload.get("dna"))
                self._audit(action, str(payload["dna"]), True, "Đã xóa mật khẩu Nexora đã lưu")
        except AccountError as error:
            self._audit(action, "community", False, str(error))
            return self._error(error.status, str(error))
        except (OSError, ValueError):
            self._audit(action, "community", False, "Lỗi đọc hoặc ghi dữ liệu")
            return self._error(503, "Máy chủ chưa xử lý được. Hãy thử lại.")
        return self._json(200, {"ok": True})

    def _agents(self, operation: str, payload: object) -> None:
        """Sign the Agent CLIs in and out. Links, codes and passwords must not reach the audit log."""
        agents = self.server.agents
        fields = {"connect": {"vendor", "account", "key", "cap", "currency"}, "logout": {"vendor", "account"},
                  "prefer": {"vendor", "account"}, "wake": {"vendor", "account"}, "cap": {"vendor", "account", "cap", "currency"},
                  "answer": {"job", "text"}, "cancel": {"job"}}.get(operation)
        if fields is None:
            return self._error(404, "Không tìm thấy.")
        if not isinstance(payload, dict) or payload.keys() - fields:
            return self._error(400, "Dữ liệu không hợp lệ.")
        target = payload.get("vendor")
        target = target if isinstance(target, str) and target in agents.vendors else "agent"
        try:
            if operation == "connect":
                agents.connect(payload.get("vendor"), lambda vendor, phase: self._audit(
                    "agent:login", vendor, phase == "done", {"done": "Đã đăng nhập", "cancelled": "Đã hủy"}.get(phase, "Không thành công")), payload.get("key"), payload.get("cap"), payload.get("currency", "USD"),
                    payload.get("account"))
            elif operation == "cap":
                agents.set_cap(payload.get("vendor"), payload.get("cap"), payload.get("currency", "USD"), payload.get("account"))
            elif operation == "logout":
                agents.logout(payload.get("vendor"), payload.get("account"))
            elif operation in ("prefer", "wake"):
                getattr(agents, operation)(payload.get("vendor"), payload.get("account"))
            elif operation == "answer":
                agents.answer(payload.get("job"), payload.get("text"))
            else:
                agents.cancel(payload.get("job"))
        except AccountError as error:
            if operation not in ("answer", "cancel"):
                self._audit("agent:" + operation, target, False, str(error))
            return self._error(error.status, str(error))
        if operation not in ("answer", "cancel"):
            done = {"connect": "Bắt đầu đăng nhập", "logout": "Đã gỡ đăng nhập", "cap": "",
                    "prefer": "Ưu tiên tài khoản khác", "wake": "Dùng lại tài khoản đang nghỉ"}[operation]
            if "cap" in payload:
                done = (done and "Đã lưu khóa, ") + f"Trần {payload['cap']:g} {payload.get('currency', 'USD')} mỗi tháng" + (
                    f" cho khóa {payload['account']}" if operation == "cap" and payload.get("account") else "")
            self._audit("agent:" + operation, target, True, done)
        return self._json(200, {"ok": True})

    def _models(self, operation: str, payload: object) -> None:
        """Choose, restore or try the models of a task."""
        models = self.server.models
        fields = {"save": {"changes"}, "trial": {"task", "refs"}, "restore": {"task"}}.get(operation)
        if models is None or fields is None:
            return self._error(404, "Không tìm thấy.")
        if not isinstance(payload, dict) or payload.keys() != fields:
            return self._error(400, "Dữ liệu không hợp lệ.")
        task = payload["task"] if isinstance(payload.get("task"), str) else ""
        action, target = "model:" + operation, task[:40] or "model"
        try:
            if operation == "trial":
                models.trial(task, payload["refs"], lambda ok, message: self._audit(action, target, ok, message))
            else:
                saved = models.save(payload["changes"]) if operation == "save" else {task: models.restore(task)}
                for name, refs in saved.items():
                    self._audit(action, name, True, " → ".join(" ".join(filter(None, ref.values())) for ref in refs) or "Không dùng model")
        except AccountError as error:
            self._audit(action, target, False, str(error))
            return self._error(error.status, str(error))
        except (OSError, ValueError):
            self._audit(action, target, False, "Lỗi đọc hoặc ghi dữ liệu")
            return self._error(503, "Máy chủ chưa xử lý được. Hãy thử lại.")
        return self._json(200, {"ok": True})

    def _get(self) -> None:
        if not self._host_ok():
            return self._error(421, "Host không được phép.")
        url = urlsplit(self.path)
        if url.path in ASSETS:
            name, content_type = ASSETS[url.path]
            return self._send(200, (STATIC / name).read_bytes(), content_type)
        if not url.path.startswith("/api/"):
            return self._error(404, "Không tìm thấy.")
        watching = url.path.endswith("/video.mp4") and self.server.passes.valid(url.path, (parse_qs(url.query).get("pass") or [""])[0])
        if not self._signed_in() and not watching:
            return self._error(401, "Cần đăng nhập.")
        if url.path in ("/api/ai/resources","/api/ai/costs"):
            if (len(self.headers.get_all("Origin",[])) > 1 or self.headers.get("Origin") and not self._origin_ok()
                    or self.headers.get("Sec-Fetch-Site","none") not in ("same-origin","none")):
                return self._error(403,"Origin không được phép.")
            query = parse_qs(url.query,keep_blank_values=True)
            if any(len(v)!=1 for v in query.values()):
                return self._error(400,ERRORS[400])
            return self._ai(url.path.split("/")[-1],{k:v[0] for k,v in query.items()})
        if url.path == "/api/agents":
            # A read may start the CLIs, so other sites must not be able to cause one.
            if self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
                return self._error(403, "Origin không được phép.")
            if self.server.agents is None:
                return self._error(404, "Quản trị chưa được bật.")
            view = self.server.agents.view(fresh=url.query == "fresh=1")
            return self._json(200, dict(view, managed=sorted(self.server.ai.managed)))
        if url.path == "/api/models":
            if self.headers.get("Sec-Fetch-Site", "none") not in ("same-origin", "none"):
                return self._error(403, "Origin không được phép.")
            if self.server.models is None:
                return self._error(404, "Quản trị chưa được bật.")
            return self._json(200, self.server.models.view(fresh=url.query == "fresh=1"))
        hub = self.server.hub
        today = hub.today()
        params = parse_qs(url.query)
        values = params.get("day")
        day = valid_day(values[0]) if values else today
        if day is None or day > today:
            return self._error(400, "Ngày không hợp lệ.")
        if url.path == "/api/overview":
            community = self.server.community_admin
            if community and params.get("scope") == ["dna"]:
                try:
                    accounts = community.activity_accounts()
                    bots, readable = activity_bots(accounts, community.events_path, day, params.get("persona", [""])[0])
                    self.server.content_actions.decorate(community.events_path, accounts, bots)
                except (OSError, ValueError, RecursionError):
                    bots = []
                if bots:
                    result = hub.summarize(day, bots, readable)
                    return self._json(200, dict(result, scope="dna", auth=self.server.password is not None))
                result = hub.overview(day)
                result["scope_warning"] = "Chưa đọc được danh sách DNA. Đang hiển thị các dịch vụ."
            else:
                result = hub.overview(day)
            return self._json(200, dict(result, scope="services", auth=self.server.password is not None))
        if url.path == "/api/deals/config":
            if self.server.deals_admin is None:
                return self._error(404, "Quản trị Nexora Deals chưa được cấu hình.")
            return self._json(200, dict(self.server.deals_admin.get_config(), managed="deals" in self.server.ai.managed))
        if url.path == "/api/deals/batches":
            if self.server.deals_admin is None:
                return self._error(404, "Quản trị Nexora Deals chưa được cấu hình.")
            return self._json(200, self.server.deals_admin.list_batches())
        if url.path.startswith("/api/deals/batches/"):
            if self.server.deals_admin is None:
                return self._error(404, "Quản trị Nexora Deals chưa được cấu hình.")
            filename = unquote(url.path.removeprefix("/api/deals/batches/"))
            resolved = self.server.deals_admin.resolve_batch_file(filename)
            if resolved is None:
                return self._error(404, "Không tìm thấy file batch.")
            path, content_type = resolved
            data = path.read_bytes()
            return self._send(
                200,
                data,
                content_type,
                [("Content-Disposition", f'attachment; filename="{path.name}"')],
            )
        if url.path == "/api/community/roster":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            try:
                return self._json(200, dict(self.server.community_admin.get_roster(), logins=self.server.logins is not None))
            except ValueError as error:
                return self._error(400, str(error))
        if url.path == "/api/community/login":
            if self.server.logins is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            try:
                return self._json(200, self.server.logins.view())
            except ValueError as error:
                return self._error(400, str(error))
        if url.path == "/api/community/runtime":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            return self._json(200, dict(self.server.community_admin.get_runtime_config(), managed="community" in self.server.ai.managed))
        if url.path == "/api/community/decision":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            return self._json(200, self.server.community_admin.get_decision())
        if url.path == "/api/community/topics":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            try:
                return self._json(200, self.server.community_admin.get_topics())
            except (OSError, sqlite3.Error):
                return self._error(503, "Chưa đọc được sổ chủ đề. Hãy thử lại.")
        found = re.fullmatch(r"/api/community/post-images/([1-9][0-9]{0,8})/([0-9a-f]{20}\.jpg)", url.path)
        if found and self.server.community_admin:
            return self._send_file(topics.image_path(self.server.community_admin.runtime_config_path.parent, int(found[1]), found[2]), "image/jpeg")
        if url.path == "/api/community/reels":
            if self.server.reels_admin is None:
                return self._error(404, "Quản trị Reels chưa được cấu hình.")
            qs = parse_qs(url.query)
            status_f = (qs.get("status") or [""])[0].strip() or None
            dna_f = (qs.get("dna") or [""])[0].strip() or None
            q_f = (qs.get("q") or [""])[0].strip() or None
            raw_limit = (qs.get("limit") or ["50"])[0]
            try:
                limit_n = int(raw_limit)
            except ValueError:
                limit_n = 50
            try:
                data = self.server.reels_admin.list_reels(status=status_f, dna=dna_f, query=q_f, limit=limit_n)
                data["topics"] = self.server.reels_admin.video_topics()
                data["dnas"] = [row["dna"] for row in self._reel_accounts()]
                return self._json(200, data)
            except ReelStoreError as error:
                return self._error(error.status, str(error))
        if url.path == "/api/community/reels/qc-rules":
            if self.server.reels_admin is None:
                return self._error(404, "Quản trị Reels chưa được cấu hình.")
            return self._json(200, self.server.reels_admin.get_qc_rules())
        if url.path.startswith("/api/community/reels/"):
            if self.server.reels_admin is None:
                return self._error(404, "Quản trị Reels chưa được cấu hình.")
            rest = url.path.removeprefix("/api/community/reels/")
            parts = [unquote(p) for p in rest.split("/") if p]
            if len(parts) == 2 and parts[1] == "video.mp4":
                parts[1] = "video"
            try:
                if len(parts) == 1:
                    detail = self.server.reels_admin.get_detail(parts[0])
                    if link := detail.get("video_url"):
                        link += ".mp4"  # some players go by the name
                        detail = dict(detail, watch_url=f"{link}?pass={self.server.passes.make(link)}")
                    return self._json(200, detail)
                if len(parts) == 2 and parts[1] in ("video", "poster", "proof"):
                    resolved = self.server.reels_admin.resolve_media(parts[0], parts[1])
                    if resolved is None:
                        return self._error(404, "Không tìm thấy tệp phương tiện.")
                    path, ctype = resolved
                    if parts[1] == "video":  # the only trace of a player that shows nothing
                        why = parse_qs(url.query).get("after", ["-"])[0]
                        log.info("reel video %s range=%.40r after=%.40r agent=%.160r", parts[0], self.headers.get("Range"), why, self.headers.get("User-Agent"))
                    return self._send_file(path, ctype, allow_range=(parts[1] == "video"))
                if len(parts) == 3 and parts[1] == "error-screenshot":
                    resolved = self.server.reels_admin.resolve_media(parts[0], "error_screenshot", filename=parts[2])
                    if resolved is None:
                        return self._error(404, "Không tìm thấy ảnh lỗi.")
                    path, ctype = resolved
                    return self._send_file(path, ctype)
                return self._error(404, "Không tìm thấy.")
            except ReelStoreError as error:
                return self._error(error.status, str(error))
        if url.path == "/api/community/actions/logs":
            mgmt = hub.config.management
            if not (mgmt.enabled and mgmt.community):
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            qs = parse_qs(url.query)
            kind = (qs.get("kind") or ["dryrun"])[0]
            mapping = {
                "dryrun": mgmt.community.dryrun_service,
                "audit": mgmt.community.audit_service,
            }
            if kind not in mapping:
                return self._error(400, "Loại log không hợp lệ (dryrun|audit).")
            raw_lines = (qs.get("lines") or ["80"])[0]
            try:
                lines_n = int(raw_lines)
            except ValueError:
                lines_n = 80
            ok, entries, unit_name = hub.systemd.logs(mapping[kind], "user", lines_n)
            return self._json(200, {"ok": ok, "kind": kind, "unit": unit_name, "lines": entries})
        if url.path == "/api/schedules":
            mgmt = hub.config.management
            if not mgmt.enabled:
                return self._error(404, "Quản trị lịch chạy chưa được bật.")
            items = []
            for meta in hub.manageable_timers():
                info = hub.systemd.schedule_info(meta["unit"], mgmt.systemd_user_dir)
                items.append({**meta, **info})
            return self._json(200, {"timers": items})
        if url.path == "/api/admin/health":
            if not hub.config.management.enabled:
                return self._error(404, "Quản trị chưa được bật.")
            bind_label = f"{self.server.config.host}:{self.server.server_address[1]}"
            health = admin_ops.host_health(
                self.server.started_at,
                bind_label,
                self.server.password is not None,
                cmd_runner=hub.systemd._cmd,
                disk_path=self.server.config.activity_dir,
            )
            health["controllable_timers"] = len(hub.manageable_timers())
            return self._json(200, health)
        if url.path == "/api/admin/audit":
            if self.server.audit_log is None:
                return self._error(404, "Nhật ký thao tác chưa được bật.")
            raw_limit = (parse_qs(url.query).get("limit") or ["100"])[0]
            try:
                limit = int(raw_limit)
            except ValueError:
                limit = 100
            return self._json(200, {"entries": self.server.audit_log.recent(limit)})
        if url.path.startswith("/api/bots/"):
            rest = url.path.removeprefix("/api/bots/")
            if rest.endswith("/logs"):
                bot_id = rest[: -len("/logs")]
                if not valid_bot_id(bot_id):
                    return self._error(404, "Không tìm thấy.")
                target = hub.bot_target(bot_id)
                if target is None or not target[1]:
                    return self._error(404, "Bot không có systemd unit.")
                raw_lines = (parse_qs(url.query).get("lines") or ["80"])[0]
                try:
                    lines_n = int(raw_lines)
                except ValueError:
                    lines_n = 80
                ok, entries, unit_name = hub.systemd.logs(target[1], target[2], lines_n)
                return self._json(200, {"ok": ok, "unit": unit_name, "lines": entries})
            if valid_bot_id(rest):
                detail = hub.detail(rest, day)
                if detail is not None:
                    return self._json(200, detail)
        return self._error(404, "Không tìm thấy.")

    def do_POST(self) -> None:
        self._dispatch_mutation("POST")

    def do_PUT(self) -> None:
        self._dispatch_mutation("PUT")

    def do_DELETE(self) -> None:
        self._dispatch_mutation("DELETE")

    def _dispatch_mutation(self, method: str) -> None:
        try:
            self._mutate(method)
        except OSError:
            self.close_connection = True
        except Exception as error:  # noqa: BLE001
            log.error("request failed: %s", type(error).__name__)
            self._error(500, "Lỗi máy chủ.")

    def _body(self) -> bytes | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        return self.rfile.read(length) if 0 <= length <= MAX_BODY else None

    def _parse_json(self, body: bytes | None) -> tuple[object | None, bool]:
        if body is None:
            return None, False
        if not body:
            return {}, True
        try:
            return json.loads(body.decode("utf-8")), True
        except (ValueError, UnicodeDecodeError, RecursionError):
            return None, False

    def _audit(self, action: str, target: str, ok: bool, summary: str) -> None:
        if self.server.audit_log is not None:
            self.server.audit_log.record(self.client_address[0], action, target, ok, summary)

    def _upload_reel_video(self, reel_id: str, query: str) -> None:
        if self.server.reels_admin is None:
            return self._error(404, "Quản trị Reels chưa được cấu hình.")
        qs = parse_qs(query)
        raw_rev = (qs.get("revision") or [""])[0]
        try:
            revision = int(raw_rev)
        except ValueError:
            return self._error(400, "Thiếu mã phiên bản (revision) hợp lệ.")
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            return self._error(400, "Content-Length không hợp lệ.")
        if length < 16:
            return self._error(400, "Tệp video quá nhỏ hoặc rỗng.")
        if length > MAX_VIDEO_BYTES:
            return self._error(413, f"Tệp video vượt quá giới hạn {MAX_VIDEO_BYTES // (1024 * 1024)} MB.")

        tmp_dir = self.server.reels_admin.store.root
        fd, tmp_name = tempfile.mkstemp(dir=tmp_dir, prefix=".upload-", suffix=".mp4")
        tmp_path = Path(tmp_name)
        try:
            remaining = length
            with os.fdopen(fd, "wb") as out:
                while remaining > 0:
                    self.server.touch_request(self.connection)
                    chunk = self.rfile.read(min(STREAM_CHUNK, remaining))
                    if not chunk:
                        return self._error(400, "Kết nối bị ngắt trước khi tải xong video.")
                    out.write(chunk)
                    remaining -= len(chunk)
            detail = self.server.reels_admin.attach_uploaded_video(reel_id, revision=revision, video_path=tmp_path)
            if link := detail.get("video_url"):
                link += ".mp4"
                detail = dict(detail, watch_url=f"{link}?pass={self.server.passes.make(link)}")
            self._audit("reel:upload_video", reel_id, True, f"Tải lên video MP4 ({length} bytes, rev {detail['revision']})")
            return self._json(200, detail)
        except ReelStoreError as error:
            self._audit("reel:upload_video", reel_id, False, str(error))
            return self._error(error.status, str(error))
        finally:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _mutate(self, method: str) -> None:
        url = urlsplit(self.path)
        path = url.path
        upload_match = (
            re.fullmatch(r"/api/community/reels/([^/]+)/upload-video", path)
            if method == "POST"
            else None
        )
        if upload_match:
            if not self._host_ok():
                return self._error(421, "Host không được phép.")
            if not self._origin_ok():
                return self._error(403, "Origin không được phép.")
            if not self._signed_in():
                return self._error(401, "Cần đăng nhập.")
            if not self.server.hub.config.management.enabled:
                return self._error(405, "Chỉ cho phép đọc.")
            if self.server.password is not None and not self.server.sessions.confirmed(self._token()):
                return self._error(428, "Cần xác nhận mật khẩu quản trị.")
            return self._upload_reel_video(unquote(upload_match.group(1)), url.query)

        # Read the body first so a refusal is not lost to a connection reset.
        body = self._body()
        if not self._host_ok():
            return self._error(421, "Host không được phép.")
        if not self._origin_ok():
            return self._error(403, "Origin không được phép.")
        flags = "Path=/; HttpOnly; SameSite=Strict"

        if method == "POST" and path == "/api/logout":
            if body is None:
                return self._error(400, "Yêu cầu không hợp lệ.")
            self.server.sessions.drop(self._token())
            self._audit("logout", "session", True, "Đăng xuất")
            return self._json(200, {"ok": True}, [("Set-Cookie", f"{COOKIE}=; {flags}; Max-Age=0")])

        if method == "POST" and path == "/api/login":
            if body is None:
                return self._error(400, "Yêu cầu không hợp lệ.")
            if self.server.password is None:
                return self._json(200, {"ok": True})
            payload, ok = self._parse_json(body)
            password = payload.get("password") if ok and isinstance(payload, dict) else None
            if not isinstance(password, str):
                return self._error(400, "Yêu cầu không hợp lệ.")
            client = self.client_address[0]
            if not self.server.limit.take(client):
                log.warning("login rate limited")
                self._audit("login", "session", False, "Bị giới hạn tốc độ đăng nhập")
                return self._error(429, "Thử sai quá nhiều. Đợi 5 phút rồi thử lại.")
            with self.server.hashing:
                matched = auth.verify_password(password, self.server.password)
            if not matched:
                log.warning("login failed")
                self._audit("login", "session", False, "Sai mật khẩu")
                return self._error(401, "Sai mật khẩu.")
            self.server.limit.clear(client)
            self._audit("login", "session", True, "Đăng nhập thành công")
            cookie = f"{COOKIE}={self.server.sessions.create()}; {flags}; Max-Age={auth.SESSION_SECONDS}"
            return self._json(200, {"ok": True}, [("Set-Cookie", cookie)])

        if not path.startswith("/api/"):
            return self._error(405, "Không hỗ trợ phương thức này.")
        if not self._signed_in():
            return self._error(401, "Cần đăng nhập.")
        mgmt = self.server.hub.config.management
        if not mgmt.enabled:
            return self._error(405, "Chỉ cho phép đọc.")
        payload, ok = self._parse_json(body)
        if not ok:
            return self._error(400, "JSON không hợp lệ.")

        if method == "POST" and path == "/api/admin/confirm":
            return self._confirm(payload)
        if (self.server.password is not None and not self.server.sessions.confirmed(self._token())
                and self._replaces(method, path, payload)):
            return self._error(428, "Cần xác nhận mật khẩu quản trị.")  # the page asks and sends it again

        if method == "POST" and path == "/api/community/content":
            community = self.server.community_admin
            if not community or not community.events_path:
                return self._error(405, "Chưa bật quản trị nội dung Community.")
            try:
                message = self.server.content_actions.submit(community, payload, self.server.hub.today())
            except ContentError as error:
                self._audit("content:rejected", "community", False, str(error))
                return self._error(error.status, str(error))
            except (OSError, ValueError, sqlite3.Error):
                self._audit("content:error", "community", False, "Không thể cập nhật nội dung")
                return self._error(503, "Chưa thể xử lý yêu cầu. Hãy làm mới nhật ký.")
            self._audit("content:" + payload["operation"], payload["bot"] + "/" + payload["slot"], True, message)
            return self._json(200, {"message": message})
        if method == "POST" and path.startswith("/api/community/login/"):
            return self._logins(path.removeprefix("/api/community/login/"), payload)
        if method == "POST" and path.startswith("/api/agents/"):
            return self._agents(path.removeprefix("/api/agents/"), payload)
        if method == "POST" and path.startswith("/api/models/"):
            return self._models(path.removeprefix("/api/models/"), payload)
        if method == "POST" and path in ("/api/ai/assignments","/api/ai/rollback","/api/ai/refresh"):
            if not isinstance(payload,dict):
                return self._error(400,ERRORS[400])
            return self._ai(path.split("/")[-1],payload)
        if (path == "/api/deals/config" and "deals" in self.server.ai.managed
                and isinstance(payload,dict) and "agent" in payload):
            return self._error(403,"Đổi model tại AI & Provider.")
        if path.startswith("/api/community/runtime") and "community" in self.server.ai.managed:
            if path.endswith("/reset") or not isinstance(payload,dict) or "agy_model" in payload:
                return self._error(403,"Đổi model tại AI & Provider.")
            if self.server.community_admin:
                payload["agy_model"] = self.server.community_admin.get_runtime_config()["config"]["agy_model"]
        if method == "POST" and path.startswith("/api/bots/") and path.endswith("/control"):
            bot_id = path.removeprefix("/api/bots/")[: -len("/control")]
            if not valid_bot_id(bot_id):
                return self._error(404, "Không tìm thấy.")
            target = self.server.hub.bot_target(bot_id)
            if target is None:
                return self._error(404, "Không tìm thấy bot.")
            entry, unit_name, scope = target
            if not entry.controllable or scope != "user" or not unit_name or unit_name == "bot-hub.service":
                return self._error(403, "Bot này không được phép điều khiển từ dashboard.")
            action = payload.get("action") if isinstance(payload, dict) else None
            if not isinstance(action, str):
                return self._error(400, "Thiếu trường action.")
            done, message = self.server.hub.systemd.control(unit_name, scope, action)
            self._audit(f"control:{action}", unit_name, done, message)
            return self._json(200 if done else 400, {"ok": done, "message": message})

        if path == "/api/schedules/preview" and method == "POST":
            expr = payload.get("on_calendar") if isinstance(payload, dict) else None
            return self._json(200, self.server.hub.systemd.preview_calendar(expr))

        if path.startswith("/api/schedules/") and method in ("PUT", "POST"):
            rest = path.removeprefix("/api/schedules/")
            allowed = {m["unit"]: m for m in self.server.hub.manageable_timers()}
            if method == "PUT":
                unit = unquote(rest)
                if unit not in allowed:
                    return self._error(403, "Timer này không nằm trong danh sách cho phép chỉnh lịch.")
                if not isinstance(payload, dict):
                    return self._error(400, "Dữ liệu lịch không hợp lệ.")
                try:
                    info = self.server.hub.systemd.save_schedule(
                        unit, mgmt.systemd_user_dir, payload.get("on_calendar"), payload.get("persistent", False)
                    )
                    self._audit("schedule:save", unit, True, f"OnCalendar={info['on_calendar']} persistent={info['persistent']}")
                    return self._json(200, {**allowed[unit], **info})
                except ValueError as error:
                    self._audit("schedule:save", unit, False, str(error))
                    return self._error(400, str(error))
                except RuntimeError as error:
                    self._audit("schedule:save", unit, False, str(error))
                    return self._error(500, str(error))
            if rest.endswith("/reset"):
                unit = unquote(rest[: -len("/reset")])
                if unit not in allowed:
                    return self._error(403, "Timer này không nằm trong danh sách cho phép.")
                try:
                    info = self.server.hub.systemd.reset_schedule(unit, mgmt.systemd_user_dir)
                    self._audit("schedule:reset", unit, True, "Khôi phục lịch mặc định")
                    return self._json(200, {**allowed[unit], **info})
                except RuntimeError as error:
                    self._audit("schedule:reset", unit, False, str(error))
                    return self._error(500, str(error))
            if rest.endswith("/toggle"):
                unit = unquote(rest[: -len("/toggle")])
                if unit not in allowed:
                    return self._error(403, "Timer này không nằm trong danh sách cho phép.")
                enabled = payload.get("enabled") if isinstance(payload, dict) else None
                if not isinstance(enabled, bool):
                    return self._error(400, "enabled phải là boolean.")
                action = "enable" if enabled else "disable"
                done, message = self.server.hub.systemd.control(unit, "user", action)
                self._audit(f"schedule:{action}", unit, done, message)
                info = self.server.hub.systemd.schedule_info(unit, mgmt.systemd_user_dir)
                return self._json(200 if done else 400, {"ok": done, "message": message, "timer": {**allowed[unit], **info}})

        if path == "/api/deals/config" and method == "PUT":
            if self.server.deals_admin is None:
                return self._error(404, "Quản trị Nexora Deals chưa được cấu hình.")
            try:
                result = self.server.deals_admin.save_config(payload)
                self._audit("deals:config", "nexora-deals", True, "Cập nhật cấu hình crawl/policy/agent")
                return self._json(200, result)
            except ValueError as error:
                self._audit("deals:config", "nexora-deals", False, str(error))
                return self._error(400, str(error))
        if path == "/api/deals/config/reset" and method == "POST":
            if self.server.deals_admin is None:
                return self._error(404, "Quản trị Nexora Deals chưa được cấu hình.")
            result = self.server.deals_admin.reset_policy()
            self._audit("deals:config_reset", "nexora-deals", True, "Khôi phục policy mặc định")
            return self._json(200, result)

        if path == "/api/community/personas" and method == "POST":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            try:
                result = self.server.community_admin.add_persona(payload)
                dna = payload.get("dna", "") if isinstance(payload, dict) else ""
                self._audit("persona:add", str(dna), True, "Thêm persona mới")
                return self._json(201, result)
            except ValueError as error:
                self._audit("persona:add", "community", False, str(error))
                return self._error(400, str(error))
        if path.startswith("/api/community/personas/") and method in ("PUT", "DELETE"):
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            dna = unquote(path.removeprefix("/api/community/personas/"))
            if not dna or "/" in dna or "\\" in dna:
                return self._error(400, "Mã DNA không hợp lệ.")
            try:
                if method == "PUT":
                    result = self.server.community_admin.update_persona(dna, payload)
                    self._audit("persona:update", dna, True, "Cập nhật persona")
                    if self.server.logins:
                        self.server.logins.prune()
                    return self._json(200, result)
                result = self.server.community_admin.delete_persona(dna)
                self._audit("persona:delete", dna, True, "Xoá persona")
                if self.server.logins:
                    self.server.logins.prune()
                return self._json(200, result)
            except KeyError as error:
                return self._error(404, str(error))
            except ValueError as error:
                self._audit(f"persona:{method.lower()}", dna, False, str(error))
                return self._error(400, str(error))
        if path == "/api/community/decision" and method == "PUT":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            try:
                result = self.server.community_admin.save_decision(payload)
            except (ValueError, OSError) as error:
                self._audit("community:decision", "decision.md", False, str(error) if isinstance(error, ValueError) else "Lỗi ghi file")
                return self._error(400 if isinstance(error, ValueError) else 503,
                                   str(error) if isinstance(error, ValueError) else "Máy chủ chưa lưu được. Hãy thử lại.")
            self._audit("community:decision", "decision.md", True,
                        f"Agent điều phối {'bật' if result['enabled'] else 'tắt'}, hướng dẫn {len(result['text'])} ký tự")
            return self._json(200, result)
        found = re.fullmatch(r"/api/community/(topics|topic-settings|topic-posts|trends|trend-settings|image-style)(?:/([1-9][0-9]{0,8}))?", path)
        if found:
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            part, key = found[1], int(found[2]) if found[2] else None
            target = part + (f"/{key}" if key else "")
            try:
                done, searches = self.server.community_admin.change_topics(method, part, key, payload)
            except KeyError as error:
                return self._error(404, error.args[0])
            except ValueError as error:
                self._audit("community:topics", target, False, str(error))
                return self._error(400, str(error))
            except (OSError, sqlite3.Error):
                self._audit("community:topics", target, False, "Lỗi ghi sổ chủ đề")
                return self._error(503, "Máy chủ chưa lưu được. Hãy thử lại.")
            self._audit("community:topics", target, True, done)
            result = self.server.community_admin.get_topics()
            for name in searches:  # at once; without this the hourly check would do it
                started, message = self.server.hub.systemd.control(SEARCH[name], "user", "run_now")
                self._audit("community:" + name, SEARCH[name], started, message)
                if name == "trends" and started:  # the search itself may need a moment to say so
                    result["trending"]["running"] = True
            return self._json(200, result)
        if path == "/api/community/reels/qc-rules" and method == "PUT":
            if self.server.reels_admin is None:
                return self._error(404, "Quản trị Reels chưa được cấu hình.")
            try:
                result = self.server.reels_admin.save_qc_rules(payload)
                self._audit("reel:qc_rules", "reel-qc.md", True, f"Lưu tiêu chuẩn tạo Reel ({len(result['text'])} ký tự)")
                return self._json(200, result)
            except (ValueError, OSError) as error:
                self._audit("reel:qc_rules", "reel-qc.md", False, str(error) if isinstance(error, ValueError) else "Lỗi ghi file")
                return self._error(400 if isinstance(error, ValueError) else 503,
                                   str(error) if isinstance(error, ValueError) else "Máy chủ chưa lưu được. Hãy thử lại.")
        if path == "/api/community/reels/draft" and method == "POST" and self.server.reels_admin is not None:
            try:
                made = self.server.reels_admin.draft(payload, self._reel_accounts())
            except ReelStoreError as error:
                return self._error(error.status, str(error))
            self._audit("reel:draft", made["id"], True, "Yêu cầu viết kịch bản Reel")
            self._start_reel_work()
            return self._json(200, {"id": made["id"]})
        if path.startswith("/api/community/reels/"):
            if self.server.reels_admin is None:
                return self._error(404, "Quản trị Reels chưa được cấu hình.")
            rest = path.removeprefix("/api/community/reels/")
            parts = [unquote(p) for p in rest.split("/") if p]
            if not parts:
                return self._error(404, "Không tìm thấy.")
            reel_id = parts[0]
            try:
                if method == "DELETE" and len(parts) == 1:
                    result = self.server.reels_admin.delete_reel(reel_id, payload)
                    self._audit("reel:delete", reel_id, True, "Xoá bản nháp Reel")
                    return self._json(200, result)
                if method == "POST" and len(parts) == 2:
                    action = parts[1]
                    if action == "approve":
                        result = self.server.reels_admin.approve(reel_id, payload)
                        self._audit("reel:approve", reel_id, True, f"Duyệt Reel (rev {result['revision']})")
                        return self._json(200, result)
                    if action == "script":
                        result = self.server.reels_admin.approve_script(reel_id, payload)
                        self._audit("reel:script", reel_id, True, f"Duyệt kịch bản, cho tạo clip (rev {result['revision']})")
                        self._start_reel_work()
                        return self._json(200, result)
                    if action == "revise":
                        result = self.server.reels_admin.revise(reel_id, payload)
                        self._audit("reel:revise", reel_id, True, "Yêu cầu viết lại kịch bản")
                        self._start_reel_work()
                        return self._json(200, result)
                    if action == "reject":
                        result = self.server.reels_admin.reject(reel_id, payload)
                        self._audit("reel:reject", reel_id, True, "Từ chối Reel")
                        return self._json(200, result)
                    if action in ("cancel", "cancel-approval"):
                        result = self.server.reels_admin.cancel_approval(reel_id, payload)
                        self._audit("reel:cancel", reel_id, True, "Huỷ duyệt Reel")
                        return self._json(200, result)
                    if action == "retry":
                        result = self.server.reels_admin.retry(reel_id, payload)
                        self._audit("reel:retry", reel_id, True, "Đưa Reel vào hàng chờ thử lại")
                        if result["status"] in ("queued", "ready"):
                            self._start_reel_work()
                        return self._json(200, result)
                    if action == "reconcile":
                        result = self.server.reels_admin.reconcile(reel_id, payload)
                        self._audit("reel:reconcile", reel_id, True, f"Đối chiếu Reel -> {result['status']}")
                        return self._json(200, result)
                return self._error(405, "Không hỗ trợ đường dẫn hoặc phương thức này.")
            except ReelStoreError as error:
                self._audit("reel:action", reel_id, False, str(error))
                return self._error(error.status, str(error))
        if path == "/api/community/runtime" and method == "PUT":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            try:
                result = self.server.community_admin.save_runtime_config(payload)
                self._audit("community:runtime", "runtime-config.json", True, "Cập nhật tham số hoạt động")
                return self._json(200, result)
            except ValueError as error:
                self._audit("community:runtime", "runtime-config.json", False, str(error))
                return self._error(400, str(error))
        if path == "/api/community/runtime/reset" and method == "POST":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            result = self.server.community_admin.reset_runtime_config()
            self._audit("community:runtime_reset", "runtime-config.json", True, "Khôi phục mặc định tham số hoạt động")
            return self._json(200, result)
        if path == "/api/community/actions" and method == "POST":
            if not mgmt.community:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            action = payload.get("action") if isinstance(payload, dict) else None
            mapping = {
                "dry_run": mgmt.community.dryrun_service,
                "audit": mgmt.community.audit_service,
                "trends": SEARCH["trends"],
            }
            if action not in mapping:
                return self._error(400, "Hành động không hợp lệ (dry_run|audit|trends).")
            unit_name = mapping[action]
            done, message = self.server.hub.systemd.control(unit_name, "user", "run_now")
            self._audit(f"community:{action}", unit_name, done, message)
            return self._json(200 if done else 400, {"ok": done, "unit": unit_name, "message": message})
        if path == "/api/community/sync-activity" and method == "POST":
            if self.server.community_admin is None:
                return self._error(404, "Quản trị Nexora Community chưa được cấu hình.")
            try:
                result = self.server.community_admin.sync_activity(days=14)
                self._audit("community:sync_activity", "nexora-community", True, f"Đồng bộ {result['personas']} persona")
                return self._json(200, {"ok": True, **result})
            except ValueError as error:
                return self._error(400, str(error))

        if path == "/api/admin/password" and method == "POST":
            if self.server.config.password_file is None:
                return self._error(400, "Chưa cấu hình password_file nên không thể đổi mật khẩu.")
            if not isinstance(payload, dict):
                return self._error(400, "Dữ liệu không hợp lệ.")
            current_pw = payload.get("current_password")
            new_pw = payload.get("new_password")
            if not isinstance(current_pw, str) or not isinstance(new_pw, str):
                return self._error(400, "Thiếu mật khẩu hiện tại hoặc mật khẩu mới.")
            if len(new_pw) < auth.MIN_LENGTH:
                return self._error(400, f"Mật khẩu mới cần ít nhất {auth.MIN_LENGTH} ký tự.")
            if len(new_pw) > 200:
                return self._error(400, "Mật khẩu mới tối đa 200 ký tự.")
            client = self.client_address[0]
            if not self.server.limit.take(client):
                self._audit("admin:password", "password", False, "Bị giới hạn tốc độ đổi mật khẩu")
                return self._error(429, "Thử sai quá nhiều. Đợi 5 phút rồi thử lại.")
            with self.server.hashing:
                if self.server.password is not None and not auth.verify_password(current_pw, self.server.password):
                    self._audit("admin:password", "password", False, "Mật khẩu hiện tại không đúng")
                    return self._error(401, "Mật khẩu hiện tại không đúng.")
                try:
                    auth.write_password(self.server.config.password_file, new_pw)
                except OSError:
                    self._audit("admin:password", "password", False, "Lỗi ghi file mật khẩu")
                    return self._error(500, "Không ghi được file mật khẩu.")
                self.server.password = auth.load_password(self.server.config.password_file)
            self.server.limit.clear(client)
            new_token = self.server.sessions.reset_with_new()
            self.server.passes = auth.Passes()
            self._audit("admin:password", "password", True, "Đổi mật khẩu thành công (đã làm mới session)")
            cookie = f"{COOKIE}={new_token}; {flags}; Max-Age={auth.SESSION_SECONDS}"
            return self._json(200, {"ok": True, "message": "Đã đổi mật khẩu và đăng xuất các phiên cũ."}, [("Set-Cookie", cookie)])

        if path == "/api/admin/emergency-pause" and method == "POST":
            result = admin_ops.emergency_pause_all(self.server.hub)
            self._audit("admin:emergency_pause", "all-user-bots", result["ok"], result["summary"])
            return self._json(200 if result["ok"] else 207, result)

        return self._error(405, "Không hỗ trợ đường dẫn hoặc phương thức này.")
