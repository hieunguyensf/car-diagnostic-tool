"""Deterministic anomaly hints (SPEC §12.10). Thresholds are [HEURISTIC] and configurable.

Wording is a prompt to check the manual. A hint never says a part is failing.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from obd2app.core.clock import Clock


@dataclass
class AnomalyHint:
    rule_id: str
    severity: str
    message: str
    evidence: dict[str, object]
    manual_query: str
    t: float


@dataclass
class _Open:
    hint: AnomalyHint
    last_t: float
    cleared_t: float | None = None


@dataclass
class AnomalyEngine:
    clock: Clock
    enabled: bool = True
    over_baseline_c: float = 8.0
    sustained_s: float = 120.0
    rise_c_per_min: float = 1.5
    trim_abs_pct: float = 10.0
    trim_sustained_s: float = 120.0
    voltage_low_v: float = 13.0
    coolant_warn_c: float | None = None
    coolant_crit_c: float | None = None
    baselines: list[float] = field(default_factory=list)
    baseline_window: int = 10
    coolant: list[tuple[float, float]] = field(default_factory=list)
    trims: list[tuple[float, float]] = field(default_factory=list)
    volts: list[tuple[float, float]] = field(default_factory=list)
    rpm: list[tuple[float, float]] = field(default_factory=list)
    open: dict[str, _Open] = field(default_factory=dict)
    rules_off: set[str] = field(default_factory=set)

    def record_baseline(self, coolant_c: float) -> None:
        self.baselines.append(coolant_c)
        if len(self.baselines) > self.baseline_window:
            self.baselines = self.baselines[-self.baseline_window :]

    def baseline(self) -> float | None:
        if len(self.baselines) < self.baseline_window:
            return None
        ordered = sorted(self.baselines)
        mid = len(ordered) // 2
        return ordered[mid]

    def update(
        self, key: str, value: float | None, ok: bool, t: float | None = None
    ) -> list[AnomalyHint]:
        if not self.enabled or not ok or value is None:
            return []
        now = self.clock.monotonic() if t is None else t
        if key == "COOLANT_TEMP":
            self.coolant.append((now, value))
        elif key == "SHORT_FUEL_TRIM_1":
            self.trims.append((now, value))
        elif key == "LONG_FUEL_TRIM_1":
            self.trims.append((now, value))  # stored separately below
        elif key in ("CONTROL_MODULE_VOLTAGE", "ELM_VOLTAGE"):
            self.volts.append((now, value))
        elif key == "RPM":
            self.rpm.append((now, value))
        self._trim(now)
        fired: list[AnomalyHint] = []
        if "coolant_trend_high" not in self.rules_off:
            hint = self._coolant(now)
            if hint:
                fired.append(hint)
        if "fuel_trim_high" not in self.rules_off:
            hint = self._trim_rule(now)
            if hint:
                fired.append(hint)
        if "system_voltage_low" not in self.rules_off:
            hint = self._voltage(now)
            if hint:
                fired.append(hint)
        return fired

    def note_trim_pair(self, t: float, stft: float, ltft: float) -> AnomalyHint | None:
        self.trims.append((t, stft + ltft))
        if "fuel_trim_high" in self.rules_off or not self.enabled:
            return None
        return self._trim_rule(t)

    def _trim(self, now: float) -> None:
        horizon = now - 600
        self.coolant = [(t, v) for t, v in self.coolant if t >= horizon]
        self.trims = [(t, v) for t, v in self.trims if t >= horizon]
        self.volts = [(t, v) for t, v in self.volts if t >= horizon]
        self.rpm = [(t, v) for t, v in self.rpm if t >= horizon]

    def _emit(self, hint: AnomalyHint) -> AnomalyHint | None:
        existing = self.open.get(hint.rule_id)
        if existing and existing.cleared_t is None:
            existing.last_t = hint.t
            existing.hint = hint
            return None
        if existing and existing.cleared_t is not None and hint.t - existing.cleared_t < 600:
            return None
        self.open[hint.rule_id] = _Open(hint, hint.t, None)
        return hint

    def clear_if_recovered(self, rule_id: str, t: float, recovered: bool) -> None:
        existing = self.open.get(rule_id)
        if existing and existing.cleared_t is None and recovered:
            existing.cleared_t = t

    def _coolant(self, now: float) -> AnomalyHint | None:
        window = [(t, v) for t, v in self.coolant if now - 60 <= t <= now]
        if len(window) < 2:
            return None
        median = sorted(v for _, v in window)[len(window) // 2]
        base = self.baseline()
        over = False
        if base is not None and median > base + self.over_baseline_c:
            over = True
        absolute = False
        if self.coolant_warn_c is not None and median > self.coolant_warn_c:
            absolute = True
        if self.coolant_crit_c is not None and median > self.coolant_crit_c:
            absolute = True
        if not over and not absolute:
            self.clear_if_recovered("coolant_trend_high", now, True)
            return None
        # Sustained: first sample in the recent history that was already over the line.
        limit = (base + self.over_baseline_c) if base is not None else (self.coolant_warn_c or 1e9)
        over_pts = [t for t, v in self.coolant if v > limit]
        if (not over_pts or now - over_pts[0] < self.sustained_s) and not absolute:
            return None
        rise = 0.0
        recent = [(t, v) for t, v in self.coolant if now - 180 <= t <= now]
        if len(recent) >= 2:
            rise = (recent[-1][1] - recent[0][1]) / max((recent[-1][0] - recent[0][0]) / 60.0, 1e-6)
        severity = "warn" if absolute or rise >= self.rise_c_per_min else "watch"
        delta = None if base is None else median - base
        message = "Coolant is worth checking against your normal temperature"
        if delta is not None:
            message = f"Coolant is trending above your normal (+{delta:.0f} °C). Worth checking."
        hint = AnomalyHint(
            "coolant_trend_high",
            severity,
            message,
            {"median_c": median, "baseline_c": base, "rise_c_per_min": rise},
            "engine coolant temperature high",
            now,
        )
        return self._emit(hint)

    def _trim_rule(self, now: float) -> AnomalyHint | None:
        window = [(t, v) for t, v in self.trims if now - self.trim_sustained_s <= t <= now]
        if len(window) < 2:
            return None
        if any(abs(v) <= self.trim_abs_pct for _, v in window):
            self.clear_if_recovered("fuel_trim_high", now, True)
            return None
        if window[-1][0] - window[0][0] < self.trim_sustained_s * 0.9:
            return None
        hint = AnomalyHint(
            "fuel_trim_high",
            "watch",
            "Fuel mixture correction is large and worth checking.",
            {"trim_pct": window[-1][1]},
            "fuel trim system too lean OR too rich",
            now,
        )
        return self._emit(hint)

    def _voltage(self, now: float) -> AnomalyHint | None:
        rpm_now = [v for t, v in self.rpm if now - 60 <= t <= now]
        if not rpm_now or min(rpm_now) <= 1000:
            return None
        volts = [v for t, v in self.volts if now - 60 <= t <= now]
        if len(volts) < 2 or min(volts) >= self.voltage_low_v:
            self.clear_if_recovered("system_voltage_low", now, True)
            return None
        hint = AnomalyHint(
            "system_voltage_low",
            "watch",
            "Charging voltage looks low while the engine is running. Worth checking.",
            {"voltage_v": min(volts)},
            "charging system voltage low",
            now,
        )
        return self._emit(hint)
