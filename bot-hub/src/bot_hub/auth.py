"""Password hashing, sessions and login rate limiting."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path

N, R, P = 2**14, 8, 1
SESSION_SECONDS = 12 * 3600
CONFIRM_SECONDS = 15 * 60  # how long one entry of the password covers changes made in the same session
ATTEMPTS, WINDOW_SECONDS = 5, 300
MIN_LENGTH = 8


class Passes:
    """Signed links to one file each, for players that fetch without the sign-in of the page. Gone after a restart."""

    SECONDS = 3600

    def __init__(self, clock=time.time) -> None:
        self.secret, self.clock = secrets.token_bytes(32), clock

    def _sign(self, name: str, until: str) -> str:
        return hmac.new(self.secret, f"{until}:{name}".encode(), "sha256").hexdigest()

    def make(self, name: str) -> str:
        until = str(int(self.clock()) + self.SECONDS)
        return f"{until}.{self._sign(name, until)}"

    def valid(self, name: str, given: str) -> bool:
        until, _, signature = given.partition(".")
        return (until.isascii() and until.isdigit() and len(until) < 12 and self.clock() < int(until)
                and hmac.compare_digest(signature.encode("utf-8", "replace"), self._sign(name, until).encode()))


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8", "replace"), salt=salt, n=N, r=R, p=P, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f"scrypt${N}${R}${P}${salt.hex()}${_derive(password, salt).hex()}"


def load_password(path: Path) -> tuple[bytes, bytes] | None:
    """(salt, digest), or None when the file is absent or not one of ours."""
    try:
        parts = path.read_text(encoding="ascii").strip().split("$")
        if len(parts) != 6 or parts[:4] != ["scrypt", str(N), str(R), str(P)]:
            return None
        salt, digest = bytes.fromhex(parts[4]), bytes.fromhex(parts[5])
    except (OSError, ValueError):
        return None
    return (salt, digest) if len(salt) >= 16 and len(digest) == 32 else None


def verify_password(password: str, stored: tuple[bytes, bytes]) -> bool:
    return hmac.compare_digest(_derive(password, stored[0]), stored[1])


def write_password(path: Path, password: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp = tempfile.mkstemp(dir=path.parent, prefix=".password-")  # created 0600
    with os.fdopen(handle, "w", encoding="ascii") as out:
        out.write(hash_password(password) + "\n")
    os.chmod(temp, 0o600)
    os.replace(temp, path)


class Sessions:
    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._items: dict[str, float] = {}
        self._confirmed: dict[str, float] = {}
        self._lock = threading.Lock()

    def create(self) -> str:
        token = secrets.token_urlsafe(32)
        with self._lock:
            now = self._clock()
            self._items = {k: v for k, v in self._items.items() if v > now}
            while len(self._items) >= 100:
                del self._items[next(iter(self._items))]
            self._items[token] = now + SESSION_SECONDS
            self._confirmed = {k: v for k, v in self._confirmed.items() if v > now and k in self._items}
            self._confirmed[token] = now + CONFIRM_SECONDS  # the password was typed just now
        return token

    def confirm(self, token: str) -> None:
        with self._lock:
            if token in self._items:
                self._confirmed[token] = self._clock() + CONFIRM_SECONDS

    def confirmed(self, token: str) -> bool:
        with self._lock:
            return self._confirmed.get(token, 0) > self._clock()

    def valid(self, token: str) -> bool:
        with self._lock:
            return self._items.get(token, 0) > self._clock()

    def drop(self, token: str) -> None:
        with self._lock:
            self._items.pop(token, None)
            self._confirmed.pop(token, None)

    def reset_with_new(self) -> str:
        """Invalidate all existing sessions and issue one fresh session token."""
        token = secrets.token_urlsafe(32)
        with self._lock:
            self._items = {token: self._clock() + SESSION_SECONDS}
            self._confirmed = {token: self._clock() + CONFIRM_SECONDS}
        return token


class RateLimit:
    """At most ATTEMPTS failed logins per client address in the window."""

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._items: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def take(self, key: str) -> bool:
        """Reserve one attempt before the password is checked."""
        with self._lock:
            now = self._clock()
            self._items = {k: live for k, v in self._items.items() if (live := [t for t in v if now - t < WINDOW_SECONDS])}
            used = self._items.setdefault(key, [])
            if len(used) >= ATTEMPTS:
                return False
            used.append(now)
            return True

    def clear(self, key: str) -> None:
        with self._lock:
            self._items.pop(key, None)
