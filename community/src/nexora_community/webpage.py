"""The text of a public web page, so that a source can be compared with what a model says it states.

A plain request comes first. What that cannot read is opened in the Firefox window of Nexora Deals: an empty profile, robots.txt
respected, and a page that refuses or shows a challenge stays unread. The links come from a model and from strangers' pages, so
only https on a public address is opened.
"""

from __future__ import annotations

import html
import http.client
import ipaddress
import json
import re
import socket
import ssl
import subprocess
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urljoin, urlsplit

from agentfleet_common.ai_transport import PinnedHTTPS, resolve
from agentfleet_common.trends import links

KINDS = ("text/html", "application/xhtml+xml", "text/plain")
SECONDS, SIZE, HOPS = 15, 2_000_000, 4  # for a page with its redirects
PDF_SIZE, PDF_PAGES = 15_000_000, "60"
PART = 1200  # characters
CUT = " […]"  # ends a page that was too long, so that a missing fact proves nothing
FEWEST = 200  # characters; a page that needs JavaScript or a login says next to nothing
PATH_SAFE = "/?&=%:@!$'()*+,;~-._[]"
WINDOW = threading.Lock()  # one window for all topics of a run
_firefox = None
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SourceReader/1.0)",
           "Accept": "text/html,application/pdf;q=0.9,text/plain;q=0.9", "Accept-Encoding": "identity"}


