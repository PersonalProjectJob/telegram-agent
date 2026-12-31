"""Synthetic fixture. Never imports Listener, reads credentials or runs a CLI."""
from datetime import datetime, timedelta
import json
from pathlib import Path
import tempfile
import time

from .ai_authority import Authority, Grant, TASKS, VN
from .listener_adapter import project

AGY = "antigravity:lab:demo-flash"
CODEX = "codex:studio:demo-core"
ROSTER = (
    ("Mai", "Lauren Nguyen", "Business"), ("Linh", "Tracy Tran", "Personal"),
    ("Vy", "Vivian Le", "Business"), ("Quân", "Kyle Pham", "Personal"),
    ("Hương", "Hannah Vo", "Personal"), ("Quyết", "Kevin Truong", "Business"),
    ("Phúc", "Felix Huynh", "Business"), ("Minh", "Michael Phan", "Personal"),
    ("Bảo", "Brandon Bui", "Business"), ("Anh Ba", "Andrew Hoang", "Personal"),
)
DNAS = tuple(dna for dna, _, _ in ROSTER)


def demo_events(now):
    names = {dna: name for dna, name, _ in ROSTER}
    yield dict(identity=names["Linh"], slot="preview-linh", status="verified", action="reply",
               title="Lịch hẹn tuần cuối năm", target_id="MH-01-11",
               text="Mình vẫn còn lịch lúc 15 giờ thứ Sáu. Bạn muốn làm sơn gel hay tháo bộ cũ trước để mình giữ đủ thời gian?",
               time=(now-timedelta(minutes=5)).isoformat())
    for i, dna in enumerate(["Linh", *(n for n in DNAS if n != "Linh")]):
        yield dict(identity=names[dna], slot=f"demo-{i}", status="draft_error" if not i else "verified",
                   **({} if not i else dict(action="comment", title="Cách sắp xếp ca làm dịp lễ",
                                             text="Mình chừa 15 phút giữa hai lịch hẹn để khách sau không phải đợi.")),
                   reason="Hết thời gian · đã thử lại" if not i else "Hoàn tất lượt minh họa",
                   run_id="demo-linh" if not i else f"run-{i+2}",
                   time=(now-timedelta(seconds=2 if not i else (i+2)*36000)).isoformat())


class DemoSource:
    def __init__(self, now):
        self.read_at = now

    def refresh(self):
        self.read_at = time.time()

    def snapshot(self):
        def account(alias, cli, names, used):
            return dict(id=alias, vendor=cli, connected=bool(names), state="ok" if used else "unknown",
                        models=[dict(id=name, rates=[1,0.5,2]) for name in names],
                        read_at=self.read_at, money=None,
                        windows=[dict(minutes=300,used=used,resets=self.read_at+3600)] if used else [])
        return project([
            dict(id="antigravity",accounts=[account("lab","agy",["demo-flash","demo-pro"],82)]),
            dict(id="codex",accounts=[account("studio","codex",["demo-core"],46),
                                       account("sandbox","codex",[],None)])])

    def price(self, row):
        amount = None if None in (row["input"],row["cache"],row["output"],row["model"]) else (
            row["input"] - row["cache"]*0.5 + 2*row["output"])/1e6
        return dict(cost_usd=amount,price_version="demo-v1",billing_mode="oauth_equivalent")


def fixture():
    now = time.time()
    authority = Authority(":memory:",DemoSource(now), clock=lambda: now-7*86400)
    admin = Grant("demo",frozenset(("resources","assignments","rollback","refresh","costs")),frozenset(TASKS))
    authority.handle(admin,"assignments",dict(revision=0,changes=[
        dict(key="default",refs=[AGY]),dict(key="deals",refs=[CODEX,AGY])]))
    authority.clock = time.time
    others = iter(n for n in DNAS if n != "Linh")
    for i in range(16):
        deals = i >= 12
        service = "deals" if deals else "community"
        provider,account,model = (CODEX if deals else AGY).split(":")
        ts = now-1-i if i<3 else now-i*36000
        event = dict(id=f"demo-{i}",run_id="demo-linh" if i<3 else f"run-{i}",
                     service=service,task="research" if deals else "review" if i==2 else "draft",
                     dna=None if deals or i==2 else "Linh" if i < 2 else next(others),ts=ts,ms=780+i*231,
                     result="timeout" if i==1 else "ok",revision=1,provider=provider,
                     account=account,requested=model,model=model,input=None if i==1 else 32000+i*321,
                     output=800+i*13,cache=200,reasoning=0)
        authority.handle(Grant(service,{"usage"},{service}),"usage",event)
    return lambda op, data: authority.handle(admin,op,data)


