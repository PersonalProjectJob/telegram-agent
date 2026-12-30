"""Listener extension. Only the isolated, in-memory demo instantiates this in Hub."""
import datetime as dt
import hashlib
import json
import math
import re
import sqlite3
import threading
import time
from dataclasses import dataclass

VN = dt.timezone(dt.timedelta(hours=7))
TASKS = {"community": ("draft", "review", "similarity"), "deals": ("research",)}
FILTERS = {"service", "task", "dna", "provider", "account", "model", "result", "run_id", "scope"}
ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._:/+@~-]{0,127}")

SKEW = 60  # seconds a bot clock may differ from Listener


class Fault(Exception):
    def __init__(self, status=400):
        self.status = status


def require(ok, status=400):
    if not ok:
        raise Fault(status)


def identifier(value):
    require(isinstance(value, str) and ID.fullmatch(value))
    return value


def dna_id(value):
    # Roster IDs preserve Vietnamese diacritics and internal spaces, e.g. Anh Ba.
    require(isinstance(value, str) and re.fullmatch(r"[\w.-]+(?: [\w.-]+)*", value)
            and len(value) <= 200)
    return value


@dataclass(frozen=True)
class Grant:
    actor: str
    rights: frozenset
    services: frozenset

    def scope_id(self):
        scope = json.dumps([self.actor, sorted(self.rights), sorted(self.services)])
        return hashlib.sha256(scope.encode()).hexdigest()


def interval(query, now):
    require(not query.keys() - FILTERS - {"days", "day", "until"})
    require(not ("day" in query and "days" in query))
    for key in FILTERS & query.keys():
        (dna_id if key == "dna" else identifier)(query[key])
    try:
        end = float(query.get("until", now))
        require(0 < end <= now)
        if "day" in query:
            day = dt.date.fromisoformat(query["day"])
            require(day.isoformat() == query["day"])
            start = dt.datetime.combine(day, dt.time(), VN).timestamp()
            require(0 <= start <= end)
            return start, min(start + 86400, end)
        days = query.get("days", "7")
        require(days in ("0", "1", "7", "30"))
        return end - int(days) * 86400 if days != "0" else 0, end
    except (TypeError, ValueError, OSError, OverflowError):
        raise Fault() from None


def effective(config, service, task):
    for key in (service + "." + task, service, "default"):
        if key in config:
            return key, config[key]
    return None, []


def validate(config, options):
    for key, refs in config.items():
        service = key.split(".")[0]
        require(key == "default" or service in TASKS and
                (key == service or key in {service+"."+task for task in TASKS[service]}))
        require(type(refs) is list and 1 <= len(refs) <= (2 if service == "deals" else 1))
        for ref in refs:
            require(isinstance(ref, str) and ref in options and options[ref]["connected"])
            option = options[ref]
            require(reference(option["provider"], option["account"], option["model"]) == ref)
            require(service == "deals" or options[ref]["vendor"] == "agy")
        require(len(set(refs)) == len(refs))


def totals(rows):
    known = [r["cost_usd"] for r in rows if r["cost_usd"] is not None]
    tokens = [r["input"] + r["output"] for r in rows if None not in (r["input"], r["output"])]
    return dict(calls=len(rows), unknown=len(rows)-len(known),
                cost_usd=round(math.fsum(known), 8) if known else None,
                tokens=sum(tokens) if tokens else None, missing_tokens=len(rows)-len(tokens))


def report(items, query, start, end, now):
    rows, shared = [], 0
    facets = {k:set() for k in FILTERS}
    for row in items:
        for key in facets:
            if row[key]:
                facets[key].add(row[key])
        if any(row[k] != query[k] for k in FILTERS & query.keys() - {"dna"}):
            continue
        if "dna" in query and row["dna"] != query["dna"]:
            shared += row["scope"] == "shared"
            continue
        rows.append(row)
    return dict(rows=rows, shared=shared, start=start, end=end, updated=now,
                facets={k:sorted(v) for k,v in facets.items()}, **totals(rows))


