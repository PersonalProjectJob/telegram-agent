"""One answer of a vendor that is paid per token: `paid.py VENDOR MODEL EFFORT [web]`, prompt on stdin, JSON on stdout.

A process of its own, so that a bot can stop it like any CLI. The only code that sends the API keys saved in Bot Hub to
a model, so that no call gets around the monthly cap in spend.py. With `web` the vendor searches and opens pages on its
side; the prompt then has to ask for JSON itself.

A vendor may have several keys. The first one in the list of Bot Hub is used; the next one takes over in the same call
when a key has reached its own cap, is out of credit, or is refused.
"""
import http.client
import json
from pathlib import Path
import re
import sqlite3
import sys

try:
    from . import logins, spend
except ImportError:  # started by its path
    import logins
    import spend

KEYS = Path.home() / ".config/bot-agents"
HOSTS = {"deepseek": "api.deepseek.com", "gemini": "generativelanguage.googleapis.com"}
TEXT = {"auth": "the API key was refused", "quota": "out of credit or rate limited", "timeout": "no answer in time",
        "cap": "the monthly cost cap set in Bot Hub is reached", "busy": "the vendor is overloaded", "cli_failure": "no usable answer"}


def failure(status: int, raw: bytes) -> str:
    if status in (401, 403) or status == 400 and b"API_KEY_INVALID" in raw:
        return "auth"
    return "quota" if status in (402, 429) else "timeout" if status == 504 else "busy" if status in (503, 529) else "cli_failure"


class Refused(Exception):
    """The vendor's answer was an error. args: a word of TEXT, the HTTP status."""


def key(vendor: str, account: str) -> str:
    """'' when it is not there. The first key keeps the place it had when there was only one."""
    path = KEYS / f"{vendor}.json" if account == logins.MAIN else logins.key_file(vendor, account)
    try:
        return json.loads(path.read_text("ascii"))["key"]
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def keys(vendor: str, model: str = "") -> list[tuple[str, str]]:
    """(account, key) in the order to try. Those that rest come last: when no other works, one may have recovered."""
    accounts = logins.ready(vendor, model)
    try:
        accounts = dict.fromkeys([*accounts, *logins.order(vendor)])
    except (OSError, ValueError):
        pass  # ready() then gave the first key
    return [(account, secret) for account in accounts if (secret := key(vendor, account))]


def with_keys(vendor: str, model: str, send):
    """send(account, key) with the first key that works. Raises Refused or spend.Capped when none does."""
    failure = Refused("auth", 0)  # no key at all
    for account, secret in keys(vendor, model):
        try:
            return send(account, secret)
        except spend.KeyCapped as error:
            failure = error
        except Refused as error:  # these were refused before any work, so nothing is paid twice
            if error.args[0] not in ("quota", "auth"):
                raise
            logins.rest(vendor, account, model, error.args[0])
            failure = error
    raise failure


def deepseek(model, effort, web, prompt, key):
    body = {"model": model, "messages": [{"role": "user", "content": prompt}],
            "max_tokens": spend.WEB_OUTPUT if web else spend.OUTPUT}
    # It takes no response_format next to its own tools.
    body.update({"tools": [{"type": "deepseek_web_search"}, {"type": "deepseek_read_url"}]} if web
                else {"response_format": {"type": "json_object"}})
    return "/chat/completions", {"Authorization": "Bearer " + key}, body


def gemini(model, effort, web, prompt, key):
    config = {"maxOutputTokens": spend.WEB_OUTPUT if web else spend.OUTPUT}
    if not web:
        config["responseMimeType"] = "application/json"
    if effort:
        config["thinkingConfig"] = {"thinkingLevel": effort.upper()}
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": config}
    if web:
        body["tools"] = [{"googleSearch": {}}, {"urlContext": {}}]
    return f"/v1beta/models/{model}:generateContent", {"x-goog-api-key": key}, body


def deepseek_reply(data):
    return data.get("model"), data["usage"], 0, lambda: data["choices"][0]["message"]["content"]


def gemini_reply(data):
    """In the names the other vendors use. Google counts thinking and pages read apart from the rest."""
    meta = data["usageMetadata"]
    number = lambda name: meta.get(name) or 0
    usage = {"prompt_tokens": number("promptTokenCount") + number("toolUsePromptTokenCount"),
             "completion_tokens": number("candidatesTokenCount") + number("thoughtsTokenCount"),
             "prompt_tokens_details": {"cached_tokens": number("cachedContentTokenCount")},
             "completion_tokens_details": {"reasoning_tokens": number("thoughtsTokenCount")}}
    searches = sum(len((one.get("groundingMetadata") or {}).get("webSearchQueries") or []) for one in data.get("candidates") or [])
    return data.get("modelVersion"), usage, searches, lambda: "".join(
        part.get("text", "") for part in data["candidates"][0]["content"]["parts"] if not part.get("thought"))


ASK, READ = {"deepseek": deepseek, "gemini": gemini}, {"deepseek": deepseek_reply, "gemini": gemini_reply}


def ask(vendor: str, model: str, effort: str, web: bool, prompt: str) -> tuple[str, dict]:
    """What went wrong ('' for nothing), and the reply. Tokens of an unusable answer are reported: they were paid for."""
    reply = {}

    def send(account, secret):
        path, headers, body = ASK[vendor](model, effort, web, prompt, secret)
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        connection = http.client.HTTPSConnection(HOSTS[vendor], timeout=900 if web else 75)
        try:
            connection.connect()  # before anything is set aside: a network that is down costs nothing
            call = spend.reserve(vendor, model, len(raw), web, account)
            connection.request("POST", path, raw, {**headers, "Content-Type": "application/json"})
            response = connection.getresponse()
            answer = response.read(20_000_000)
        finally:
            connection.close()
        if response.status != 200:
            if response.status != 504:  # refused or failed before an answer; after a time-out nobody knows
                spend.settle(call, None)
            raise Refused(failure(response.status, answer), response.status)
        return call, answer

    try:
        call, answer = with_keys(vendor, model, send)
        served, usage, searches, text = READ[vendor](json.loads(answer))
        spend.settle(call, usage, searches)
        reply = {"model": served, "usage": usage}
        text = text()
        if web:  # it may put words or a fence around the JSON
            text = text[text.index("{"):text.rindex("}") + 1]
            # DeepSeek numbers search results with a fragment (".../page/#1") that is not part of the address.
            text = re.sub(r'(https?://[^\s"]+?)#\d+(?=")', r"\1", text)
        return "" if text.strip() else "cli_failure", dict(reply, response=text)
    except Refused as error:
        return error.args[0], reply
    except spend.Capped:
        return "cap", reply
    except TimeoutError:
        return "timeout", reply
    except (OSError, http.client.HTTPException, sqlite3.Error, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return "cli_failure", reply


def main() -> int:
    vendor, model, effort = sys.argv[1:4]
    problem, reply = "cli_failure", {}
    if vendor in ASK and re.fullmatch(r"[A-Za-z0-9._-]{1,80}", model):
        problem, reply = ask(vendor, model, effort, "web" in sys.argv[4:], sys.stdin.buffer.read().decode("utf-8"))
    if problem:
        print(problem, file=sys.stderr)
        reply.update(is_error=True, error=TEXT[problem])
    sys.stdout.buffer.write(json.dumps(reply).encode("ascii"))
    return 1 if problem else 0


if __name__ == "__main__":
    raise SystemExit(main())
