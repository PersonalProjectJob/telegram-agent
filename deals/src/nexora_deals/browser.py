"""Read pages in a real Firefox window, driven through the standard WebDriver protocol.

The window opens on a private virtual screen (Xvfb), or on the desktop when asked. Either way it has
an empty temporary profile: it never touches the open browser, the cookies or the logins of the
person using the machine. The browser follows
the same rules as the HTTP client: robots.txt, pauses per host, and a stop when a site refuses.
"""
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .fetch import Blocked, Client, FetchError, RateLimited

ELEMENT = 'element-6066-11e4-a52e-4f735466cecf'
CAPABILITIES = {'capabilities': {'alwaysMatch': {
    'browserName': 'firefox', 'pageLoadStrategy': 'eager', 'unhandledPromptBehavior': 'dismiss',
    'timeouts': {'pageLoad': 45_000, 'script': 20_000},
    'moz:firefoxOptions': {'prefs': {
        'permissions.default.desktop-notification': 2, 'permissions.default.geo': 2,
        'permissions.default.image': 2,  # pictures are never read; skipping them spares the sites
        'media.autoplay.default': 5, 'browser.download.folderList': 2,
        'datareporting.policy.dataSubmissionEnabled': False,
        'app.shield.optoutstudies.enabled': False}}}}}
# `text` is what a visitor can see; hidden elements are not part of innerText.
SNAPSHOT = '''const entry = performance.getEntriesByType('navigation')[0];
return {html: document.documentElement.outerHTML, text: document.body ? document.body.innerText : '',
        url: location.href, state: document.readyState, status: entry ? entry.responseStatus : 0};'''
CHALLENGE = re.compile(r'_cf_chl_opt|<title>\s*(?:Just a moment|Access denied|Attention required)|'
                       r'px-captcha|captcha-delivery\.com', re.I)


class BrowserUnavailable(Blocked):
    """The browser did not start or was lost: every source must stop and say so."""


