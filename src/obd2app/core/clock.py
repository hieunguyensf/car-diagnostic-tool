"""Injectable clocks. Services use monotonic time for dt; tests use VirtualClock."""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    def monotonic(self) -> float: ...

    def time(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...


class SystemClock:
    def monotonic(self) -> float:
        return time.monotonic()

    def time(self) -> float:
        return time.time()

    def sleep(self, seconds: float) -> None:
        if seconds > 0:
            time.sleep(seconds)


class VirtualClock:
    """Deterministic clock. sleep() advances virtual time and does not block."""

    def __init__(self, start_mono: float = 0.0, start_wall: float = 1_735_689_600.0) -> None:
        self._mono = start_mono
        self._wall = start_wall

    def monotonic(self) -> float:
        return self._mono

    def time(self) -> float:
        return self._wall

    def sleep(self, seconds: float) -> None:
        self.advance(seconds)

    def advance(self, seconds: float) -> None:
        if seconds < 0:
            raise ValueError("cannot advance a virtual clock backwards")
        self._mono += seconds
        self._wall += seconds


def epoch_ms(clock: Clock) -> int:
    return int(clock.time() * 1000)
