"""Ask a stalled model again. Hosted models usually start in about a second but sometimes take fifteen."""
from __future__ import annotations

import queue
import threading
import os
from concurrent import futures
from typing import Any, Callable, Iterator

_END = object()


class _Budget:
    """Extra attempts in flight across all requests. Under load, extra attempts would multiply the calls to an
    already slow provider and fill our own thread pool, so past this limit a request waits for its first attempt."""

    def __init__(self, limit: int) -> None:
        self.limit, self.used, self._lock = limit, 0, threading.Lock()

    def take(self) -> bool:
        with self._lock:
            if self.used >= self.limit:
                return False
            self.used += 1
            return True

    def give(self, *_: Any) -> None:
        with self._lock:
            self.used -= 1


EXTRA = _Budget(int(os.environ.get("HEDGE_MAX_EXTRA", "8")))
FALLBACK_WAIT = float(os.environ.get("FALLBACK_WAIT_S", "8"))


def first_result(pool: futures.Executor, call: Callable[[], Any], waits: tuple[float, ...]) -> Any:
    """The first successful result. A new attempt starts after each wait, or at once when one fails."""
    calls: list[futures.Future] = []
    budget = EXTRA  # the same object gives back what it lent, even if EXTRA is replaced meanwhile
    error: BaseException | None = None
    for n, wait in enumerate(waits):
        if n == 0 or (not calls and error is not None):
            calls.append(pool.submit(call))
        elif budget.take():
            calls.append(pool.submit(call))
            calls[-1].add_done_callback(budget.give)
        done, _ = futures.wait(calls, wait, futures.FIRST_COMPLETED)
        for c in done:
            error = c.exception()
            if error is None:
                return c.result()
            calls.remove(c)
    raise error or TimeoutError("model is too slow")


def first_stream(pool: futures.Executor, make: Callable[[], Iterator[str]], waits: tuple[float, ...],
                 stall: float = 8.0, fallback: Callable[[], Iterator[str]] | None = None,
                 fallback_wait: float | None = None,
                 outcome: Callable[[bool, bool], None] = lambda backup, ok: None) -> Iterator[str]:
    """Stream from whichever attempt speaks first. The others are stopped.

    When every attempt of `make` has failed or stayed silent through `waits`, `fallback` (another model) gets one try,
    and the attempts already running may still answer meanwhile. Nothing is passed on before an attempt speaks,
    so the fallback never continues someone else's half-written answer.
    `outcome(backup, ok)` hears once whether `make` spoke in time, and once about the fallback if it was needed."""
    out: queue.SimpleQueue = queue.SimpleQueue()
    budget = EXTRA
    stops: list[threading.Event] = []
    backups: set[int] = set()

    def attempt(n: int, stop: threading.Event, extra: bool, start: Callable[[], Iterator[str]]) -> None:
        stream = None
        try:
            stream = start()
            for piece in stream:
                if stop.is_set():
                    return
                out.put((n, piece))
            out.put((n, _END))
        except Exception as exc:
            out.put((n, exc))
        finally:
            close = getattr(stream, "close", None)
            if close:
                close()
            if extra:
                budget.give()

    error: Exception | None = None
    try:
        running = 0
        plan = [(make, wait) for wait in waits]
        if fallback is not None:
            plan.append((fallback, FALLBACK_WAIT if fallback_wait is None else fallback_wait))
        for n, (start, wait) in enumerate(plan):
            backup = fallback is not None and n == len(waits)
            extra = n > 0 and running > 0 and not backup  # the fallback always gets its one try
            if backup:
                outcome(False, False)
                backups.add(len(stops))
            if not extra or budget.take():
                stops.append(threading.Event())
                pool.submit(attempt, len(stops) - 1, stops[-1], extra, start)
                running += 1
            try:
                winner, piece = out.get(timeout=wait)
            except queue.Empty:
                continue
            if isinstance(piece, Exception):
                error = piece
                running -= 1
                continue
            for i, stop in enumerate(stops):
                if i != winner:
                    stop.set()
            if winner in backups or not backups:
                outcome(bool(backups), True)
            while piece is not _END:
                if isinstance(piece, Exception):
                    raise piece
                yield piece
                source = None
                while source != winner:
                    source, piece = out.get(timeout=stall)
            return
        outcome(bool(backups), False)
        raise error or TimeoutError("model is too slow")
    except queue.Empty:
        raise TimeoutError("model stopped in the middle of an answer") from None
    finally:
        for stop in stops:
            stop.set()
