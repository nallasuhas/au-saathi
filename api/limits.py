"""What protects the API and the model provider under pressure. All counts live in this process only."""
from __future__ import annotations

import logging
import threading
import time
from collections import deque

log = logging.getLogger("api")


class Slots:
    """At most `limit` answers using models at once. A shared model endpoint slows down for everyone when it is
    overloaded, so past the limit a visitor waits a moment and is then told we are busy."""

    def __init__(self, limit: int, wait: float = 2.0) -> None:
        self.limit, self.wait, self.used = limit, wait, 0
        self._free = threading.Condition()

    def take(self) -> bool:
        with self._free:
            if not self._free.wait_for(lambda: self.used < self.limit, self.wait):
                return False
            self.used += 1
            return True

    def give(self) -> None:
        with self._free:
            self.used -= 1
            self._free.notify()


class Breaker:
    """Stops calling a service that keeps failing, so visitors do not each wait for it to time out.

    Opens after 3 failures among the last 6 calls, all within 60 s. After 60 s one trial call goes through:
    if it works the breaker closes, if not it stays open for another 60 s.
    """

    FAILURES, LAST, SECONDS = 3, 6, 60.0

    def __init__(self, name: str) -> None:
        self.name = name
        self._calls: deque[tuple[float, bool]] = deque(maxlen=self.LAST)
        self._until: float | None = None  # None: closed
        self._trial: float | None = None
        self._lock = threading.Lock()

    @property
    def state(self) -> str:
        if self._until is None:
            return "closed"
        return "open" if time.monotonic() < self._until else "trial"

    def ready(self) -> bool:
        """Whether a call could go through now, without using up the trial."""
        return self.state != "open"

    def allow(self) -> bool:
        with self._lock:
            state, now = self.state, time.monotonic()
            if state != "trial":
                return state == "closed"
            if self._trial is not None and now - self._trial < 30:  # a trial that never reports back expires
                return False
            self._trial = now
            log.warning("Breaker %s: letting one trial call through", self.name)
            return True

    def record(self, ok: bool) -> None:
        with self._lock:
            state, now = self.state, time.monotonic()
            if state == "open":
                return  # a call that began before it opened
            if state == "trial":
                self._trial = None
                self._calls.clear()
                self._until = None if ok else now + self.SECONDS
                log.warning("Breaker %s: trial %s", self.name, "worked, closed" if ok else "failed, stays open")
                return
            self._calls.append((now, ok))
            if sum(not good and now - at < self.SECONDS for at, good in self._calls) >= self.FAILURES:
                self._until = now + self.SECONDS
                self._calls.clear()
                log.warning("Breaker %s: opened for %d s after repeated failures", self.name, self.SECONDS)


class Breakers:
    def __init__(self) -> None:
        self._all: dict[str, Breaker] = {}
        self._lock = threading.Lock()

    def __getitem__(self, name: str) -> Breaker:
        with self._lock:
            return self._all.setdefault(name, Breaker(name))

    def states(self) -> dict[str, str]:
        return {name: b.state for name, b in list(self._all.items())}


class Paused(RuntimeError):
    """Every model that could answer has an open breaker."""
