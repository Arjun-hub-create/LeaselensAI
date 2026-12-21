"""A small in-memory limiter for FAILED sign-ins.

Failures are counted three ways over a window: the same email from the same address, one address
whatever the email, and one email from any address. Unknown emails are counted exactly like real ones,
so the limit reveals nothing about which accounts exist. A blocked attempt is neither checked against a
password nor counted, so a block never grows longer by being tried. Keys are hashed, so no email
address is kept. The counters live in this process only: a restart, or a second server process,
starts from zero.
"""

import hashlib
import math
import threading
import time
from collections import deque
from collections.abc import Callable

from fastapi import Request

WINDOW_SECONDS = 15 * 60
MAX_FAILURES_PER_PAIR = 5
MAX_FAILURES_PER_ADDRESS = 20
MAX_FAILURES_PER_EMAIL = 30
MAX_TRACKED_KEYS = 10_000


def normalise_email(email: str) -> str:
    return email.strip().lower()[:320]


def client_ip(request: Request) -> str:
    """The address the request came from. Behind a proxy this is the proxy's address."""
    return request.client.host if request.client else "unknown"


def too_many_attempts_message(wait_seconds: int) -> str:
    minutes = max(1, math.ceil(wait_seconds / 60))
    unit = "minute" if minutes == 1 else "minutes"
    return f"Too many sign-in attempts. Please try again in {minutes} {unit}."


def _digest(kind: str, value: str) -> str:
    return hashlib.sha256(f"{kind}:{value}".encode()).hexdigest()


class LoginRateLimiter:
    def __init__(
        self,
        *,
        window_seconds: float = WINDOW_SECONDS,
        max_per_pair: int = MAX_FAILURES_PER_PAIR,
        max_per_address: int = MAX_FAILURES_PER_ADDRESS,
        max_per_email: int = MAX_FAILURES_PER_EMAIL,
        max_keys: int = MAX_TRACKED_KEYS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if min(window_seconds, max_per_pair, max_per_address, max_per_email, max_keys) < 1:
            raise ValueError("Every limit must be at least 1.")
        self.window_seconds = window_seconds
        self.max_per_pair = max_per_pair
        self.max_per_address = max_per_address
        self.max_per_email = max_per_email
        self.max_keys = max_keys
        self._clock = clock
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _keys(self, email: str, ip: str) -> list[tuple[str, int]]:
        address = normalise_email(email)
        return [
            (_digest("pair", f"{address}|{ip}"), self.max_per_pair),
            (_digest("address", ip), self.max_per_address),
            (_digest("email", address), self.max_per_email),
        ]

    def _live(self, key: str, now: float) -> deque[float] | None:
        queue = self._failures.get(key)
        if queue is None:
            return None
        cutoff = now - self.window_seconds
        while queue and queue[0] <= cutoff:
            queue.popleft()
        if not queue:
            del self._failures[key]
            return None
        return queue

    def check(self, email: str, ip: str) -> int | None:
        now = self._clock()
        wait = 0.0
        with self._lock:
            for key, limit in self._keys(email, ip):
                queue = self._live(key, now)
                if queue is not None and len(queue) >= limit:
                    wait = max(wait, queue[len(queue) - limit] + self.window_seconds - now)
        return max(1, math.ceil(wait)) if wait > 0 else None

    def record_failure(self, email: str, ip: str) -> None:
        now = self._clock()
        with self._lock:
            for key, limit in self._keys(email, ip):
                queue = self._live(key, now)
                if queue is None:
                    queue = deque(maxlen=limit + 10)
                    self._failures[key] = queue
                queue.append(now)
            self._trim(now)

    def record_success(self, email: str, ip: str) -> None:
        pair_key = self._keys(email, ip)[0][0]
        with self._lock:
            self._failures.pop(pair_key, None)

    def _trim(self, now: float) -> None:
        if len(self._failures) <= self.max_keys:
            return
        for key in list(self._failures):
            self._live(key, now)
        while len(self._failures) > self.max_keys:
            del self._failures[next(iter(self._failures))]

    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._failures)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()


def get_login_limiter(request: Request) -> LoginRateLimiter:
    limiter = getattr(request.app.state, "login_limiter", None)
    if limiter is None:
        limiter = LoginRateLimiter()
        request.app.state.login_limiter = limiter
    return limiter
