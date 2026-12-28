"""Local Ollama draft runner for Nexora Community AI Personas."""

from __future__ import annotations

import datetime as dt
import json
import os
import time
from pathlib import Path
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from . import paths

ENDPOINT = "http://127.0.0.1:11434/api/generate"
ACTIONS = {"reply", "ask", "follow", "skip"}
SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": sorted(ACTIONS)},
        "reason": {"type": "string"},
        "text": {"type": "string"},
    },
    "required": ["action", "reason", "text"],
    "additionalProperties": False,
}


class RejectRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("unexpected Ollama redirect")


OPENER = build_opener(ProxyHandler({}), RejectRedirect())


def available_ram_kib() -> int | None:
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return int(line.split()[1])
    except OSError:
        return None
    return None


def ask(config: dict, account: dict, case: str, attempt: int) -> dict:
    profile = account["profile"]
    prompt = (
        f"Nhân vật {account['display_name']} ({account['type']}).\n"
        f"Động cơ: {profile['motivation']}\nGiọng viết: {profile['voice']}\n"
        f"Khi đổi ý hoặc bỏ lượt: {profile['when_to_skip']}\n{case}\n"
        "Tạo nháp nội bộ bằng tiếng Việt. Chọn đúng một hành động: reply, ask, follow, skip. "
        "Không lặp lại ý đã có, không bịa trải nghiệm. Lý do ngắn và bám vào chi tiết trong luồng. "
        "Trả JSON gồm action, reason, text. Với reply hoặc ask, text tối đa hai câu. "
        "Với follow hoặc skip, để text rỗng."
    )
    payload = dict(
        model=config["model"],
        prompt=prompt,
        format=SCHEMA,
        stream=False,
        think=False,
        keep_alive="2m",
        options=dict(num_ctx=2048, num_predict=224 if attempt == 1 else 384, temperature=0.2 if attempt == 1 else 0),
    )
    request = Request(ENDPOINT, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"}, method="POST")
    with OPENER.open(request, timeout=90) as response:
        result = json.load(response)
    draft = json.loads(result["response"])
    if (
        not isinstance(draft, dict)
        or set(draft) != {"action", "reason", "text"}
        or not isinstance(draft["action"], str)
        or draft["action"] not in ACTIONS
        or not isinstance(draft["reason"], str)
        or not draft["reason"].strip()
        or not isinstance(draft["text"], str)
    ):
        raise ValueError("invalid draft structure")
    if draft["action"] in {"skip", "follow"}:
        draft["text"] = ""
    if draft["action"] in {"reply", "ask"} and not draft["text"].strip():
        raise ValueError("missing draft text")
    return draft


def main() -> int:
    root = paths.draft_dir()
    config = json.loads(paths.roster_path().read_text(encoding="utf-8"))
    accounts = config["accounts"]
    if (
        config["mode"] != "draft"
        or config["publication_enabled"] is not False
        or not accounts
        or len({a["email"].casefold() for a in accounts}) != len(accounts)
        or len({a["dna"] for a in accounts}) != len(accounts)
    ):
        raise ValueError("draft roster invariant")
    now = dt.datetime.now(dt.timezone.utc)
    run_id = now.strftime("%Y%m%dT%H%M%S%fZ")
    output = root / "runs" / run_id
    output.mkdir(parents=True)
    case_id = int(now.timestamp() // 21600) % len(config["cases"])
    case = config["cases"][case_id]
    memory_samples = []
    started = time.monotonic()

    def event(event_name, **fields):
        entry = dict(event=event_name, time=dt.datetime.now(dt.timezone.utc).isoformat(), run_id=run_id, **fields)
        with (output / "events.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")

    event("start", total=len(accounts), model=config["model"], case_id=case_id, mode="draft")
    good = 0
    for account in accounts:
        start = time.monotonic()
        for attempt in (1, 2):
            try:
                draft = ask(config, account, case, attempt)
            except (ValueError, KeyError, TypeError):
                if attempt == 1:
                    continue
                event("error", dna=account["dna"], error="invalid_output", attempts=attempt)
            except (OSError, TimeoutError) as error:
                event("error", dna=account["dna"], error=type(error).__name__, attempts=attempt)
            else:
                memory = available_ram_kib()
                if memory is not None:
                    memory_samples.append(memory)
                event(
                    "draft",
                    dna=account["dna"],
                    display_name=account["display_name"],
                    account_type=account["type"],
                    attempt=attempt,
                    seconds=round(time.monotonic() - start, 2),
                    draft=draft,
                )
                good += 1
            break
    summary = dict(
        run_id=run_id,
        model=config["model"],
        mode="draft",
        total=len(accounts),
        valid_structure=good,
        failed=len(accounts) - good,
        case_id=case_id,
        seconds=round(time.monotonic() - started, 2),
        min_available_ram_kib=min(memory_samples, default=None),
    )
    event("done", summary=summary)
    (output / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    temp = root / ".latest.tmp"
    temp.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, root / "latest.json")
    print(json.dumps(summary), flush=True)
    return 0 if good == len(accounts) else 1


if __name__ == "__main__":
    raise SystemExit(main())
