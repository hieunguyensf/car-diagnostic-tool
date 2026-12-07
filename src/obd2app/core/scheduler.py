"""Tiered poll scheduler (SPEC §9.3). One caller (the OBD thread) drives ``step``."""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass, field

from obd2app.core.clock import Clock, SystemClock
from obd2app.sources.base import ObdSource, Sample


@dataclass
class PollPid:
    key: str
    tier: str
    default_period_s: float
    period_s: float
    next_due: float
    rtt_ms: float = 50.0
    required: bool = False


@dataclass
class ScheduledCommand:
    name: str
    payload: dict[str, object]
    box: queue.Queue[object]


@dataclass
class Scheduler:
    source: ObdSource
    clock: Clock = field(default_factory=SystemClock)
    max_utilization: float = 0.85
    ewma_alpha: float = 0.2
    a_max_period_s: float = 1.0
    tier_defaults: dict[str, float] = field(
        default_factory=lambda: {"A": 0.5, "B": 2.0, "C": 10.0, "D": 60.0}
    )
    pids: dict[str, PollPid] = field(default_factory=dict)
    commands: queue.Queue[ScheduledCommand] = field(default_factory=queue.Queue)
    degraded: list[str] = field(default_factory=list)
    _last_balance: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)

    def set_pids(self, wanted: list[tuple[str, str, bool]]) -> None:
        """``wanted`` is ``(key, tier, required)``."""
        now = self.clock.monotonic()
        with self.lock:
            keep: dict[str, PollPid] = {}
            for key, tier, required in wanted:
                default = self.tier_defaults.get(tier, 2.0)
                prev = self.pids.get(key)
                keep[key] = PollPid(
                    key=key,
                    tier=tier,
                    default_period_s=default,
                    period_s=prev.period_s if prev else default,
                    next_due=prev.next_due if prev else now,
                    rtt_ms=prev.rtt_ms if prev else 50.0,
                    required=required,
                )
            self.pids = keep

    def enqueue(
        self, name: str, payload: dict[str, object] | None = None, timeout: float = 15.0
    ) -> object:
        box: queue.Queue[object] = queue.Queue(1)
        self.commands.put(ScheduledCommand(name, payload or {}, box))
        try:
            return box.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError(f"command {name} was not run") from exc

    def step(self) -> Sample | None:
        try:
            cmd = self.commands.get_nowait()
        except queue.Empty:
            cmd = None
        if cmd is not None:
            try:
                result = self._run_command(cmd)
                cmd.box.put(result)
            except Exception as exc:  # surface to the waiting API thread
                cmd.box.put(exc)
            return None
        with self.lock:
            if not self.pids:
                return None
            pid = min(self.pids.values(), key=lambda item: item.next_due)
            now = self.clock.monotonic()
            if pid.next_due > now:
                return None
            key = pid.key
        sample = self.source.query(key)
        rtt = sample.latency_ms if sample.latency_ms > 0 else 20.0
        with self.lock:
            current = self.pids.get(key)
            if current is None:
                return sample
            current.rtt_ms = (1 - self.ewma_alpha) * current.rtt_ms + self.ewma_alpha * rtt
            current.next_due = max(now, current.next_due + current.period_s)
        if self.clock.monotonic() - self._last_balance >= 2.0:
            self.rebalance()
            self._last_balance = self.clock.monotonic()
        return sample

    def wait_hint(self) -> float:
        with self.lock:
            if not self.pids:
                return 0.05
            now = self.clock.monotonic()
            nxt = min(item.next_due for item in self.pids.values())
            return max(0.0, min(0.05, nxt - now))

    def rebalance(self) -> list[str]:
        with self.lock:
            if not self.pids:
                self.degraded = []
                return []
            demand = 0.0
            for pid in self.pids.values():
                if pid.period_s > 0:
                    demand += (pid.rtt_ms / 1000.0) / pid.period_s
            if demand > self.max_utilization:
                stretch = demand / self.max_utilization
                for tier in ("D", "C", "B", "A"):
                    for pid in self.pids.values():
                        if pid.tier != tier:
                            continue
                        grown = min(
                            pid.default_period_s * min(stretch, 8.0), pid.default_period_s * 8.0
                        )
                        if tier == "A":
                            grown = min(max(grown, pid.default_period_s), self.a_max_period_s)
                        pid.period_s = max(pid.default_period_s, grown)
            elif demand < 0.6 * self.max_utilization:
                for pid in self.pids.values():
                    pid.period_s = pid.default_period_s
            # If still over budget after stretching, drop non-required, non-SPEED pids.
            demand = sum((p.rtt_ms / 1000.0) / p.period_s for p in self.pids.values() if p.period_s)
            dropped: list[str] = []
            if demand > self.max_utilization:
                victims = sorted(
                    (p for p in self.pids.values() if not p.required and p.key != "SPEED"),
                    key=lambda p: "DCBA".find(p.tier),
                )
                for pid in victims:
                    if demand <= self.max_utilization:
                        break
                    demand -= (pid.rtt_ms / 1000.0) / pid.period_s
                    dropped.append(pid.key)
                for key in dropped:
                    self.pids.pop(key, None)
            self.degraded = dropped
            return list(dropped)

    def _run_command(self, cmd: ScheduledCommand) -> object:
        if cmd.name == "read_dtcs":
            stored = self.source.read_dtcs("stored")
            pending = self.source.read_dtcs("pending")
            frame = self.source.read_freeze_frame()
            status = self.source.read_status()
            return {"stored": stored, "pending": pending, "freeze": frame, "status": status}
        if cmd.name == "clear_dtcs":
            self.source.clear_dtcs()
            return {"cleared": True}
        if cmd.name == "read_status":
            return self.source.read_status()
        if cmd.name == "read_vin":
            return self.source.read_vin()
        raise RuntimeError(f"unknown command {cmd.name}")
