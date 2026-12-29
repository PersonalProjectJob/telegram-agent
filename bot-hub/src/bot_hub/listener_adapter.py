"""Install inside Listener. No access to a Listener DB, CLI login or browser session."""
from copy import deepcopy
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import ssl
import time

from .ai_authority import Authority, Fault, Grant, ID, identifier, reference, require


def project(providers):
    options = {}
    for provider in providers:
        for account in provider["accounts"]:
            for model in account["models"]:
                ref = reference(provider["id"], account["id"], model["id"])
                options[ref] = dict(id=ref, vendor=account["vendor"], account=account["id"],
                                    provider=provider["id"], model=model["id"],
                                    connected=account["connected"], rates=model["rates"])
    return providers, options


def quota(value):
    money = value.get("money") or {}
    return dict(windows=[{k:w.get(k) for k in ("group","label","minutes","used","resets","left")}
                         for w in value.get("windows", [])],
                money={k:money.get(k) for k in ("kind","amount","currency")} if money else None,
                state=value.get("state","unknown"))


class ListenerSource:
    """status() supplies admin._public_helper_status; prices() supplies settings.catalog()."""
    def __init__(self, status, vendors, prices, bindings, modules=None):
        if modules is None:
            from tg_triage import microbig_models, pricing_catalog, vendor_quota
            modules = microbig_models, pricing_catalog, vendor_quota
        self.models, self.pricing, self.quotas = modules
        self.status, self.vendors, self.prices, self.bindings = status, vendors, prices, bindings

    def snapshot(self):
        helper = self.status()
        accounts = helper.get("codex_accounts") or {}
        times = helper.get("quota_read") or {}
        pool, _ = self.models.catalog()
        require(pool, 503)
        catalog, now = self.prices(), time.time()
        # Catalog entries outside enrolled providers must not affect this projection.
        enrolled = {name for (name, _), cli in self.bindings.items()
                    if cli in ("agy", "codex", "claude")}
        groups = {}
        for name in pool:
            provider, sep, model = name.partition(":")
            if not sep:
                provider, model = "codex", name
            if provider not in enrolled or not ID.fullmatch(model):
                continue
            card = catalog.at(self.pricing.normalize_model(model, provider), now)
            groups.setdefault(provider, []).append(dict(id=model, rates=None if not card else
                [card.input_per_1m, card.cache_hit_per_1m, card.output_per_1m]))
        providers = []
        for vendor in [dict(name="codex", connected=True), *self.vendors()["vendors"]]:
            if vendor["name"] not in enrolled:
                continue
            name = identifier(vendor["name"])
            codex = name == "codex"
            items = accounts.get("accounts",[]) if codex else [
                dict(alias=name, quota=helper.get("vendor_quota",{}).get(name))]
            rows = []
            for item in items:
                cli = self.bindings.get((name, item["alias"]))
                if cli not in ("codex","claude","agy"):
                    continue  # only explicitly attested CLI identities are exported
                alias = identifier(item["alias"])
                q = quota(item.get("quota") or {})
                active = not codex or alias == accounts.get("active") and item["check"] == "verified"
                rows.append(dict(id=alias, vendor=cli, models=groups.get(name,[]),
                                 connected=bool(vendor["connected"] and active and q["state"] != "login"),
                                 read_at=times.get("codex" if codex else "vendors"), **q))
            if rows:
                providers.append(dict(id=name,accounts=rows))
        return project(providers)

    def refresh(self):
        self.quotas.read_again()

    def price(self, row):
        missing = dict(cost_usd=None, price_version=None, billing_mode="oauth_equivalent")
        if not row["model"] or None in (row["input"],row["output"],row["cache"]):
            return missing
        catalog = self.prices()
        model = self.pricing.normalize_model(row["model"], row["provider"])
        card = catalog.at(model, row["ts"])
        if not card or card.reasoning_added_to_output and row["reasoning"] is None:
            return missing
        price = self.pricing.estimate_cost(row["provider"],row["model"],row["input"],row["output"],
                    cache_hit=row["cache"],reasoning_tokens=row["reasoning"],ts=row["ts"],auth="login",catalog=catalog)
        start = next((at for at, c in reversed(catalog.timeline.get(model,[]))
                      if c is card and at <= row["ts"]), "base")
        version = str(start) + "-" + sha256(repr(card).encode()).hexdigest()[:16]
        return dict(cost_usd=price["cost_usd"], price_version=version, billing_mode=price["billing_mode"])


def listener_server(address, authority, tls, authorize):
    """authorize maps a current peer certificate SHA256 to a Grant or None on every request."""
    class Handler(BaseHTTPRequestHandler):
        timeout = 6

        def log_message(self, *args):
            pass

        def do_POST(self):
            try:
                grant = authorize(sha256(self.connection.getpeercert(binary_form=True)).hexdigest())
                require(isinstance(grant,Grant),403)
                require(self.path.startswith("/bot-ai/v1/"),404)
                size = int(self.headers.get("Content-Length","-1"))
                require(0 <= size <= 65536)
                body = json.loads(self.rfile.read(size))
                value = authority.handle(grant,self.path.removeprefix("/bot-ai/v1/"),body)
                code, result = 200, json.dumps(dict(version=1,data=value),allow_nan=False).encode()
            except Fault as error:
                code, result = error.status, b"{}"
            except Exception:
                code, result = 503, b"{}"
            self.send_response(code)
            self.send_header("Content-Type","application/json")
            self.send_header("Cache-Control","no-store")
            self.send_header("Content-Length",str(len(result)))
            self.end_headers()
            self.wfile.write(result)

    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH,cafile=tls["ca"])
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_cert_chain(tls["cert"],tls["key"])

    class Server(ThreadingHTTPServer):
        def get_request(self):
            sock, peer = super().get_request()
            sock.settimeout(5)
            return context.wrap_socket(sock,server_side=True), peer

    return Server(address,Handler)


