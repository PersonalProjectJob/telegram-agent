"""What each AI call of a bot used, kept next to the bot's data for Bot Hub when no Listener keeps it.

One JSON line per attempt in a file per month (UTC). Never a prompt, an answer or an account name.
A failure to record never fails the call itself.
"""
import json
import logging
import os
from pathlib import Path
import threading
import time

from .listener_ai import Attempt, count

log = logging.getLogger(__name__)


class Local:
    """Stands in for listener_ai.Run. It assigns no models, so it is no reason to skip the bot's own choice."""

    revision = 0

    def __init__(self, service, run_id, folder):
        self.service, self.run_id, self.folder = service, run_id, Path(folder)
        self.lock = threading.Lock()

    def attempt(self, task, choice, dna=None):
        return LocalAttempt(self, task, dict(choice, provider=choice["vendor"], account="bot-hub",
                                             model=choice.get("model") or "default"), dna)


class LocalAttempt(Attempt):
    def observe(self, envelope):
        try:
            super().observe(envelope)
            usage = envelope.get("usage") if type(envelope) is dict else None
            if type(usage) is dict:
                self._vendor(envelope, usage)
        except Exception as error:  # noqa: BLE001
            log.warning("AI usage not read: %s", type(error).__name__)

    def _vendor(self, envelope, usage):
        row = self.row
        if row["provider"] == "claude":
            # Three separate counts here. The CLI prices them itself, cache writes included.
            parts = [count(usage.get(key, 0)) for key in
                     ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")]
            if "input_tokens" in usage and None not in parts:
                row.update(input=sum(parts), cache=parts[1])
            cost = envelope.get("total_cost_usd")
            if type(cost) in (int, float) and 0 <= cost < 10**6:
                row["cost"] = cost
        elif row["provider"] == "agy":
            incoming, out, thought, cached, total = (count(usage.get(key)) for key in (
                "input_tokens", "output_tokens", "thinking_tokens", "cache_read_tokens", "total_tokens"))
            if None in (incoming, out):
                return
            thought, cached = thought or 0, cached or 0
            # Its total tells whether thinking and cache reads are already part of the other two.
            rest = (total or 0) - incoming - out
            if thought and rest in (thought, thought + cached):
                out += thought
            if cached and (rest in (cached, thought + cached) and rest != thought or cached > incoming):
                incoming += cached
            row.update(input=incoming, output=out, cache=cached, reasoning=thought)
        else:
            details = usage.get("completion_tokens_details", usage.get("output_tokens_details"))
            if row["reasoning"] is None and type(details) is dict:
                row["reasoning"] = count(details.get("reasoning_tokens"))
            if row["reasoning"] is None:
                row["reasoning"] = count(usage.get("reasoning_output_tokens"))

    def finish(self, result):
        try:
            self.row.update(result=result, ms=int(1000 * (time.monotonic() - self.start)))
            line = (json.dumps(self.row) + "\n").encode("ascii")
            path = self.run.folder / time.strftime("%Y-%m.jsonl", time.gmtime(self.row["ts"]))
            with self.run.lock:
                self.run.folder.mkdir(mode=0o700, exist_ok=True)
                file = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
                try:
                    os.write(file, line)  # one write, because two runs may append at once
                finally:
                    os.close(file)
        except Exception as error:  # noqa: BLE001
            log.warning("AI usage not recorded: %s", type(error).__name__)