class Authority:
    def __init__(self, path, source, clock=time.time):
        self.source, self.clock = source, clock
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS versions(
                revision INTEGER PRIMARY KEY, at REAL, actor TEXT, action TEXT, config TEXT);
            INSERT OR IGNORE INTO versions VALUES (0,0,'system','initial','{}');
            CREATE TABLE IF NOT EXISTS calls(
                source TEXT, id TEXT, ts REAL, service TEXT, task TEXT, revision INTEGER,
                event TEXT, priced TEXT, PRIMARY KEY(source,id));
            CREATE INDEX IF NOT EXISTS by_time ON calls(service,ts);
        """)
        self.refresh_at = None

    def handle(self, grant, operation, data):
        result = self._handle(grant, operation, data)
        return dict(result, scope_id=grant.scope_id())

    def _handle(self, grant, operation, data):
        require(operation in grant.rights, 403)
        require(grant.services and grant.services <= TASKS.keys(), 403)
        require(type(data) is dict)
        if operation in ("assignments","rollback"):
            require(grant.services == TASKS.keys() and
                    {"resources","assignments","rollback"} <= grant.rights,403)
        with self.lock, self.db:
            if operation == "costs":
                return self.costs(grant, data)
            if operation == "usage":
                return self.record(grant, data)
            if operation == "refresh":
                require(grant.services == TASKS.keys() and "resources" in grant.rights, 403)
                require(not data)
                now = self.clock()
                if self.refresh_at is None or now - self.refresh_at >= 30:
                    self.source.refresh()
                    self.refresh_at = now
                return {"asked": self.refresh_at}
            require(operation in ("resources", "assignments", "rollback", "resolve"), 403)
            if operation in ("assignments", "rollback"):
                self.db.execute("BEGIN IMMEDIATE")
            current = self.db.execute("SELECT * FROM versions ORDER BY revision DESC LIMIT 1").fetchone()
            rev, config = current["revision"], json.loads(current["config"])
            providers, options = self.source.snapshot()
            full = grant.services == TASKS.keys()
            if operation == "resources" and not full:
                permitted = {ref for service in grant.services for task in TASKS[service]
                             for ref in effective(config,service,task)[1]}
                options = {ref:item for ref,item in options.items() if ref in permitted}
                scoped = []
                for provider in providers:
                    accounts = []
                    for account in provider["accounts"]:
                        models = [model for model in account["models"] if
                                  reference(provider["id"], account["id"], model["id"]) in options]
                        if models:
                            accounts.append(dict(account, models=models))
                    if accounts:
                        scoped.append(dict(provider,accounts=accounts))
                providers = scoped
            manage = full and {"assignments","rollback","resources"} <= grant.rights
            if operation == "resolve":
                require(data.keys() == {"service"} and identifier(data["service"]) in grant.services, 403)
                service = data["service"]
                tasks = {}
                for task in TASKS[service]:
                    _, refs = effective(config, service, task)
                    require(refs, 503)
                    validate({service:refs}, options)
                    tasks[task] = [options[ref] for ref in refs]
                return dict(revision=rev, tasks=tasks)
            if operation != "resources":
                require(manage, 403)
                require(type(data.get("revision")) is int)
                require(data["revision"] == rev, 409)
                if operation == "rollback":
                    require(not data.keys() - {"revision", "target"})
                    target = data.get("target", rev-1)
                    require(type(target) is int and 0 < target < rev)
                    config = self.version(target)
                    action = "rollback-" + str(target)
                else:
                    changes = data.get("changes")
                    require(data.keys() == {"revision","changes"} and type(changes) is list and changes)
                    seen = set()
                    for change in changes:
                        require(type(change) is dict and change.keys() == {"key","refs"})
                        key, refs = identifier(change["key"]), change["refs"]
                        require(key not in seen)
                        seen.add(key)
                        if refs is None:
                            require(key in config)
                            del config[key]
                        else:
                            config[key] = refs
                    action = "assignments"
                validate(config, options)
                # A save replaces a whole revision. Deactivation is a deployment
                # operation and cannot be inferred from an empty assignment.
                for service, tasks in TASKS.items():
                    for task in tasks:
                        _, refs = effective(config, service, task)
                        require(refs)
                        validate({service: refs}, options)
                require(config != json.loads(current["config"]))
                rev += 1
                self.db.execute("INSERT INTO versions VALUES(?,?,?,?,?)",
                                (rev, self.clock(), identifier(grant.actor), action, json.dumps(config)))
            else:
                require(not data)
            assignments = []
            for service in sorted(grant.services):
                for task in TASKS[service]:
                    key, refs = effective(config, service, task)
                    latest = self.db.execute(
                        "SELECT priced FROM calls WHERE service=? AND task=? AND ts<=? "
                        "AND ts >= (SELECT at FROM versions WHERE revision=calls.revision)-? "
                        "ORDER BY revision DESC,ts DESC,rowid DESC LIMIT 1",
                        (service, task, self.clock()+SKEW, SKEW)).fetchone()
                    last = json.loads(latest[0]) if latest else None
                    if last and "costs" not in grant.rights:
                        last = {k:last[k] for k in ("model","result","revision","requested","ts")}
                    state = "pending" if refs else "unassigned"
                    if any(not options.get(ref, {}).get("connected") for ref in refs):
                        state = "error"
                    elif refs and last and last["revision"] == rev:
                        if last["result"] != "ok" or last["model"] and last["model"] != last["requested"]:
                            state = "error"
                        elif last["model"]:
                            state = "applied"
                    assignments.append(dict(service=service,task=task,key=key,refs=refs,state=state,last=last))
            history = [dict(row, config=json.loads(row["config"])) for row in self.db.execute(
                "SELECT * FROM versions ORDER BY revision DESC LIMIT 30")] if full else []
            return dict(providers=providers, options=list(options.values()), revision=rev,
                        assignments=assignments, config=config if full else {a["key"]:a["refs"] for a in assignments if a["key"]}, history=history,
                        can_manage=manage, can_refresh=full and "refresh" in grant.rights,
                        can_open="listener" in grant.rights, updated=self.clock())

    def version(self, revision):
        row = self.db.execute("SELECT config FROM versions WHERE revision=?", (revision,)).fetchone()
        require(row)
        return json.loads(row[0])

    def record(self, grant, event):
        required = {"id","run_id","service","task","dna","ts","ms","result","revision",
                    "provider","account","requested","model","input","output","cache","reasoning"}
        require(event.keys() == required)
        for key in ("id","run_id","service","task","provider","account","requested","result"):
            identifier(event[key])
        service, task = event["service"], event["task"]
        require(grant.services == {service}, 403)
        require(task in TASKS[service] and event["result"] in ("ok","error","timeout"))
        if event["dna"] is not None:
            require(service == "community" and task == "draft")
            dna_id(event["dna"])
        if event["model"] is not None:
            identifier(event["model"])
        for key in ("revision","ms","input","output","cache","reasoning"):
            if key in ("revision","ms") or event[key] is not None:
                require(type(event[key]) is int and 0 <= event[key] <= 10**12)
        if None not in (event["cache"],event["input"]):
            require(event["cache"] <= event["input"])
        ts = event["ts"]
        # UTC epoch seconds. A delayed outbox may replay an older valid revision
        # but cannot attest before its creation, beyond ordinary clock skew.
        # Rejection is permanent for the sender, so a small drift must pass.
        require(type(ts) in (float,int) and 0 < ts <= self.clock()+SKEW)
        raw = json.dumps(event, sort_keys=True)
        source = "bot-" + service
        old = self.db.execute("SELECT event FROM calls WHERE source=? AND id=?", (source,event["id"])).fetchone()
        if old:
            require(old[0] == raw, 409)
            return {"duplicate":True}
        version = self.db.execute("SELECT at,config FROM versions WHERE revision=?",
                                  (event["revision"],)).fetchone()
        require(version and ts >= version["at"]-SKEW)
        _, refs = effective(json.loads(version["config"]), service, task)
        require(reference(event["provider"],event["account"],event["requested"]) in refs, 403)
        row = dict(event, source=source, scope="shared" if service=="community" and not event["dna"]
                   else "dna" if event["dna"] else "service",
                   day=dt.datetime.fromtimestamp(ts,VN).date().isoformat(), **self.source.price(event))
        self.db.execute("INSERT INTO calls VALUES(?,?,?,?,?,?,?,?)",
                        (source,event["id"],ts,service,task,event["revision"],raw,json.dumps(row)))
        return {"duplicate":False}

    def costs(self, grant, query):
        now = self.clock()
        start, end = interval(query, now)
        if "service" in query:
            require(query["service"] in grant.services, 403)
        items = self.db.execute("SELECT service,priced FROM calls WHERE ts>=? AND ts<? ORDER BY ts DESC,id",
                                (start,end))
        return report((json.loads(item["priced"]) for item in items if item["service"] in grant.services),
                      query, start, end, now)


def reference(provider, account, model):
    # Model IDs may include their own namespace. The other two segments
    # cannot contain a delimiter or the same reference could have two owners.
    require(":" not in identifier(provider) and ":" not in identifier(account))
    return f"{provider}:{account}:{identifier(model)}"