def _public_host(origin):
    """Canonical HTTPS DNS/IPv4 origin, as serialized by a browser."""
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    match = isinstance(origin, str) and re.fullmatch(
        rf"https://({label}(?:\.{label})*)(?::([1-9][0-9]{{0,4}}))?", origin)
    if not match or len(match[1]) > 253 or match[2] and (match[2] == "443" or int(match[2]) > 65535):
        raise ValueError("expected canonical HTTPS public_origin, without a path or default port")
    return origin.removeprefix("https://")


def install(server, database, bindings, web_grant, peer_grant, address, tls, *, public_origin):
    """Call once in Listener after constructing AdminServer and before serving requests.

    web_grant(person) and peer_grant(fingerprint) are independent, live ACL lookups.
    Return the mTLS server to the owner for lifecycle management.
    """
    host = _public_host(public_origin)
    from tg_triage import admin, price_admin

    class Helper:
        @staticmethod
        def _call_secret_helper(operation):
            return server.secret_client(operation, {})

    source = ListenerSource(
        lambda: admin._public_helper_status(Helper._call_secret_helper("status")),
        lambda: server.vendor_client("status", {}),
        lambda: price_admin.read_settings(Helper()).catalog(), bindings)
    authority = Authority(database, source)
    transport = listener_server(address, authority, tls, peer_grant)
    # Dedicated HTTPS front end. Listener's parse_request enforces this allowlist
    # before dispatch, including on its own login and secret routes.
    server.allowed_hosts = {host}
    server.RequestHandlerClass = mounted_handler(server.RequestHandlerClass, authority, web_grant,
                                                  public_origin=public_origin)
    return transport


def mounted_handler(base, authority, grant_for, *, public_origin=None):
    """Serve the same assets and authority under Listener's own authenticated origin."""
    from pathlib import Path
    from urllib.parse import parse_qs
    from .ai_gateway import ERRORS

    host = _public_host(public_origin) if public_origin is not None else None
    static = Path(__file__).parent / "static"
    assets = {"":("listener.html","text/html"),"ai.js":("ai.js","text/javascript"),
              "listener.js":("listener.js","text/javascript"),"ai.css":("ai.css","text/css"),
              "app.css":("app.css","text/css")}

    class Mounted(base):
        def do_GET(self):
            if self._path().startswith("/bot-ai/"):
                return self._bot_ai(False)
            return super().do_GET()

        def do_POST(self):
            bot_route = self._path().startswith("/bot-ai/")
            if host is None and not bot_route:
                return super().do_POST()
            if (host is None or self.headers.get_all("Host", []) != [host]
                    or self.headers.get_all("Origin", []) != [public_origin]):
                self.close_connection = True
                return self._json(403, {"error": "forbidden"})

            # f7b698c checks the HTTP hop on login and in _change_allowed.
            # Translate only the exact configured external origin for this
            # request. Never infer trust from Forwarded/X-Forwarded-*.
            original = self.headers
            self.headers = deepcopy(original)
            try:
                self.headers.replace_header("Origin", "http://" + host)
                if bot_route:
                    return self._bot_ai(True)
                return super().do_POST()
            finally:
                self.headers = original

        def _bot_ai(self, write):
            self.close_connection = True
            try:
                if host is not None:
                    require(self.headers.get_all("Host", []) == [host], 403)
                sid = self._sid()
                person = self.server.sessions.person(sid)
                require(person,401)
                grant = grant_for(person)
                require(isinstance(grant,Grant) and grant.actor == person["actor"],403)
                op = self._path().removeprefix("/bot-ai/")
                if write:
                    require(op in ("assignments","rollback","refresh"),403)
                    checked_sid, actor = self._change_allowed()
                    if checked_sid is None:
                        return
                    require((checked_sid, actor) == (sid, grant.actor), 403)
                    size = int(self.headers.get("Content-Length","-1"))
                    require(0 < size <= 65536)
                    data = json.loads(self.rfile.read(size))
                    # A slow request body may outlive the session or its grant.
                    person = self.server.sessions.person(sid)
                    require(person and person["actor"] == actor, 401)
                    grant = grant_for(person)
                    require(isinstance(grant, Grant) and grant.actor == actor, 403)
                elif op in assets:
                    filename, mime = assets[op]
                    return self._respond(200,(static/filename).read_bytes(),mime+"; charset=utf-8")
                else:
                    require(op in ("resources","costs"),403)
                    query = parse_qs(self.path.partition("?")[2],keep_blank_values=True)
                    require(all(len(v)==1 for v in query.values()))
                    data = {k:v[0] for k,v in query.items()}
                result = authority.handle(grant,op,data)
                if not write and op=="resources":
                    result["csrf"] = self.server.sessions.context(sid)[0]
                    if result["can_open"]:
                        result["listener"] = "/"
                self._json(200,result)
            except Fault as error:
                self._json(error.status,{"error":ERRORS.get(error.status,"Cần đăng nhập.")})
            except Exception:
                self._json(503,{"error":ERRORS[503]})

    return Mounted
