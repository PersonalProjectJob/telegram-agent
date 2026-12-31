"""The text of a public web page, so that a source can be compared with what a model says it states.

The links come from a model and from strangers' pages. Only https on a public address is opened, on every redirect too.
"""

from __future__ import annotations

import html
import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urljoin, urlsplit

from agentfleet_common.ai_transport import PinnedHTTPS, resolve
from agentfleet_common.trends import links

SECONDS, SIZE, HOPS = 15, 2_000_000, 4  # for a page with its redirects
HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0 Safari/537.36",
           "Accept": "text/html,text/plain;q=0.9", "Accept-Encoding": "identity"}


def readable(page: str) -> str:
    page = re.sub(r"<!--.*?-->|<(script|style|svg|noscript|template)\b.*?</\1\s*>", " ", page, flags=re.S | re.I)
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", page)).split())


def _get(url: str, left: float) -> tuple[str, str]:
    """The text of the page, or the address it sends to."""
    part = urlsplit(url)
    if not links([url]) or part.port not in (None, 443):
        raise ValueError("not a public page")
    addresses = [item[4][0] for item in resolve(part.hostname)]
    if any(not ipaddress.ip_address(one).is_global for one in addresses):
        raise ValueError("not a public page")
    connection = PinnedHTTPS(part.hostname, addresses[0], left)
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
        connection.request("GET", quote((part.path or "/") + (f"?{part.query}" if part.query else ""), safe="/?&=%:@!$'()*+,;~-._[]"), headers=HEADERS)
        reply = connection.getresponse()
        if reply.status in (301, 302, 303, 307, 308):
            return "", urljoin(url, reply.getheader("Location") or "")
        if reply.status != 200 or reply.headers.get_content_type() not in ("text/html", "application/xhtml+xml", "text/plain"):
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
                return found if len(found) >= 200 else ""  # a page that needs JavaScript or a login says next to nothing
    except (OSError, ValueError, http.client.HTTPException, ssl.SSLError):
        pass
    return ""


def texts(urls, size: int) -> dict[str, str]:
    """The pages that could be read, together at most `size` bytes."""
    urls = list(dict.fromkeys(urls))
    with ThreadPoolExecutor(8) as pool:
        found = {url: page for url, page in zip(urls, pool.map(text, urls)) if page}
    return {url: page.encode("utf-8")[:size // len(found)].decode("utf-8", "ignore") for url, page in found.items()}