# Stands in for the three CLIs. It keeps "signed in" as an empty file and opens no real sign-in page.
_CLI = """
import json, os, sys, time
from pathlib import Path
name, folder, *op = sys.argv[1:]
own = os.environ.get(dict(codex='CODEX_HOME', claude='CLAUDE_CONFIG_DIR').get(name, 'HOME'), '')
own = own if 'accounts' in Path(own).parts else ''  # a second account
mark = Path(own, 'auth.json' if name == 'codex' else name) if own else Path(folder, name)
if 'usage' in op:
    print(json.dumps(dict(command=dict(data=dict(groups=[dict(name='Gemini Models', buckets=[
        dict(remaining_fraction=.82 if own else 0, reset_time='2027-01-05T16:51:12Z')])])))))
elif 'logout' in op:
    mark.unlink(missing_ok=True)
elif 'status' in op or '--status' in op:
    on = mark.exists()
    print('{"loggedIn": %s, "authMethod": "claude.ai", "email": "%s@example.com"}' % (str(on).lower(), Path(own).name or 'demo') if name == 'claude'
          else 'not signed in' if not on else 'Logged in using ChatGPT' if name == 'codex' else 'Signed in as ' + (Path(own).name or 'demo') + '@example.com')
    sys.exit(not on)
else:
    print('Open https://example.com/' + name + '\\nCode DEMO-12345' * (name == 'codex'), flush=True)
    if name == 'codex':
        time.sleep(8)
        Path(os.environ['CODEX_HOME'], 'auth.json').write_text('{}')
    elif sys.stdin.readline().strip() != 'demo':
        sys.exit(1)
    mark.touch()
"""


def agent_accounts():
    """Sign-in with stand-ins: Codex completes by itself after 8 seconds, the others accept the code `demo`.

    DeepSeek and Gemini take any key that ends in `demo`."""
    from dataclasses import replace
    import sys
    from agentfleet_common import logins, spend
    from .agent_accounts import VENDORS, AgentAccounts, GeminiKeys, KeyStore, Launcher
    folder = tempfile.TemporaryDirectory(prefix="hub-agents-")
    spend.LEDGER = Path(folder.name)/"spend.sqlite3"
    logins.ROOT = Path(folder.name)/"accounts"
    (Path(folder.name)/"claude").touch()

    class Demo(Launcher):
        def __init__(self):
            super().__init__()
            self.units, self.folder = False, folder  # the folder lives as long as the launcher

        def codex_home(self):
            return Path(folder.name)/"codex-home"

        def find(self, vendor):
            return list(vendor.command)

    def balance(key):
        return (200, dict(is_available=True, balance_infos=[dict(currency="USD", total_balance="12.50")])) if key.endswith(
            "demo") else (401, None)

    return AgentAccounts(tuple(v if v.key else replace(v, hosts=("example.com",), command=(
        sys.executable, "-I", "-c", _CLI, v.id, folder.name)) for v in VENDORS), Demo(),
        KeyStore(Path(folder.name)/"deepseek.json", balance), GeminiKeys(Path(folder.name)/"gemini.json", lambda key: (
            200, dict(models=[dict(name="models/gemini-4-hydrogen", thinking=True, supportedGenerationMethods=["generateContent"])]))
            if key.endswith("demo") else (401, None)))


_LOGIN = """
import json, pathlib, sys, time
folder, key, password = pathlib.Path(sys.argv[1]), sys.argv[4], json.load(sys.stdin)["password"]
time.sleep(2)
if not password.endswith("demo"):
    print(json.dumps(dict(status="login_failed", reason="Nexora b\\u00e1o sai email ho\\u1eb7c m\\u1eadt kh\\u1ea9u")))
    sys.exit(1)
number = key.removeprefix("dna")
for name, row in (("sessions", {}), ("credentials", dict(email=f"dna{number}@example.com", password=password))):
    (folder/name).mkdir(exist_ok=True)
    (folder/name/(key+".json")).write_text(json.dumps(row))
print(json.dumps(dict(status="session_renewed")))
"""


def community_logins(admin):
    """A stand-in for the bot: any password that ends in `demo` works."""
    import sys
    from .agent_accounts import Launcher
    from .community_logins import CommunityLogins
    launcher = Launcher()
    launcher.units = False
    folder = str(admin.sessions_dir.parent)
    return CommunityLogins(admin, "", launcher, lambda unit: ([sys.executable, "-I", "-c", _LOGIN, folder], {}))


def main():
    from .config import load
    from .server import HubServer
    with tempfile.TemporaryDirectory(prefix="hub-ai-") as folder:
        base = Path(folder)
        def save(name, obj):
            (base/name).write_text(json.dumps(obj),encoding="utf8")
        save("roster.json",dict(accounts=[dict(dna=n, display_name=name, type=kind, email=f"dna{i}@example.com")
                                          for i,(n,name,kind) in enumerate(ROSTER)]))
        (base/"events.jsonl").write_text(
            "\n".join(json.dumps(row) for row in demo_events(datetime.now(VN))),encoding="utf8")
        save("config.json",dict(bind="127.0.0.1:8891",demo=True,activity_dir="activity",
            bots=[dict(id="nexora-"+name,name="Nexora "+name.title()) for name in
                  ("community","deals","triage","report","scanner","monitor","archive")],
            management=dict(enabled=True,community=dict(roster_path="roster.json",events_path="events.jsonl",sessions_dir="sessions"))))
        with HubServer(load(base/"config.json")) as server:
            print("http://127.0.0.1:8891/#admin=ai",flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