def readable(page: str) -> str:
    page = re.sub(r"<!--.*?-->|<(script|style|svg|noscript|template)\b.*?</\1\s*>", " ", page, flags=re.S | re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", page)).split())


def _pdf(raw: bytes) -> str:
    """Poppler reads it in a process of its own with a time limit, because the file comes from a stranger."""
    done = subprocess.run(["pdftotext", "-q", "-l", PDF_PAGES, "-", "-"], input=raw, capture_output=True, timeout=10)
    return " ".join(done.stdout.decode("utf-8", "replace").split())


def _public(url: str) -> str:
    """The network address of a public https page. ValueError for every other link."""
    part = urlsplit(url)
    if not links([url]) or part.port not in (None, 443):
        raise ValueError("not a public page")
    addresses = [item[4][0] for item in resolve(part.hostname)]
    if any(not ipaddress.ip_address(one).is_global for one in addresses):
        raise ValueError("not a public page")
    return addresses[0]


def _get(url: str, left: float) -> tuple[str, str]:
    """The text of the page, or the address it sends to."""
    address, part = _public(url), urlsplit(url)
    connection = PinnedHTTPS(part.hostname, address, left)
    connection.connect()
    upstream = connection.sock

    def stop():  # the timeout of a socket starts again with every byte
        try:
            upstream.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
    watchdog = threading.Timer(left, stop)
    watchdog.daemon = True
    watchdog.start()
    try:
        connection.request("GET", quote((part.path or "/") + (f"?{part.query}" if part.query else ""), safe=PATH_SAFE), headers=HEADERS)
        reply = connection.getresponse()
        if reply.status in (301, 302, 303, 307, 308):
            return "", urljoin(url, reply.getheader("Location") or "")
        kind = reply.headers.get_content_type()
        if reply.status == 200 and kind == "application/pdf":
            return _pdf(reply.read(PDF_SIZE)), ""
        if reply.status != 200 or kind not in KINDS:
            raise ValueError("no readable page")
        raw = reply.read(SIZE)
        try:
            return readable(raw.decode(reply.headers.get_content_charset() or "utf-8", "replace")), ""
        except LookupError:
            return readable(raw.decode("utf-8", "replace")), ""
    finally:
        watchdog.cancel()
        connection.close()


def text(url: str) -> str:
    """What the page says, or '' when it cannot be read."""
    end = time.monotonic() + SECONDS
    try:
        for _ in range(HOPS):
            left = end - time.monotonic()
            if left <= 0:
                return ""
            found, url = _get(url, left)
            if not url:
                return found if len(found) >= FEWEST else ""
    except (OSError, ValueError, http.client.HTTPException, ssl.SSLError, subprocess.SubprocessError):
        pass
    return ""


def _wait(seconds: float) -> None:
    if seconds > 6:
        raise ValueError("the site asks for a long pause")
    time.sleep(seconds)


def watched(urls: list[str], seconds: float) -> dict[str, str]:
    """What a visitor sees on these pages, one after the other, as far as the time goes."""
    global _firefox
    end, found = time.monotonic() + seconds, {}
    try:
        from nexora_deals.browser import Browser, BrowserUnavailable
        from nexora_deals.fetch import FetchError
    except ImportError:  # deals/src is not on PYTHONPATH
        return found
    for url in urls:
        if not WINDOW.acquire(timeout=max(0, end - time.monotonic())):
            break
        try:
            if time.monotonic() >= end:
                break
            _public(url)
            _firefox = _firefox or Browser(delay=1.0, timeout=8, sleep=_wait)
            plain = quote(url, safe=PATH_SAFE + "#")
            _firefox.page(plain)
            _public(_firefox.run_script("return location.href"))  # where its redirects ended
            seen = " ".join(_firefox.texts.pop(plain, "").split())
            # Firefox shows a PDF one page at a time, so its text would be a small part of the file.
            if len(seen) >= FEWEST and _firefox.run_script("return document.contentType") in KINDS:
                found[url] = seen
        except BrowserUnavailable as error:
            print(json.dumps(dict(event="browser_unavailable", error=str(error)[:200])), flush=True)
            break
        except (FetchError, ValueError, OSError):
            continue
        finally:
            WINDOW.release()
    return found


def close() -> None:
    global _firefox
    with WINDOW:
        if _firefox:
            _firefox.close(final=True)
        _firefox = None


def _marks(text: str) -> set[str]:
    """What stays the same in every language: numbers, whatever separates their digits, and names in plain letters."""
    return {re.sub(r"\D", "", one) for one in re.findall(r"\d[\d.,]*\d", text)} | set(re.findall(r"(?<![^\W\d_])[a-z]{4,}(?![^\W\d_])", text.lower()))


def excerpt(page: str, about: str, size: int) -> str:
    """At most `size` bytes of a long page: its start and the parts that share the rarest numbers and names with `about`."""
    parts = [page[at:at + PART + 200] for at in range(0, len(page), PART)]  # they overlap, so that no sentence is lost between two
    marks = [_marks(part) & _marks(about) for part in parts]
    spread = Counter(mark for found in marks for mark in found)
    ranked = sorted(range(len(parts)), key=lambda i: (i > 0, -sum(1 / spread[mark] for mark in marks[i]), i))
    chosen, left = [], size - len(CUT.encode())
    for i in ranked:
        cost = len((parts[i] + CUT).encode("utf-8"))
        if cost <= left:
            chosen.append(i)
            left -= cost
    if not chosen:
        return page.encode("utf-8")[:max(0, size - len(CUT.encode()))].decode("utf-8", "ignore") + CUT
    return CUT.join(parts[i] for i in sorted(chosen)) + CUT


def texts(urls, size: int, seconds: float = 60, about: dict[str, str] | None = None) -> dict[str, str]:
    """The pages that could be read, together at most `size` bytes. `seconds` is for those that need the browser.

    Of a page that is too long it keeps what fits `about`, the text to look for on each page.
    """
    urls = list(dict.fromkeys(urls))
    with ThreadPoolExecutor(8) as pool:
        found = {url: page for url, page in zip(urls, pool.map(text, urls)) if page}
    if missing := [url for url in urls if url not in found]:
        found |= watched(missing, seconds)
    kept, left = {}, size
    for done, (url, page) in enumerate(sorted(found.items(), key=lambda one: len(one[1]))):  # short pages leave their share to long ones
        share = left // (len(found) - done)
        kept[url] = page if len(page.encode("utf-8")) <= share else excerpt(page, (about or {}).get(url, ""), share)
        left -= len(kept[url].encode("utf-8"))
    return kept
