"""Optional research agent: a vendor CLI's OAuth login (Codex, Claude, agy) or an API key of Bot Hub (DeepSeek, Gemini).

The agent only finds pages and quotes them. It never decides, writes files or runs
commands: callers re-open every page and check each quote before using anything.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

# Only what a CLI needs to start and find its own login. API keys, gateway addresses and
# unrelated secrets stay out: some would silently replace the OAuth subscription.
ENVIRONMENT = set('PATH PATHEXT HOME USER LOGNAME USERNAME USERPROFILE HOMEDRIVE HOMEPATH SHELL LANG '
                  'LANGUAGE TERM TZ TMPDIR TEMP TMP SYSTEMROOT SYSTEMDRIVE WINDIR COMSPEC APPDATA '
                  'LOCALAPPDATA PROGRAMDATA PROGRAMFILES CODEX_HOME CLAUDE_CONFIG_DIR '
                  'XDG_CONFIG_HOME XDG_DATA_HOME XDG_CACHE_HOME XDG_STATE_HOME XDG_RUNTIME_DIR '
                  'DBUS_SESSION_BUS_ADDRESS HTTP_PROXY HTTPS_PROXY NO_PROXY SSL_CERT_FILE '
                  'SSL_CERT_DIR NODE_EXTRA_CA_CERTS'.split())
LOGIN = {'codex': 'codex login --device-auth', 'claude': 'claude auth login', 'agy': 'agy',
         'deepseek': 'save the key again in Bot Hub', 'gemini': 'save the key again in Bot Hub'}


class AgentUnavailable(RuntimeError):
    """No configured vendor could answer; the message is safe to show."""


def _codex(folder, item, schema, prompt):
    (folder / 'schema.json').write_text(json.dumps(schema), 'utf-8')
    args = ['codex', 'exec', '--skip-git-repo-check', '--ephemeral', '--ignore-user-config',
            '--ignore-rules', '--sandbox', 'read-only', '--disable', 'shell_tool',
            '--disable', 'apps', '-c', 'web_search="live"', '--color', 'never',
            '--json', '--output-schema', 'schema.json', '--output-last-message', 'answer.json']
    if item.get('model'):
        args += ['--model', item['model']]
    if item.get('effort'):
        args += ['-c', f'model_reasoning_effort="{item["effort"]}"']
    return args + ['-'], prompt


def _claude(folder, item, schema, prompt):
    args = ['claude', '--print', '--output-format', 'json', '--json-schema', json.dumps(schema),
            '--restricted', '--tools', 'WebSearch,WebFetch', '--allowedTools', 'WebSearch,WebFetch',
            '--permission-mode', 'dontAsk', '--strict-mcp-config', '--no-session-persistence']
    if item.get('model'):
        args += ['--model', item['model']]
    if item.get('effort'):
        args += ['--effort', item['effort']]
    return args, prompt


def _agy(folder, item, schema, prompt):
    # agy does not show the schema to the model, so the prompt carries it as well.
    prompt += '\n\nReply with JSON only, matching this schema:\n' + json.dumps(schema)
    args = ['agy', '--no-server', '--mode', 'plan', '--sandbox', '--disable-slash-commands', '--output-format',
            'json', '--json-schema', json.dumps(schema)]
    if item.get('model'):
        args += ['--model', item['model']]
    # An id such as gemini-4-hydrogen-high fixes the level itself; agy refuses a second one.
    if item.get('effort') and not re.search(r'-(?:low|medium|high|xhigh|max)$', item.get('model') or ''):
        args += ['--effort', item['effort']]
    return args + ['--print', prompt], ''


def _paid(folder, item, schema, prompt):
    try:
        from agentfleet_common import paid
    except ImportError:
        raise FileNotFoundError('common/src is not on PYTHONPATH') from None
    prompt += '\n\nReply with JSON only, matching this schema:\n' + json.dumps(schema)
    model = item.get('model') or {'deepseek': 'deepseek-flash', 'gemini': 'gemini-4-hydrogen'}[item['vendor']]
    return [sys.executable, paid.__file__, item['vendor'], model, item.get('effort') or '', 'web'], prompt


VENDORS = {'codex': _codex, 'claude': _claude, 'agy': _agy, 'deepseek': _paid, 'gemini': _paid}


def _answer(folder, output):
    saved = folder / 'answer.json'
    if saved.exists():
        return json.loads(saved.read_text('utf-8'))
    reply = json.loads(output)
    if not isinstance(reply, dict):
        raise ValueError('no structured answer')
    if reply.get('is_error') or reply.get('status') == 'ERROR':
        raise ValueError(str(reply.get('error') or reply.get('result'))[:200])
    for key in ('structured_output', 'response', 'result'):
        value = reply.get(key)
        if isinstance(value, str) and value.strip():
            value = json.loads(value.strip().removeprefix('```json').removesuffix('```'))
        if isinstance(value, dict):
            return value
    raise ValueError('no structured answer')


def _shaped(answer, schema):
    """The callers rely on every required key holding a list."""
    if not isinstance(answer, dict) or not all(
            isinstance(answer.get(key), list) for key in schema.get('required', [])):
        raise ValueError('the answer does not follow the requested format')
    return answer


def recorder(data, run_id):
    """Keeps what each call used for the cost page of Bot Hub. Without common/src on PYTHONPATH it stays unknown."""
    try:
        from agentfleet_common.usage import Local
    except ImportError:
        return None
    return Local('deals', run_id, Path(data) / 'ai-usage')


def _logins(vendor):
    """The module that knows the accounts of a subscription vendor, None for a paid key or without common/src."""
    if VENDORS[vendor] is _paid:
        return None
    try:
        from agentfleet_common import logins
    except ImportError:
        return None
    return logins


class Agent:
    """Try the configured vendors in order: [{"vendor", "model", "effort"}].

    A vendor with several accounts in Bot Hub is asked again with the next one when an account is out of quota."""

    def __init__(self, vendors, timeout=900, total=2400, run=subprocess.run, log=print, telemetry=None, usage=None):
        self.telemetry, self.usage = telemetry, usage  # the Listener's record, or the bot's own
        unknown = [item.get('vendor') for item in vendors if item.get('vendor') not in VENDORS]
        if unknown:
            raise ValueError(f'unknown agent vendor: {unknown}')
        self.vendors, self.timeout, self.run, self.log = vendors, timeout, run, log
        self.used, self.left = None, total  # seconds left for all calls of this run

    def _turns(self, failures):
        """Each vendor once, and again with its next account as long as `again` is set."""
        for item in self.vendors:
            name, model = item['vendor'], item.get('model') or ''
            logins = None if self.telemetry else _logins(name)  # the Listener assigns accounts itself
            accounts = logins.ready(name, model) if logins else ['main']
            if not accounts:
                failures.append(f'{name}: every account is out of quota or signed out')
                self.log('agent ' + failures[-1])
            for account in accounts:
                self.again = False
                yield item, account, logins
                if not self.again:
                    break

    def ask(self, prompt, schema):
        failures = []
        for item, account, logins in self._turns(failures):
            name = item['vendor']
            if self.left < 30:
                failures.append(f'{name}: no time left in this run')
                continue
            limit, begun = min(self.timeout, self.left), time.monotonic()
            env = {key: value for key, value in os.environ.items()
                   if key.upper() in ENVIRONMENT or key.startswith('LC_')}
            if logins:
                env.update(logins.env(name, account))
            with tempfile.TemporaryDirectory(prefix='deals-agent-') as temporary:
                folder = Path(temporary)
                try:
                    args, stdin = VENDORS[name](folder, item, schema, prompt)
                except FileNotFoundError:
                    failures.append(f'{name}: not installed')
                    self.log('agent ' + failures[-1])
                    continue
                args[0] = shutil.which(args[0]) or args[0]
                managed, recorder = bool(self.telemetry), self.telemetry or self.usage
                attempt = recorder.attempt("research", item) if recorder else None
                result, done = "error", None
                try:
                    done = self.run(args, input=stdin, cwd=folder, env=env, capture_output=True,
                                    text=True, encoding='utf-8', timeout=limit)
                    if attempt:
                        for line in (done.stdout.splitlines() if name == "codex" else [done.stdout]):
                            try:
                                envelope = json.loads(line)
                            except ValueError:
                                continue
                            if name != "codex" or isinstance(envelope, dict) and envelope.get("type") == "turn.completed":
                                attempt.observe(envelope)
                    if done.returncode and (name == 'codex' or not done.stdout.lstrip().startswith('{')):
                        raise ValueError(f'exit code {done.returncode}; try: {LOGIN[name]}')
                    answer = _shaped(_answer(folder, done.stdout), schema)
                except FileNotFoundError:
                    failures.append(f'{name}: not installed')
                except subprocess.TimeoutExpired:
                    result = "timeout"
                    failures.append(f'{name}: no answer in {limit:.0f} s')
                except (ValueError, OSError) as error:
                    failures.append(f'{name}: invalid response' if managed else f'{name}: {error}')
                    hint = str(error)
                    if logins and done and done.returncode:  # with exit code 0 the output is an answer that quotes pages
                        hint += f' {done.stderr} {done.stdout[-4000:]}'
                    if logins and (why := logins.reason(hint)):
                        logins.rest(name, account, item.get('model') or '', why, hint)
                        self.again = True
                else:
                    result = "ok"
                    observed = attempt.row["model"] if managed else item.get("model")
                    self.used = {'vendor': name, 'model': observed or 'Chưa xác định'}
                    return answer
                finally:
                    if attempt:
                        attempt.finish(result)
                    self.left -= time.monotonic() - begun
            self.log('agent ' + failures[-1])
        raise AgentUnavailable('; '.join(failures) or 'no vendor configured')