class Browser(Client):
    """A Client whose page() is read by Firefox. robots.txt and public APIs stay plain HTTP."""

    def __init__(self, *args, settle=1.0, desktop=False, **options):
        super().__init__(*args, **options)
        self.desktop = desktop  # show the window to the person logged in on this machine
        self.settle, self.process, self.folder, self.base = settle, None, None, ''
        self.window = threading.RLock()  # one window, used by one source at a time
        self.texts, self.version, self.problem = {}, '', ''
        self.official = {}  # merchant pages already read in this run, shared by the sources

    def _call(self, method, path, body=None, timeout=60):
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data=data, method=method,
                                         headers={'Content-Type': 'application/json'})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as reply:
                return json.load(reply)['value']
        except urllib.error.HTTPError as error:
            try:
                name = json.load(error)['value']['error']
            except (ValueError, KeyError, TypeError):
                name = f'HTTP {error.code}'
            lost = name in ('invalid session id', 'no such window')
            raise (BrowserUnavailable if lost else FetchError)(f'browser: {name}') from None
        except (OSError, ValueError) as error:
            raise BrowserUnavailable(f'browser: {type(error).__name__}') from None

    def _ready(self):
        """Start on first use; a failed start is remembered, not repeated for every page."""
        if self.problem:
            raise BrowserUnavailable(self.problem)
        if not self.process:
            try:
                self.start()
            except BrowserUnavailable as error:
                self.problem = str(error)
                raise

    def start(self):
        needed = ('geckodriver',) if self.desktop else ('xvfb-run', 'geckodriver')
        missing = [name for name in needed if not shutil.which(name)]
        if missing:
            raise BrowserUnavailable(f'browser: {", ".join(missing)} not installed')
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            port = probe.getsockname()[1]
        env = {key: value for key, value in os.environ.items()
               if key not in ('WAYLAND_DISPLAY', 'DISPLAY', 'XAUTHORITY')}
        if self.desktop:
            runtime = Path(f'/run/user/{os.getuid()}')
            screens = sorted(item.name for item in runtime.glob('wayland-*') if item.is_socket())
            if not screens:
                raise BrowserUnavailable('browser: nobody is logged in to the desktop of this machine')
            env |= {'XDG_RUNTIME_DIR': str(runtime), 'WAYLAND_DISPLAY': screens[0], 'MOZ_ENABLE_WAYLAND': '1'}
        else:
            env |= {'MOZ_ENABLE_WAYLAND': '0', 'DISABLE_WAYLAND': '1'}
        # Ubuntu's Firefox is a snap: it cannot read a display key kept in /tmp, and it picks
        # Wayland (the real desktop) unless DISABLE_WAYLAND is set.
        shared = Path.home() / 'snap/firefox/common'
        self.folder = tempfile.mkdtemp(prefix='deals-', dir=shared if shared.is_dir() else None)
        screen = [] if self.desktop else [
            'xvfb-run', '-a', '-f', self.folder + '/xauth', '-s', '-screen 0 1366x900x24 -nolisten tcp']
        self.process = subprocess.Popen(
            [*screen, 'geckodriver', '--host', '127.0.0.1', '--port', str(port)],
            env=env, start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.base = f'http://127.0.0.1:{port}'
        try:
            for _ in range(60):
                try:
                    if self._call('GET', '/status', timeout=5)['ready']:
                        break
                except FetchError:
                    pass
                if self.process.poll() is not None:
                    break
                time.sleep(0.5)
            session = self._call('POST', '/session', CAPABILITIES, timeout=120)
        except FetchError as error:
            self.close()
            raise BrowserUnavailable(f'{error}; Firefox did not start') from None
        self.version = session['capabilities'].get('browserVersion', '')
        self.base += '/session/' + session['sessionId']
        return self

    def close(self, final=False):
        """Close the window; it opens again on the next page unless this was the final close."""
        if final:
            self.problem = 'browser: closed'
        if not self.process:
            return
        if '/session/' in self.base:
            try:
                self._call('DELETE', '', timeout=20)
            except FetchError:
                pass
        try:
            os.killpg(self.process.pid, signal.SIGTERM)  # only the group started above
            self.process.wait(10)
        except ProcessLookupError:
            pass
        except subprocess.TimeoutExpired:
            os.killpg(self.process.pid, signal.SIGKILL)
        shutil.rmtree(self.folder, ignore_errors=True)
        self.process, self.base = None, ''

    def run_script(self, script, *args):
        return self._call('POST', '/execute/sync', {'script': script, 'args': list(args)})

    def _snapshot(self):
        for _ in range(10):  # "complete" means scripts have loaded; slow adverts must not block
            seen = self.run_script(SNAPSHOT)
            if seen['state'] == 'complete':
                break
            time.sleep(0.5)
        time.sleep(self.settle)
        return self.run_script(SNAPSHOT)

    def page(self, url):
        """Open a page in the window and return its HTML after scripts have run."""
        if url.endswith('.xml'):
            return super().page(url)  # data for programs, not a page
        if not re.fullmatch(r'https?://[^\s/]+\S*', url) or not url.isascii():
            raise FetchError('not a usable web address')
        robots = self.robots(url)
        if not robots.allows(url):
            raise Blocked(f'robots.txt disallows {url}')
        host = urllib.parse.urlsplit(url).netloc
        wait = self._next.get(host, 0) - time.monotonic()
        if wait > 0:
            self.sleep(wait)
        with self.window:
            self._ready()
            try:
                # Leaving the old page first makes "#part" addresses load instead of only scroll.
                self._call('POST', '/url', {'url': 'about:blank'})
                self._call('POST', '/url', {'url': url})
                seen = self._snapshot()
            finally:
                self._next[host] = time.monotonic() + max(self.delay, robots.delay)
        if seen['status'] in (401, 403, 407, 451) or CHALLENGE.search(seen['html']):
            raise Blocked(f'{host}: access refused or challenge page')
        if seen['status'] == 429:
            raise RateLimited(f'{host}: HTTP 429')
        if seen['status'] >= 400:
            raise FetchError(f'{host}: HTTP {seen["status"]}')
        self.texts[url] = seen['text']
        return seen['html']

    def visit(self, url):
        """Final address, visible text and offer-page links of a merchant's page."""
        with self.window:
            self.page(url)
            links = self.run_script(
                "return [...document.querySelectorAll('a[href]')].filter(item => /^(coupons?|promo(tion)?s?"
                "( codes?)?|offers?|deals?|special offers?|current offers?|sales?( & offers)?)$/i"
                ".test(item.innerText.trim())).map(item => item.href)")
            return self.run_script('return location.href'), self.texts[url], links

    def popup(self, url, start):
        """Text of the dialog that a page opens by itself for this address, or ''."""
        with self.window:
            self.page(url)
            texts = self.run_script("return [...document.querySelectorAll('[role=dialog],dialog,"
                                    "[class*=odal]')].map(item => item.innerText)")
        return next((text for text in texts if text.startswith(start)), '')
