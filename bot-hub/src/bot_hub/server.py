from __future__ import annotations

import json
import logging
import socket
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import auth
from .activity import valid_bot_id, valid_day
from .config import Config, ConfigError, is_loopback, parse_bind
from .hub import Hub

log = logging.getLogger("bot_hub")

STATIC = Path(__file__).parent / "static"
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/static/icon.svg": ("icon.svg", "image/svg+xml"),
}
SECURITY_HEADERS = (
    ("Content-Security-Policy",
     "default-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; object-src 'none'"),
    ("X-Content-Type-Options", "nosniff"),
    ("X-Frame-Options", "DENY"),
    ("Referrer-Policy", "no-referrer"),
    ("Cross-Origin-Opener-Policy", "same-origin"),
    ("Cross-Origin-Resource-Policy", "same-origin"),
    ("Permissions-Policy", "camera=(), microphone=(), geolocation=()"),
    ("Cache-Control", "no-store"),
)
COOKIE = "bothub_session"
MAX_BODY = 4096
MAX_CONNECTIONS = 64
CONNECTION_SECONDS = 30  # for a whole connection, however slowly it sends


class HubServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, config: Config, hub: Hub | None = None) -> None:
        host, _ = parse_bind(f"[{config.host}]:{config.port}")  # refuse even a hand-built Config
        self.password = None
        if config.password_file is not None:
            self.password = auth.load_password(config.password_file)
            if self.password is None:
                raise ConfigError("password file is missing or unreadable; run set-password first")
        elif not is_loopback(host):
            raise ConfigError("a non-loopback bind needs password_file")
        self.address_family = socket.AF_INET6 if ":" in host else socket.AF_INET
        self.hub = hub or Hub(config)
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

    def process_request(self, request, client_address) -> None:
        if len(self.open) >= MAX_CONNECTIONS:
            return self.shutdown_request(request)
        self.open[request] = time.monotonic()
        super().process_request(request, client_address)

    def shutdown_request(self, request) -> None:
        self.open.pop(request, None)
        super().shutdown_request(request)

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

    def _get(self) -> None:
        if not self._host_ok():
            return self._error(421, "Host không được phép.")
        url = urlsplit(self.path)
        if url.path in ASSETS:
            name, content_type = ASSETS[url.path]
            return self._send(200, (STATIC / name).read_bytes(), content_type)
        if not url.path.startswith("/api/"):
            return self._error(404, "Không tìm thấy.")
        if not self._signed_in():
            return self._error(401, "Cần đăng nhập.")
        hub = self.server.hub
        today = hub.today()
        values = parse_qs(url.query).get("day")
        day = valid_day(values[0]) if values else today
        if day is None or day > today:
            return self._error(400, "Ngày không hợp lệ.")
        if url.path == "/api/overview":
            return self._json(200, dict(hub.overview(day), auth=self.server.password is not None))
        bot_id = url.path.removeprefix("/api/bots/")
        if url.path.startswith("/api/bots/") and valid_bot_id(bot_id):
            detail = hub.detail(bot_id, day)
            if detail is not None:
                return self._json(200, detail)
        return self._error(404, "Không tìm thấy.")

    def do_POST(self) -> None:
        try:
            self._post()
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

    def _post(self) -> None:
        # Read the body first so a refusal is not lost to a connection reset.
        body = self._body()
        if not self._host_ok():
            return self._error(421, "Host không được phép.")
        origin = self.headers.get("Origin", "")
        if origin.lower() != f"http://{self.headers.get('Host', '').lower()}":
            return self._error(403, "Origin không được phép.")
        path = urlsplit(self.path).path
        if path not in ("/api/login", "/api/logout"):
            return self._error(405, "Chỉ cho phép đọc.")
        if body is None:
            return self._error(400, "Yêu cầu không hợp lệ.")
        flags = "Path=/; HttpOnly; SameSite=Strict"
        if path == "/api/logout":
            self.server.sessions.drop(self._token())
            return self._json(200, {"ok": True}, [("Set-Cookie", f"{COOKIE}=; {flags}; Max-Age=0")])
        if self.server.password is None:
            return self._json(200, {"ok": True})
        try:
            password = json.loads(body.decode("utf-8"))["password"]
        except (ValueError, KeyError, TypeError, RecursionError):
            password = None
        if not isinstance(password, str):
            return self._error(400, "Yêu cầu không hợp lệ.")
        client = self.client_address[0]
        if not self.server.limit.take(client):
            log.warning("login rate limited")
            return self._error(429, "Thử sai quá nhiều. Đợi 5 phút rồi thử lại.")
        with self.server.hashing:
            matched = auth.verify_password(password, self.server.password)
        if not matched:
            log.warning("login failed")
            return self._error(401, "Sai mật khẩu.")
        self.server.limit.clear(client)
        cookie = f"{COOKIE}={self.server.sessions.create()}; {flags}; Max-Age={auth.SESSION_SECONDS}"
        return self._json(200, {"ok": True}, [("Set-Cookie", cookie)])
