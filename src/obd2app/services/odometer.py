"""Distance integration and odometer estimate (SPEC §13.1–13.2)."""

from __future__ import annotations

from dataclasses import dataclass, field

from obd2app.units import tire_factor


@dataclass
class Integrator:
    max_hold_s: float = 2.0
    gap_threshold_s: float = 5.0
    min_integrate_kph: float = 0.5
    k_total: float = 1.0
    last_t: float | None = None
    last_v: float | None = None
    distance_km: float = 0.0
    distance_raw_km: float = 0.0
    gap_s: float = 0.0
    gap_count: int = 0
    gap_unaccounted_km: float = 0.0
    moving_s: float = 0.0
    idle_s: float = 0.0

    def step(self, t: float, speed_kph: float | None, ok: bool) -> None:
        corrected = None if speed_kph is None else speed_kph * self.k_total
        raw = speed_kph
        if self.last_t is None:
            if ok and corrected is not None:
                self.last_t = t
                self.last_v = corrected
            return
        dt = t - self.last_t
        if dt <= 0:
            if ok and corrected is not None:
                self.last_v = corrected
            return
        v_prev = self.last_v
        if (not ok) or corrected is None or dt > self.gap_threshold_s:
            self._gap(dt, v_prev, corrected if ok else None)
            self.last_t = t
            self.last_v = corrected if ok else None
            return
        assert corrected is not None
        if dt > self.max_hold_s:
            hold = self.max_hold_s
            if v_prev is not None and abs(v_prev) >= self.min_integrate_kph:
                self.distance_km += v_prev * hold / 3600.0
                if raw is not None and self.k_total:
                    self.distance_raw_km += (v_prev / self.k_total) * hold / 3600.0
                self.moving_s += hold
            remain = dt - hold
            self.gap_s += remain
            self.gap_count += 1
            neighbor_prev = v_prev or 0.0
            self.gap_unaccounted_km += remain * (neighbor_prev + corrected) / 2.0 / 3600.0
            self.last_t = t
            self.last_v = corrected
            return
        v0 = v_prev or 0.0
        avg = (v0 + corrected) / 2.0
        if avg >= self.min_integrate_kph:
            self.distance_km += avg * dt / 3600.0
            raw_avg = avg / self.k_total if self.k_total else avg
            self.distance_raw_km += raw_avg * dt / 3600.0
            self.moving_s += dt
        else:
            self.idle_s += dt
        self.last_t = t
        self.last_v = corrected

    def _gap(self, dt: float, v_prev: float | None, v_next: float | None) -> None:
        self.gap_s += dt
        self.gap_count += 1
        a = 0.0 if v_prev is None else v_prev
        b = 0.0 if v_next is None else v_next
        self.gap_unaccounted_km += dt * (a + b) / 2.0 / 3600.0


def k_factors(
    stock: str | None,
    current: str | None,
    manual: float,
    calibration: float,
) -> dict[str, float | None]:
    tire = tire_factor(stock, current)
    tire_v = 1.0 if tire is None else tire
    return {
        "tire": tire,
        "manual": manual,
        "calibration": calibration,
        "total": tire_v * manual * calibration,
    }


def calibration_factor(true_delta_km: float, estimated_uncal_km: float) -> float:
    """``k_cal = d_true / E`` where E excludes the previous calibration factor."""
    if estimated_uncal_km <= 0:
        raise ValueError("no estimated distance to calibrate against")
    return true_delta_km / estimated_uncal_km


def confidence(
    *,
    calibrated: bool,
    tire_known: bool,
    gap_s: float,
    moving_s: float,
    source: str,
) -> tuple[str, list[str]]:
    """Initial rule from SPEC §13.1. ``[HEURISTIC]``."""
    reasons: list[str] = []
    if source != "live":
        reasons.append(f"source is {source}; confidence stays low until a real drive")
        return "low", reasons
    gap_frac = (gap_s / moving_s) if moving_s > 0 else 1.0
    if calibrated and gap_frac < 0.01:
        reasons.append("calibrated and gaps under 1% of moving time")
        return "high", reasons
    if tire_known and gap_frac < 0.05:
        reasons.append("tire sizes known, not yet calibrated, gaps under 5%")
        return "medium", reasons
    if not tire_known:
        reasons.append("tire size missing")
    if not calibrated:
        reasons.append("no calibration anchor yet")
    if gap_frac >= 0.05:
        reasons.append("gaps are a large fraction of moving time")
    return "low", reasons


