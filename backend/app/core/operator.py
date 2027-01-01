"""One check for the operator token, with a pause after repeated wrong tokens (the token can be short, so guessing must be slow)."""
from __future__ import annotations

import hmac
import time

MAX_WRONG, PAUSE_S = 5, 60.0


class OperatorDenied(Exception):
    def __init__(self, reason: str, paused: bool = False):
        super().__init__(reason)
        self.paused = paused


class OperatorGuard:
    def __init__(self) -> None:
        self._wrong: dict[str, list[float]] = {}

    def check(self, given: str | None, expected: str, who: str) -> None:
        """Raise OperatorDenied unless `given` is the token. `who` is the caller (address or channel) being counted."""
        now = time.monotonic()
        recent = [t for t in self._wrong.get(who, []) if now - t < PAUSE_S]
        if len(recent) >= MAX_WRONG:
            raise OperatorDenied(f"too many wrong operator tokens: wait {PAUSE_S - (now - recent[0]):.0f} s", paused=True)
        if not expected or not hmac.compare_digest((given or "").encode(), expected.encode()):
            self._wrong[who] = recent + [now]
            raise OperatorDenied("operator authorisation failed (invalid operator token)")
        self._wrong.pop(who, None)


guard = OperatorGuard()
