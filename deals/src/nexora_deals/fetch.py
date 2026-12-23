"""Polite HTTP client: robots.txt, per-host delay, Retry-After, no challenge bypass."""
import gzip
import http.client
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

# Generic on purpose: never identify the operator or project to third parties.
USER_AGENT = 'USDealsCrawler/1.0'
MAX_BYTES = 12_000_000
MAX_WAIT = 120  # longer waits end the source instead of blocking the run


class FetchError(RuntimeError):
    """The page could not be read; the message is safe to show in a report."""


class Blocked(FetchError):
    """The site refuses automated access. Callers must stop, not work around it."""


class RateLimited(Blocked):
    """The site asked for a pause that is too long, or repeated the request to slow down."""


def _seconds(header):
    """Retry-After as seconds, from either allowed format; None when absent or unreadable."""
    if re.fullmatch(r'[0-9]{1,9}', header.strip()):
        return float(header)
    try:
        moment = parsedate_to_datetime(header)
        moment = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
        return max(0.0, (moment - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


def _pattern(path):
    anchored = path.endswith('$')
    body = '.*'.join(re.escape(part) for part in path.rstrip('$').split('*'))
    return re.compile(body + ('$' if anchored else ''))


class Robots:
    """Longest-match rules (RFC 9309); urllib.robotparser ignores wildcards."""

    def __init__(self, text, agent=USER_AGENT):
        token = agent.split('/')[0].lower()
        groups, names, reading_names = {}, [], False
        for raw in text.splitlines():
            key, sep, value = raw.split('#', 1)[0].partition(':')
            if not sep:
                continue
            key, value = key.strip().lower(), value.strip()
            if key == 'user-agent':
                if not reading_names:
                    names = []
                names.append(value.lower())
                reading_names = True
                groups.setdefault(value.lower(), {'rules': [], 'delay': 0.0})
            elif key in ('allow', 'disallow', 'crawl-delay'):
                reading_names = False
                for name in names:
                    if key == 'crawl-delay':
                        try:
                            groups[name]['delay'] = float(value)
                        except ValueError:
                            pass
                    elif value:
                        groups[name]['rules'].append((len(value), key == 'allow', _pattern(value)))
        group = groups.get(token) or groups.get('*') or {'rules': [], 'delay': 0.0}
        self.rules, self.delay = group['rules'], group['delay']

    def allows(self, url):
        parts = urllib.parse.urlsplit(url)
        path = (parts.path or '/') + ('?' + parts.query if parts.query else '')
        hits = [(size, allow) for size, allow, rule in self.rules if rule.match(path)]
        return max(hits)[1] if hits else True


class Client:
    def __init__(self, delay=2.0, timeout=30, opener=None, sleep=time.sleep):
        self.delay, self.timeout, self.sleep = delay, timeout, sleep
        self._open = opener or urllib.request.urlopen
        self._robots, self._next, self._locks = {}, {}, {}
        self._guard = threading.Lock()

    def _host_lock(self, host):
        with self._guard:
            return self._locks.setdefault(host, threading.Lock())

    def _request(self, url, data=None, accept='*/*'):
        """Return (status, content type, bytes); one retry on 429/5xx/network errors."""
        if not re.fullmatch(r'https?://[^\s/]+\S*', url) or not url.isascii():
            raise FetchError('not a usable web address')
        host = urllib.parse.urlsplit(url).netloc
        with self._host_lock(host):
            for attempt in (1, 2):
                wait = self._next.get(host, 0) - time.monotonic()
                if wait > MAX_WAIT:
                    raise RateLimited(f'{host}: asked to wait {wait:.0f} s')
                if wait > 0:
                    self.sleep(wait)
                robots = self._robots.get(host)
                request = urllib.request.Request(url, data=data, headers={
                    'User-Agent': USER_AGENT, 'Accept': accept, 'Accept-Encoding': 'gzip'})
                retry_after, asked = 5.0, 0.0
                try:
                    with self._open(request, timeout=self.timeout) as reply:
                        body = reply.read(MAX_BYTES + 1)
                        if len(body) > MAX_BYTES:
                            raise FetchError(f'{host}: response too large')
                        if body[:2] == b'\x1f\x8b':
                            body = gzip.decompress(body)
                        return reply.status, reply.headers.get('Content-Type', ''), body
                except urllib.error.HTTPError as error:
                    if error.code in (401, 403, 407, 451):
                        raise Blocked(f'{host}: HTTP {error.code}, access refused') from None
                    if error.code != 429 and error.code < 500:
                        raise FetchError(f'{host}: HTTP {error.code}') from None
                    header = error.headers.get('Retry-After', '') if error.headers else ''
                    told = _seconds(header or '')
                    if told is not None:
                        retry_after = asked = told
                    limited = error.code == 429
                    problem = f'{host}: HTTP {error.code}'
                except (OSError, EOFError, http.client.HTTPException, zlib.error) as error:
                    limited = False
                    problem = f'{host}: {type(error).__name__}'
                finally:
                    gap = max(self.delay, robots.delay if robots else 0, asked)
                    self._next[host] = time.monotonic() + gap
                if attempt == 2 or retry_after > MAX_WAIT:
                    raise (RateLimited if limited else FetchError)(problem)
                if not asked:  # a stated wait is already part of the gap above
                    self.sleep(retry_after)

    def robots(self, url):
        parts = urllib.parse.urlsplit(url)
        if parts.netloc not in self._robots:
            try:
                body = self._request(f'{parts.scheme}://{parts.netloc}/robots.txt')[2]
                rules = Robots(body.decode('utf-8', 'replace'))
            except Blocked:
                raise
            except FetchError as error:
                if 'HTTP 4' not in str(error):
                    raise  # unreachable robots.txt means "do not crawl"
                rules = Robots('')
            self._robots[parts.netloc] = rules
        return self._robots[parts.netloc]

    def page(self, url):
        """Fetch a crawled HTML page, honouring robots.txt."""
        if not self.robots(url).allows(url):
            raise Blocked(f'robots.txt disallows {url}')
        text = self._request(url, accept='text/html')[2].decode('utf-8', 'replace')
        if '_cf_chl_opt' in text or '<title>Just a moment' in text:
            raise Blocked(f'{urllib.parse.urlsplit(url).netloc}: challenge page')
        return text

    def close(self, final=False):
        """Nothing to close; the browser client overrides this."""

    def api(self, url, data=None, accept='application/json'):
        """Call a public API intended for programs (Wikidata, Census, favicon)."""
        return self._request(url, data=data, accept=accept)
