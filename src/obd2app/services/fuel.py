"""Trip fuel integration (SPEC §13.5). Instant MPG is not averaged; trip MPG is a ratio."""

from __future__ import annotations

from dataclasses import dataclass, field

from obd2app.services.fuel_math import (
    fuel_lph,
    l_per_100km,
    maf_from_speed_density,
    mpg_from_maf,
    select_fuel_method,
)
from obd2app.sources.base import Sample
from obd2app.units import L_PER_GAL, MI_PER_KM


@dataclass
class FuelAccumulator:
    method: str = "none"
    fuel_l: float = 0.0
    covered_km: float = 0.0
    last_t: float | None = None
    last_lph: float | None = None
    last_speed: float | None = None
    skipped: int = 0
    samples: int = 0
    k_fuel: float = 1.0
    below_speed_kph: float = 5.0
    latest: dict[str, Sample] = field(default_factory=dict)

    def observe(self, sample: Sample) -> None:
        self.latest[sample.key] = sample
        if sample.key == "MAF" and (not sample.ok):
            self.skipped += 1

    def rate_lph(
        self,
        *,
        supported: set[str],
        fuel_type: str,
        afr: float | None,
        density: float | None,
        displacement_l: float | None,
        ve_pct: float,
        aspiration: str,
    ) -> tuple[float | None, str]:
        method = select_fuel_method(
            supported,
            fuel_type=fuel_type,
            afr=afr,
            density=density,
            displacement_l=displacement_l,
        )
        if aspiration != "naturally_aspirated" and method == "speed_density":
            # Still computed, but the caller marks confidence low.
            pass
        self.method = method
        if method == "none" or afr is None or density is None:
            if method == "fuel_rate_pid":
                sample = self.latest.get("FUEL_RATE")
                if sample and sample.ok and isinstance(sample.value, int | float):
                    return float(sample.value), method
            return None, "none" if method != "fuel_rate_pid" else method
        if method == "fuel_rate_pid":
            sample = self.latest.get("FUEL_RATE")
            if sample and sample.ok and isinstance(sample.value, int | float):
                return float(sample.value), method
            return None, method
        maf: float | None = None
        if method == "maf":
            sample = self.latest.get("MAF")
            if (
                sample
                and sample.ok
                and isinstance(sample.value, int | float)
                and float(sample.value) > 0
            ):
                maf = float(sample.value)
        elif method == "speed_density" and displacement_l:
            rpm = self._num("RPM")
            map_kpa = self._num("INTAKE_PRESSURE")
            iat = self._num("INTAKE_TEMP")
            if rpm and map_kpa and iat is not None:
                maf = maf_from_speed_density(rpm, map_kpa, iat, displacement_l, ve_pct)
        if maf is None or maf <= 0:
            return None, method
        return fuel_lph(maf, afr, density), method

    def _num(self, key: str) -> float | None:
        sample = self.latest.get(key)
        if sample and sample.ok and isinstance(sample.value, int | float):
            return float(sample.value)
        return None

    def step(self, t: float, speed_kph: float | None, rate: float | None) -> None:
        if self.last_t is None:
            self.last_t = t
            self.last_lph = rate
            self.last_speed = speed_kph
            return
        dt = t - self.last_t
        self.last_t = t
        if dt <= 0 or dt > 5:
            self.last_lph = rate
            self.last_speed = speed_kph
            return
        if (
            rate is not None
            and self.last_lph is not None
            and speed_kph is not None
            and self.last_speed is not None
        ):
            self.fuel_l += ((self.last_lph + rate) / 2.0) * dt / 3600.0 * self.k_fuel
            avg_v = (self.last_speed + speed_kph) / 2.0
            if avg_v >= 0.5:
                self.covered_km += avg_v * dt / 3600.0
            self.samples += 1
        self.last_lph = rate
        self.last_speed = speed_kph

    def mpg(self) -> float | None:
        gallons = self.fuel_l / L_PER_GAL
        if gallons <= 0 or self.covered_km <= 0:
            return None
        return (self.covered_km * MI_PER_KM) / gallons

    def instant(
        self, speed_kph: float | None, rate: float | None, maf: float | None = None
    ) -> dict[str, object]:
        if rate is None or speed_kph is None:
            return {"mpg_inst": None, "l_per_100km": None, "fuel_lph": rate, "show": "rate"}
        if speed_kph < self.below_speed_kph:
            return {"mpg_inst": None, "l_per_100km": None, "fuel_lph": rate, "show": "rate"}
        mpg = None
        if maf and maf > 0:
            mpg = mpg_from_maf(speed_kph, maf)
        elif rate > 0:
            gph = rate / L_PER_GAL
            mpg = (speed_kph * MI_PER_KM) / gph
        return {
            "mpg_inst": mpg,
            "l_per_100km": l_per_100km(rate, speed_kph),
            "fuel_lph": rate,
            "show": "economy",
        }

    def coverage(self, trip_km: float) -> float:
        if trip_km <= 0:
            return 0.0
        return max(0.0, min(1.0, self.covered_km / trip_km))
