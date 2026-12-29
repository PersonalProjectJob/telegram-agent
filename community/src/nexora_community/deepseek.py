"""One DeepSeek answer: `deepseek.py MODEL`, prompt on stdin, JSON on stdout.

A process of its own, so that agy.py can stop it like any CLI. The key is the one saved in Bot Hub.
"""

import http.client
import json
from pathlib import Path
import sys

HOST = "api.deepseek.com"
KEY = Path.home() / ".config/bot-agents/deepseek.json"
FAILURES = {401: "auth", 402: "quota", 429: "quota"}


def main() -> int:
    try:
        key = json.loads(KEY.read_text("ascii"))["key"]
    except (OSError, ValueError, KeyError, TypeError):
        print("auth", file=sys.stderr)
        return 1
    body = json.dumps({
        "model": sys.argv[1], "response_format": {"type": "json_object"},
        "messages": [{"role": "user", "content": sys.stdin.buffer.read().decode("utf-8")}],
    })
    try:
        connection = http.client.HTTPSConnection(HOST, timeout=75)
        connection.request("POST", "/chat/completions", body.encode("utf-8"),
                           {"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read(1_000_000)
        if response.status != 200:
            print(FAILURES.get(response.status, "cli_failure"), file=sys.stderr)
            return 1
        answer = json.loads(raw)["choices"][0]["message"]["content"]
    except TimeoutError:
        print("timeout", file=sys.stderr)
        return 1
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError):
        print("cli_failure", file=sys.stderr)
        return 1
    sys.stdout.buffer.write(json.dumps({"response": answer}).encode("ascii"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
