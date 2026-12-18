"""The optional passcode: comparing it, and locking out repeated wrong guesses."""

from __future__ import annotations

import hmac
import time
from urllib.parse import unquote

from .const import LOCK_SECONDS, LOCK_TRIES, LOCK_TRIES_ALL

OK = "ok"
MISSING = "missing"
WRONG = "wrong"
LOCKED = "locked"


class PasscodeGuard:
    """Remembers recent wrong guesses. Held in memory only, so a Home Assistant restart clears it."""

    def __init__(self) -> None:
        self._wrong: list[tuple[float, str]] = []

    def check(self, expected: str, sent: str | None, address: str) -> str:
        """sent is the request header, percent-encoded by the page so any character survives."""
        if not expected:
            return OK
        now = time.monotonic()
        self._wrong = [(t, a) for t, a in self._wrong if now - t < LOCK_SECONDS]
        if (
            len(self._wrong) >= LOCK_TRIES_ALL
            or sum(a == address for _, a in self._wrong) >= LOCK_TRIES
        ):
            return LOCKED
        if not sent:
            return MISSING
        if hmac.compare_digest(unquote(sent).encode(), expected.encode()):
            self._wrong = [(t, a) for t, a in self._wrong if a != address]
            return OK
        self._wrong.append((now, address))
        return WRONG
