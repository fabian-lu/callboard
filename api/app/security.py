"""Password hashing, opaque tokens, and a small in-memory rate limiter."""
from __future__ import annotations

import hashlib
import secrets
import threading
import time
from collections import deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException

_ph = PasswordHasher()
_DUMMY = _ph.hash("timing-equaliser-not-a-real-password")
MIN_PASSWORD = 10


def hash_password(pw: str) -> str:
    return _ph.hash(pw)


def verify_password(hashed: str | None, pw: str) -> bool:
    """Constant-ish time: verifies against a dummy hash when there is no user."""
    try:
        return _ph.verify(hashed or _DUMMY, pw) and hashed is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(hashed: str) -> bool:
    try:
        return _ph.check_needs_rehash(hashed)
    except InvalidHashError:
        return True


def check_password_strength(pw: str) -> None:
    if len(pw) < MIN_PASSWORD:
        raise HTTPException(400, f"Password must be at least {MIN_PASSWORD} characters long.")
    if not pw.strip():
        raise HTTPException(400, "Password must not be only spaces.")


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


class RateLimiter:
    """Sliding window per key. Process-local: with several workers each enforces its own window.

    Parameters
    ----------
    max_keys : int, optional
        Memory cap. When more keys are stored, keys whose window has passed are dropped; if that is not
        enough, the least recently hit keys are dropped until a fifth of the cap is free again.
    """

    def __init__(self, max_keys: int = 50_000):
        self.max_keys = max_keys
        self._hits: dict[str, deque] = {}
        self._windows: dict[str, float] = {}  # key -> window of its last hit, to tell stale keys apart
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window: float) -> bool:
        """Record a hit for `key`.

        Parameters
        ----------
        key : str
            What is limited, e.g. ``"auth:<ip>:<email>"``.
        limit : int
            Hits allowed within `window`.
        window : float
            Length of the sliding window in seconds.

        Returns
        -------
        bool
            False if this hit is over the limit (it is then not recorded), True otherwise.
        """
        now = time.monotonic()
        with self._lock:
            q = self._hits.setdefault(key, deque())
            self._windows[key] = window
            while q and q[0] <= now - window:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            if len(self._hits) > self.max_keys:
                self._evict(now)
            return True

    def _evict(self, now: float) -> None:
        """Drop keys whose window has passed; then, if still over the cap, the least recently hit keys."""
        for k in [k for k, q in self._hits.items() if not q or q[-1] <= now - self._windows.get(k, 0.0)]:
            self._drop(k)
        if len(self._hits) > self.max_keys:
            keep = self.max_keys - self.max_keys // 5
            for k in sorted(self._hits, key=lambda k: self._hits[k][-1])[:len(self._hits) - keep]:
                self._drop(k)

    def _drop(self, key: str) -> None:
        self._hits.pop(key, None)
        self._windows.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._windows.clear()


limiter = RateLimiter()


def rate_limit(key: str, limit: int, window: float, message: str = "Too many requests. Please wait a moment and try again.") -> None:
    if not limiter.hit(key, limit, window):
        raise HTTPException(429, message)
