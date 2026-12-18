"""What protects the API and the model provider under pressure. All counts live in this process only."""
from __future__ import annotations

import logging
import threading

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
