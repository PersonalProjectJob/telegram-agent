"""Opt-in Listener v1 client. The durable outbox contains only allowlisted usage fields."""
import http.client
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import ssl
import threading
import time
from urllib.parse import urlsplit
import uuid


# Keep compatible with bot_hub.ai_authority.ID without importing Hub on a bot.
MODEL = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._:/+@~-]{0,127}")
log = logging.getLogger(__name__)


class Unavailable(RuntimeError):
    def __init__(self, status=503):
        self.status = status
        super().__init__("Listener AI unavailable")


class Client:
    def __init__(self, config):
        url = urlsplit(config["endpoint"])
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.query or url.fragment or url.path:
            raise ValueError("expected bare HTTPS origin")
        self.host, self.port = url.hostname, url.port
        self.context = ssl.create_default_context(cafile=config["ca"])
        self.context.load_cert_chain(config["cert"],config["key"])

    def request(self, operation, data):
        connection = http.client.HTTPSConnection(self.host,self.port,timeout=5,context=self.context)
        try:
            connection.request("POST","/bot-ai/v1/"+operation,json.dumps(data),{"Content-Type":"application/json"})
            response = connection.getresponse()
            if response.status != 200:
                raise Unavailable(response.status if response.status in (400,403,409) else 503)
            payload = json.loads(response.read(16*1024*1024))
            if payload["version"] != 1 or type(payload["data"]) is not dict:
                raise Unavailable()
            return payload["data"]
        except (http.client.HTTPException, OSError, ValueError, KeyError, TypeError, RecursionError):
            raise Unavailable() from None
        finally:
            connection.close()


def configured(service, run_id):
    config = json.loads(Path(os.environ["LISTENER_AI_CONFIG"]).read_text(encoding="utf-8-sig"))
    return Run(Client(config),service,run_id,config["accounts"],config["outbox"])


class Run:
    def __init__(self, client, service, run_id, accounts, outbox):
        self.client, self.service, self.run_id = client, service, run_id
        self.lock = threading.Lock()
        self.db = sqlite3.connect(outbox,check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS pending (id TEXT PRIMARY KEY, event TEXT)")
        self.db.execute("""CREATE TABLE IF NOT EXISTS quarantine (
            id TEXT PRIMARY KEY, event TEXT, status INTEGER, quarantined_at REAL)""")
        try:
            self.flush()
            self._resolve(accounts)
        except Exception:
            self.db.close()
            raise

    def _resolve(self, accounts):
        service = self.service
        resolution = self.client.request("resolve", dict(service=service))
        self.revision, self.tasks = resolution["revision"], resolution["tasks"]
        for choices in self.tasks.values():
            if not choices:
                raise Unavailable()
            for choice in choices:
                vendor, model = choice["vendor"], choice["model"]
                if (vendor not in (("agy",) if service=="community" else ("agy","codex","claude"))
                        or not choice["connected"] or accounts.get(vendor) != [choice["provider"],choice["account"]]
                        or not isinstance(model, str) or not MODEL.fullmatch(model)):
                    raise Unavailable()

    def flush(self):
        with self.lock:
            for key, raw in self.db.execute("SELECT id,event FROM pending ORDER BY rowid LIMIT 100").fetchall():
                status = None
                try:
                    event = json.loads(raw)
                    if not isinstance(event, dict) or event.get("id") != key:
                        raise ValueError("invalid outbox entry")
                except (ValueError, TypeError, RecursionError):
                    status = 400
                else:
                    try:
                        self.client.request("usage", event)
                    except Unavailable as error:
                        # Permission changes and outages can recover. Preserve the exact ID.
                        if error.status not in (400, 409):
                            break
                        status = error.status
                with self.db:
                    if status:
                        # Move and delete in one transaction, including across concurrent drains.
                        self.db.execute(
                            "INSERT INTO quarantine(id,event,status,quarantined_at) "
                            "SELECT id,event,?,? FROM pending WHERE id IS ? AND event IS ?",
                            (status, time.time(), key, raw))
                    self.db.execute("DELETE FROM pending WHERE id IS ? AND event IS ?", (key, raw))
                if status:
                    safe_id = key if isinstance(key, str) and re.fullmatch(r"[a-f0-9]{32}", key) else "invalid"
                    log.warning("Quarantined AI event %s (status %d)", safe_id, status)

    def attempt(self, task, choice, dna=None):
        return Attempt(self,task,choice,dna)


def count(value):
    return value if type(value) is int and 0 <= value <= 10**12 else None


class Attempt:
    def __init__(self, run, task, choice, dna):
        self.run, self.start = run, time.monotonic()
        self.row = dict(id=uuid.uuid4().hex, run_id=run.run_id, service=run.service, task=task,
                        dna=dna, ts=time.time(), revision=run.revision, provider=choice["provider"],
                        account=choice["account"], requested=choice["model"], model=None,
                        input=None,output=None,cache=None,reasoning=None)

    def observe(self, envelope):
        if type(envelope) is not dict:
            return
        model = envelope.get("model")
        if isinstance(model,str) and MODEL.fullmatch(model):
            self.row["model"] = model
        usage = envelope.get("usage")
        if type(usage) is not dict:
            return
        details = usage.get("input_tokens_details",usage.get("prompt_tokens_details"))
        cached = details.get("cached_tokens") if type(details) is dict else usage.get("cached_input_tokens")
        incoming = count(usage.get("input_tokens",usage.get("prompt_tokens")))
        if "cache_read_input_tokens" in usage:
            cached = count(usage["cache_read_input_tokens"])
            created = count(usage.get("cache_creation_input_tokens"))
            incoming = incoming+cached if incoming is not None and cached is not None and created==0 else None
        if incoming is not None and count(cached) is not None and cached > incoming:
            cached = None
        self.row.update(input=incoming, output=count(usage.get("output_tokens",usage.get("completion_tokens"))),
                        cache=count(cached), reasoning=count(usage.get("reasoning_tokens")))

    def finish(self, result):
        self.row.update(result=result,ms=int(1000*(time.monotonic()-self.start)))
        with self.run.lock, self.run.db:
            self.run.db.execute("INSERT INTO pending VALUES(?,?)",(self.row["id"],json.dumps(self.row)))
        self.run.flush()
