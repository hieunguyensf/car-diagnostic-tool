"""Tiny in-process pub/sub. The OBD thread publishes; listeners must be thread-safe."""

from __future__ import annotations

import threading
from collections import defaultdict
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


class EventBus:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subs: dict[str, list[Callable[[object], None]]] = defaultdict(list)

    def subscribe(self, topic: str, fn: Callable[[object], None]) -> None:
        with self._lock:
            self._subs[topic].append(fn)

    def publish(self, topic: str, payload: object) -> None:
        with self._lock:
            listeners = list(self._subs.get(topic, ()))
            star = list(self._subs.get("*", ()))
        for fn in listeners + star:
            fn(payload)
