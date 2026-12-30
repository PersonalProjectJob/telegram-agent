"""Hub is a proxy, never the production assignment or pricing authority."""
import threading
from urllib.parse import urlsplit

from .ai_authority import Fault, TASKS, require
from .config import ConfigError, is_loopback

ERRORS = {400:"Dữ liệu không hợp lệ. Kiểm tra model, tài khoản và bộ lọc.",
          403:"Không có quyền truy cập nguồn Listener.",
          409:"Phiên bản đã thay đổi. Làm mới để đối chiếu bản nháp.",
          503:"Chưa kết nối được Listener. Kiểm tra cấu hình và quyền truy cập."}


# Ignore fields outside the v1 public projection, even after an upstream upgrade.
_FIELDS = {
    "providers": "id accounts", "accounts": "id vendor connected read_at money state windows models",
    "windows": "group label minutes used resets left", "money": "kind amount currency",
    "models": "id rates", "options": "id vendor account provider model connected rates",
    "assignments": "service task key refs state last", "history": "revision at actor action config",
    "resources": "providers assignments history config options revision can_manage can_refresh can_open updated",
    "costs": "rows shared start end updated facets calls unknown cost_usd tokens missing_tokens",
    "refresh": "asked",
    "rows": "id run_id service task dna ts ms result revision provider account requested model input output cache reasoning source scope day cost_usd price_version billing_mode",
}
_FIELDS["last"] = _FIELDS["rows"]


def public(value, kind):
    if isinstance(value,list):
        return [public(v,kind) for v in value]
    if isinstance(value,dict):
        if kind=="config":
            allowed = {"default",*TASKS,*(service+"."+task for service in TASKS for task in TASKS[service])}
        elif kind=="facets":
            from .ai_authority import FILTERS
            allowed = FILTERS
        else:
            allowed = _FIELDS.get(kind,"").split()
        return {k:public(v,k) for k,v in value.items() if k in allowed}
    return value


class Gateway:
    def __init__(self, config):
        # Never retain payloads across calls. A network failure cannot
        # establish that the previous grant is still valid.
        self.scope_id = None
        self.lock = threading.Lock()
        self.generation = 0
        self.demo = config.demo
        self.enabled = config.management.enabled
        self.managed, self.request, self.link = set(), None, None
        self.local = None  # LocalCosts of a Hub without a Listener, set by the server
        if self.demo:
            if not is_loopback(config.host):
                raise ConfigError("demo requires loopback")
            from .ai_demo import fixture
            self.request = fixture()
            self.managed = set(TASKS)
        elif config.ai:
            try:
                from agentfleet_common.listener_ai import Client
                self.request = Client(config.ai).request
                self.managed = set(config.ai.get("managed",[]))
                if not self.managed <= TASKS.keys():
                    raise ValueError()
                if config.ai.get("admin"):
                    url = urlsplit(config.ai["admin"])
                    if (url.scheme != "https" or not url.hostname or url.query or url.fragment
                            or url.username or url.password):
                        raise ValueError()
                    self.link = url.geturl()
            except (ImportError,TypeError,KeyError,ValueError,OSError):
                raise ConfigError("invalid Listener AI configuration") from None

    def call(self, op, data):
        if self.local and not self.request:
            require(op == "costs",503)
            return self.local.costs(data)
        require(self.request,503)
        read = op in ("resources","costs")
        require(read or self.enabled,403)
        if op in ("assignments","rollback"):
            require(self.managed == TASKS.keys(),403)
        with self.lock:
            generation = self.generation
            starting_scope = self.scope_id
        try:
            raw = self.request(op,data)
            scope_id = raw.get("scope_id")
            require(isinstance(scope_id,str) and len(scope_id)==64
                    and all(c in "0123456789abcdef" for c in scope_id),503)
            value = public(raw,op if op in ("costs","refresh") else "resources")
        except Exception as error:
            status = getattr(error,"status",503)
            if status == 401:
                status = 403
            with self.lock:
                if status in (403,503) or not read:
                    self.scope_id = None
                    self.generation += 1
            raise Fault(status if status in ERRORS else 503) from None
        value = dict(value,demo=self.demo,stale=False,scope_id=scope_id)
        if "providers" in value:
            value["can_manage"] = self.enabled and self.managed == TASKS.keys() and value.get("can_manage") is True
            value["can_refresh"] = self.enabled and value.get("can_refresh") is True
            value["listener"] = self.link if value.get("can_open") is True else None
        with self.lock:
            require(generation == self.generation,503)
            # Two initial reads can overlap before a scope has been established.
            require(self.scope_id in (starting_scope, scope_id),503)
            if not read or self.scope_id not in (None,scope_id):
                self.generation += 1
            self.scope_id = scope_id
        return value
