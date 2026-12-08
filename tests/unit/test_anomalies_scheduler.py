"""Anomaly window and scheduler budget, both on a virtual clock."""

from __future__ import annotations

from obd2app.core.clock import VirtualClock
from obd2app.core.scheduler import Scheduler
from obd2app.services.anomalies import AnomalyEngine
from obd2app.sources.base import PidSpec, Sample


class _Slow:
    def __init__(self) -> None:
        self.n = 0

    def query(self, key: str) -> Sample:
        self.n += 1
        return Sample(0, 0, key, 1.0, None, 300.0, True)

    def read_dtcs(self, kind: str) -> list[object]:
        return []

    def read_freeze_frame(self) -> dict[str, float]:
        return {}

    def read_status(self) -> object:
        return None

    def read_vin(self) -> None:
        return None

    def clear_dtcs(self) -> None:
        return None

    def supported(self) -> list[PidSpec]:
        return []

    def connect(self) -> None:
        return None

    def close(self) -> None:
        return None

    def status(self) -> str:
        return "CAR_CONNECTED"

    def info(self) -> None:
        return None


def test_coolant_creep_fires_once() -> None:
    clock = VirtualClock()
    engine = AnomalyEngine(clock=clock, baseline_window=10, sustained_s=120, over_baseline_c=8)
    for _ in range(10):
        engine.record_baseline(90.0)
    # 0.2 °C/min from 90. Cross +8 °C at t=2400 s, then hold 120 s.
    fired = []
    for step in range(0, 2700, 10):
        clock.advance(10)
        temp = 90.0 + 0.2 * (step / 60.0)
        hints = engine.update("COOLANT_TEMP", temp, True, clock.monotonic())
        fired.extend(hints)
    assert len(fired) == 1
    assert fired[0].rule_id == "coolant_trend_high"
    assert fired[0].severity == "watch"
    assert "fail" not in fired[0].message.lower()
    # Still high: no second event.
    clock.advance(30)
    again = engine.update("COOLANT_TEMP", 110, True, clock.monotonic())
    assert again == []


def test_city_profile_does_not_false_positive() -> None:
    clock = VirtualClock()
    engine = AnomalyEngine(clock=clock, baseline_window=10)
    for _ in range(10):
        engine.record_baseline(90.0)
    fired = []
    for _step in range(0, 600, 10):
        clock.advance(10)
        hints = engine.update("COOLANT_TEMP", 90.0, True, clock.monotonic())
        fired.extend(hints)
    assert fired == []


def test_slow_pid_is_polled_while_fast_pids_stay_due() -> None:
    clock = VirtualClock()
    source = _Slow()
    sched = Scheduler(source=source, clock=clock, max_utilization=0.85, a_max_period_s=1.0)  # type: ignore[arg-type]
    sched.set_pids([("RPM", "A", True), ("SPEED", "A", True), ("FUEL_LEVEL", "C", False)])
    seen: list[str] = []
    for _ in range(6):
        sample = sched.step()
        assert sample is not None
        seen.append(sample.key)
        clock.advance(3)
    assert "FUEL_LEVEL" in seen


def test_secondary_pids_all_refresh_on_a_slow_link() -> None:
    """BLE-sized round trips must still visit every displayed PID within a few minutes."""
    clock = VirtualClock()

    class _Ble(_Slow):
        def query(self, key: str) -> Sample:
            clock.advance(2.4)
            return Sample(clock.monotonic(), clock.time(), key, 1.0, None, 2400.0, True)

    sched = Scheduler(source=_Ble(), clock=clock, max_utilization=0.85, a_max_period_s=1.0)  # type: ignore[arg-type]
    heroes = [
        ("RPM", "A", True),
        ("SPEED", "A", True),
        ("COOLANT_TEMP", "A", True),
        ("ENGINE_LOAD", "A", True),
        ("FUEL_RATE", "A", True),
        ("MAF", "B", True),
    ]
    slow = [(f"PID_{index}", "C", False) for index in range(16)]
    sched.set_pids([*heroes, *slow])
    wanted = {key for key, _tier, _required in slow}
    seen: set[str] = set()
    for _ in range(160):
        sample = sched.step()
        if sample is not None:
            seen.add(sample.key)
        if wanted <= seen:
            break
    assert wanted <= seen
    assert clock.monotonic() < 180


def test_scheduler_keeps_speed_and_stretches() -> None:
    clock = VirtualClock()
    source = _Slow()
    sched = Scheduler(source=source, clock=clock, max_utilization=0.85, a_max_period_s=1.0)  # type: ignore[arg-type]
    sched.set_pids(
        [
            ("SPEED", "A", True),
            ("RPM", "A", True),
            ("COOLANT_TEMP", "B", False),
            ("INTAKE_PRESSURE", "B", False),
            ("THROTTLE_POS", "B", False),
            ("INTAKE_TEMP", "B", False),
            ("FUEL_LEVEL", "C", False),
            ("ELM_VOLTAGE", "C", False),
            ("WARMUPS_SINCE_DTC_CLEAR", "B", False),
        ]
    )
    for pid in sched.pids.values():
        pid.rtt_ms = 300
    dropped = sched.rebalance()
    assert sched.pids["WARMUPS_SINCE_DTC_CLEAR"].period_s >= 120
    assert "SPEED" in sched.pids
    assert sched.pids["SPEED"].period_s <= 1.0
    assert sched.pids["SPEED"].period_s >= 0.5
    # A slow link stretches tier B. It does not drop the gauge.
    assert "COOLANT_TEMP" in sched.pids
    assert sched.pids["COOLANT_TEMP"].period_s > 2.0
    assert dropped == []
