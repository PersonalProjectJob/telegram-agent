"""One picture or video from the Gemini keys saved in Bot Hub, through Google's Interactions API.

The highest cost is held under the monthly caps before the request and replaced by the real one after it.
"""

from __future__ import annotations

import http.client
import json

from agentfleet_common import paid, spend

HOST = paid.HOSTS["gemini"]
WAIT = 300  # seconds Google may take
LARGEST = 200 * 1024 * 1024
Refused = paid.Refused


def connected() -> bool:
    return bool(paid.keys("gemini"))


def make(model: str, prompt: str, response_format: dict, units: int) -> tuple[list[dict], dict, float | None, str]:
    """The pictures or videos of the answer, the whole answer, what it cost (None: not told, the highest cost stays held),
    and the key that made it: a file at Google opens with that one only."""
    return paid.with_keys("gemini", model, lambda account, secret: (
        *_make(account, secret, model, prompt, response_format, units), secret))


def _make(account: str, secret: str, model: str, prompt: str, response_format: dict, units: int) -> tuple[list[dict], dict, float | None]:
    kind = response_format["type"]
    body = json.dumps({"model": model, "input": prompt, "response_format": response_format}, ensure_ascii=False).encode("utf-8")
    connection = http.client.HTTPSConnection(HOST, timeout=WAIT)
    try:
        connection.connect()  # before anything is set aside: a network that is down costs nothing
        call = spend.reserve_media(model, len(body), units, account)
        connection.request("POST", "/v1beta/interactions", body, {"x-goog-api-key": secret, "Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read(LARGEST)
    finally:
        connection.close()
    if response.status != 200:
        if response.status != 504:  # after a time-out nobody knows what was charged
            spend.settle_media(call, 0)
        raise Refused(paid.failure(response.status, raw), response.status)
    data = json.loads(raw)
    usage, usd = data.get("usage") or {}, None
    tokens = {row["modality"].lower(): row["tokens"] for row in usage.get("output_tokens_by_modality") or []}
    if kind in tokens:
        words = (usage.get("total_output_tokens") or 0) - tokens[kind] + (usage.get("total_thought_tokens") or 0)
        usd = spend.media_cost(model, usage.get("total_input_tokens") or 0, max(words, 0), tokens[kind])
        spend.settle_media(call, usd)
    parts = [part for step in data.get("steps") or [] if step.get("type") == "model_output"
             for part in step.get("content") or [] if part.get("type") == kind]
    return parts, data, usd


def tokens(data: dict) -> dict:
    """For the cost page."""
    usage = data.get("usage") or {}
    return {"input_tokens": usage.get("total_input_tokens"),
            "output_tokens": (usage.get("total_output_tokens") or 0) + (usage.get("total_thought_tokens") or 0)}
