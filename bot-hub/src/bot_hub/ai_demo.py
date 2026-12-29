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


def main():
    from .config import load
    from .server import HubServer
    with tempfile.TemporaryDirectory(prefix="hub-ai-") as folder:
        base = Path(folder)
        def save(name, obj):
            (base/name).write_text(json.dumps(obj),encoding="utf8")
        save("roster.json",dict(accounts=[dict(dna=n, display_name=name, type=kind)
                                          for n,name,kind in ROSTER]))
        (base/"events.jsonl").write_text(
            "\n".join(json.dumps(row) for row in demo_events(datetime.now(VN))),encoding="utf8")
        save("config.json",dict(bind="127.0.0.1:8891",demo=True,activity_dir="activity",
            bots=[dict(id="nexora-"+name,name="Nexora "+name.title()) for name in
                  ("community","deals","triage","report","scanner","monitor","archive")],
            management=dict(enabled=True,community=dict(roster_path="roster.json",events_path="events.jsonl"))))
        with HubServer(load(base/"config.json")) as server:
            print("http://127.0.0.1:8891/#admin=ai",flush=True)
            server.serve_forever()


if __name__ == "__main__":
    main()