def quantization_uncertainty_km(moving_s: float) -> float:
    """PID 0D is whole km/h, so ±0.5 km/h over moving time (SPEC §13.1)."""
    return 0.5 * (moving_s / 3600.0)


@dataclass
class OdometerService:
    """In-memory odometer. ``distance_km`` is corrected distance since the current anchor."""

    stock_tire: str | None = None
    current_tire: str | None = None
    manual_factor: float = 1.0
    k_cal: float = 1.0
    anchor_km: float | None = None
    anchor_ts: float | None = None
    calibrated: bool = False
    min_calibration_km: float = 50.0
    integrator: Integrator = field(default_factory=Integrator)
    source: str = "sim"

    def __post_init__(self) -> None:
        self.integrator.k_total = self.factor_total()

    def tire_known(self) -> bool:
        return bool(self.stock_tire and self.current_tire)

    def factor_total(self) -> float:
        total = k_factors(self.stock_tire, self.current_tire, self.manual_factor, self.k_cal)[
            "total"
        ]
        return 1.0 if total is None else total

    def retarget(self) -> None:
        """Apply factor changes to future samples only."""
        self.integrator.k_total = self.factor_total()

    def step(self, t: float, speed_kph: float | None, ok: bool) -> None:
        self.integrator.step(t, speed_kph, ok)

    def est_km(self) -> float | None:
        if self.anchor_km is None:
            return None
        return self.anchor_km + self.integrator.distance_km

    def set_anchor(self, km: float, ts: float, source: str = "initial") -> None:
        self.anchor_km = km
        self.anchor_ts = ts
        self.integrator = Integrator(
            max_hold_s=self.integrator.max_hold_s,
            gap_threshold_s=self.integrator.gap_threshold_s,
            min_integrate_kph=self.integrator.min_integrate_kph,
            k_total=self.factor_total(),
        )
        if source == "initial":
            self.calibrated = False
            self.k_cal = 1.0
            self.retarget()

    def calibrate(self, true_km: float, ts: float, *, confirm_out_of_range: bool = False) -> float:
        if self.anchor_km is None:
            raise ValueError("set a starting odometer before calibrating")
        d_true = true_km - self.anchor_km
        if d_true < self.min_calibration_km:
            raise ValueError(
                f"need at least {self.min_calibration_km:.0f} km since the anchor to calibrate"
            )
        # Distance was integrated with the current k_cal. Remove it to recover E.
        k_cal = self.k_cal or 1.0
        estimated_uncal = self.integrator.distance_km / k_cal
        factor = calibration_factor(d_true, estimated_uncal)
        if not 0.8 <= factor <= 1.2 and not confirm_out_of_range:
            raise ValueError(
                f"calibration factor {factor:.3f} is outside 0.8–1.2; confirm to apply it"
            )
        self.k_cal = factor
        self.calibrated = True
        self.anchor_km = true_km
        self.anchor_ts = ts
        self.integrator = Integrator(
            max_hold_s=self.integrator.max_hold_s,
            gap_threshold_s=self.integrator.gap_threshold_s,
            min_integrate_kph=self.integrator.min_integrate_kph,
            k_total=self.factor_total(),
        )
        return factor

    def view(self) -> dict[str, object]:
        factors = k_factors(self.stock_tire, self.current_tire, self.manual_factor, self.k_cal)
        moving = self.integrator.moving_s
        uncertainty = self.integrator.gap_unaccounted_km + quantization_uncertainty_km(moving)
        level, reasons = confidence(
            calibrated=self.calibrated,
            tire_known=self.tire_known(),
            gap_s=self.integrator.gap_s,
            moving_s=moving,
            source=self.source,
        )
        if self.anchor_km is None:
            reasons = ["learning mode: enter the odometer to start the estimate", *reasons]
        return {
            "est_km": self.est_km(),
            "anchor_km": self.anchor_km,
            "anchor_ts": self.anchor_ts,
            "since_anchor_km": self.integrator.distance_km if self.anchor_km is not None else None,
            "trip_km": self.integrator.distance_km,
            "uncertainty_km": uncertainty,
            "factor_total": factors["total"],
            "factors": factors,
            "confidence": level,
            "reasons": reasons,
            "gap_s": self.integrator.gap_s,
            "gap_count": self.integrator.gap_count,
            "gap_unaccounted_km": self.integrator.gap_unaccounted_km,
            "learning": self.anchor_km is None,
        }
