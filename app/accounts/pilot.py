"""Pilot lockdown for accounts: the shared sign-up code, and a limit on failed sign-ins."""

from __future__ import annotations

import hmac
import threading
import time
from collections import deque

from ..core.config import Settings


def signup_code_ok(code: str | None, settings: Settings) -> bool:
    """True if sign-up is open, or the code matches SIGNUP_CODE (case and spaces ignored)."""
    if settings.signup_code is None:
        return True
    want = settings.signup_code.get_secret_value().strip().lower()
    got = (code or "").strip().lower()
    return hmac.compare_digest(want.encode(), got.encode())


class LoginThrottle:
    """Counts failed sign-ins per (IP, login) in a sliding window, in this process's memory.

    Enough for one API process (the pilot); several processes or servers would each keep their
    own counts, so move this to Postgres or Redis before scaling out."""

    def __init__(self) -> None:
        self._failures: dict[tuple[str, str], deque[float]] = {}
        self._lock = threading.Lock()

    def retry_after(self, ip: str, login: str, settings: Settings) -> int:
        """Seconds until another try is allowed, or 0 if one is allowed now."""
        if settings.login_max_failures <= 0:
            return 0
        window = settings.login_window_minutes * 60
        now = time.monotonic()
        with self._lock:
            times = self._failures.get(self._key(ip, login))
            if not times:
                return 0
            while times and times[0] <= now - window:
                times.popleft()
            if len(times) < settings.login_max_failures:
                return 0
            return max(1, int(times[0] + window - now) + 1)

    def failed(self, ip: str, login: str) -> None:
        with self._lock:
            self._failures.setdefault(self._key(ip, login), deque()).append(time.monotonic())

    def succeeded(self, ip: str, login: str) -> None:
        with self._lock:
            self._failures.pop(self._key(ip, login), None)

    @staticmethod
    def _key(ip: str, login: str) -> tuple[str, str]:
        return ip, login.strip().lower()


login_throttle = LoginThrottle()


def get_login_throttle() -> LoginThrottle:
    return login_throttle
