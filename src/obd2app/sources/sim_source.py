"""Deterministic synthetic vehicle (SPEC §10.2).

Ground truth (``truth()``) is the integral of the scenario, independent of how often
``query`` is called. Reported samples can drop out, glitch, or carry a speed bias so
estimators can be scored against the truth.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

from obd2app.catalog import CatalogEntry, load_catalog
from obd2app.core.clock import Clock, SystemClock
from obd2app.services.fuel_math import maf_from_speed_density
from obd2app.sources.base import (
    ConnectionInfo,
    DtcRaw,
    MonitorBit,
    PidSpec,
    Sample,
    StatusSnapshot,
)

# Speed-density constants used by the sim so MAF and the estimator round-trip.
SIM_DISPLACEMENT_L = 4.0
SIM_VE_PCT = 80.0


@dataclass
class SimTruth:
    distance_km: float
    fuel_l: float
    moving_s: float
    idle_s: float
    duration_s: float


@dataclass
class _Inject:
    drop_until: float | None = None
    null_counts: dict[str, int] = field(default_factory=dict)
    latency_override_ms: float | None = None
    disconnected: bool = False
    dtcs_stored: list[str] | None = None
    dtcs_pending: list[str] | None = None
    monitors: dict[str, MonitorBit] | None = None
    mil: bool | None = None


def _lerp(x: float, segments: list[tuple[float, float, float]]) -> float:
    cursor = 0.0
    for dur, a, b in segments:
        if x <= cursor + dur:
            frac = 0.0 if dur == 0 else (x - cursor) / dur
            return a + (b - a) * frac
        cursor += dur
    return segments[-1][2]


def speed_profile(scenario: str, t: float) -> float:
    """Vehicle speed in km/h at scenario time ``t`` (seconds)."""
    if scenario in ("idle_warmup", "ecu_off"):
        return 0.0
    if scenario == "highway":
        return _lerp(t, [(20.0, 0.0, 100.0), (1e9, 100.0, 100.0)])
    if scenario == "trail":
        x = t % 120.0
        return _lerp(x, [(30.0, 0.0, 12.0), (60.0, 12.0, 8.0), (30.0, 8.0, 0.0)])
    if scenario == "coolant_creep":
        return _lerp(t, [(15.0, 0.0, 60.0), (1e9, 60.0, 60.0)])
    # city_loop and DTC / readiness / dropout scenarios share the city profile.
    x = t % 180.0
    return _lerp(
        x,
        [
            (20.0, 0.0, 0.0),
            (20.0, 0.0, 50.0),
            (60.0, 50.0, 50.0),
            (20.0, 50.0, 0.0),
            (30.0, 0.0, 0.0),
            (15.0, 0.0, 40.0),
            (15.0, 40.0, 0.0),
        ],
    )


def _rpm(speed: float) -> float:
    if speed < 1.0:
        return 800.0
    if speed < 20:
        return 800.0 + speed * 70.0
    if speed < 45:
        return 1100.0 + (speed - 20.0) * 40.0
    if speed < 80:
        return 1400.0 + (speed - 45.0) * 25.0
    return min(4500.0, 1800.0 + (speed - 80.0) * 18.0)


def _coolant(scenario: str, t: float) -> float:
    if scenario == "coolant_creep":
        # 0.2 °C/min above a 90 °C thermostat setpoint (SPEC §10.2).
        return 90.0 + 0.2 * (t / 60.0)
    # First-order warm-up from 20 °C toward 90 °C, tau = 180 s.
    return 90.0 + (20.0 - 90.0) * math.exp(-t / 180.0)


def _state(
    scenario: str,
    t: float,
    speed_bias: float,
    *,
    hybrid: bool = False,
    displacement_l: float = SIM_DISPLACEMENT_L,
) -> dict[str, float]:
    speed_true = speed_profile(scenario, t)
    # One-second lookback approximates acceleration for MAP/throttle.
    prev = speed_profile(scenario, max(0.0, t - 1.0))
    accel = speed_true - prev
    coolant = _coolant(scenario, t)
    rpm = 0.0 if scenario == "ecu_off" else _rpm(speed_true)
    # 2024 Maverick hybrid owner's manual: once warm, the gasoline engine normally
    # shuts down when standing, coming to a stop, or coasting at low speed.
    if hybrid and scenario != "ecu_off" and coolant >= 70.0 and speed_true < 30.0:
        rpm = 0.0
    iat = 25.0 + min(15.0, t / 120.0)
    map_kpa = 30.0 if rpm < 100 else min(100.0, 32.0 + speed_true * 0.28 + max(0.0, accel) * 1.5)
    load = min(100.0, map_kpa * 0.7 + max(0.0, accel))
    throttle = 0.0 if rpm < 100 else min(90.0, 8.0 + speed_true * 0.15 + max(0.0, accel) * 2.0)
    maf = 0.0
    if rpm > 0:
        maf = maf_from_speed_density(rpm, map_kpa, iat, displacement_l, SIM_VE_PCT)
    return {
        "speed_true": speed_true,
        "speed": speed_true * speed_bias,
        "rpm": rpm,
        "map": map_kpa,
        "iat": iat,
        "load": load,
        "throttle": throttle,
        "coolant": coolant,
        "maf": maf,
        "stft": 1.5 * math.sin(t / 7.0),
        "ltft": 0.4 * math.sin(t / 40.0),
        "o2": 0.45 + 0.35 * math.sin(t * 3.0),
        "voltage": 14.2 if rpm > 500 else (13.6 if hybrid and speed_true > 1 else 12.4),
        "oil": max(coolant - 5.0, iat),
        "baro": 101.0,
        "ambient": 18.0,
        "timing": 12.0,
    }


class SimSource:
    def __init__(
        self,
        *,
        scenario: str = "city_loop",
        vehicle_class: str = "modern_can",
        speed_factor: float = 1.0,
        seed: int = 1234,
        clock: Clock | None = None,
        sleep_latency: bool = False,
        speed_bias: float = 1.0,
        start_s: float = 0.0,
        catalog: dict[str, CatalogEntry] | None = None,
    ) -> None:
        self.scenario = scenario
        self.vehicle_class = vehicle_class
        self.speed_factor = speed_factor
        self.clock = clock or SystemClock()
        self.sleep_latency = sleep_latency
        self.speed_bias = speed_bias
        self.catalog = catalog if catalog is not None else load_catalog()
        self._rng = random.Random(seed)
        self.t = max(0.0, start_s)
        self._last_mono: float | None = None
        self._connected = False
        self._query_n = 0
        self._inject = _Inject()
        self._last_rpm = 0.0
        self._fuel_used_l = 0.0
        self._pids = _class_pids(vehicle_class)
        self._state_name = "NOT_CONNECTED"

    def connect(self) -> ConnectionInfo:
        self._connected = True
        self._inject.disconnected = False
        self._last_mono = self.clock.monotonic()
        self._state_name = "OBD_CONNECTED" if self.scenario == "ecu_off" else "CAR_CONNECTED"
        return self.info()

    def close(self) -> None:
        self._connected = False
        self._state_name = "NOT_CONNECTED"

    def status(self) -> str:
        if not self._connected or self._inject.disconnected:
            return "NOT_CONNECTED"
        # 30 s of silence starting at t=20 s, then recover.
        if self.scenario == "adapter_dropout" and 20.0 <= self.t < 50.0:
            return "NOT_CONNECTED"
        if self.scenario == "ecu_off":
            return "OBD_CONNECTED"
        return "CAR_CONNECTED"

    def supported(self) -> list[PidSpec]:
        specs: list[PidSpec] = []
        for key in sorted(self._pids):
            entry = self.catalog.get(key)
            specs.append(
                PidSpec(
                    key=key,
                    mode=entry.mode if entry else 1,
                    pid=entry.pid if entry else None,
                    name=entry.name if entry else key,
                    unit=entry.unit if entry else None,
                    min=entry.min if entry else None,
                    max=entry.max if entry else None,
                    tier=entry.tier if entry else "B",
                )
            )
        return specs

    def info(self) -> ConnectionInfo:
        slow = self.vehicle_class == "obd2_1996_slow"
        return ConnectionInfo(
            state=self.status(),
            port="sim://local",
            protocol_name="ISO 9141-2" if slow else "ISO 15765-4 (CAN 11/500)",
            protocol_id="3" if slow else "6",
            elm_version="SIM 0.1",
            voltage_v=12.6,
            supported_count=len(self._pids),
            mode="sim",
        )

    def inject(self, kind: str, **kwargs: object) -> None:
        if kind == "drop":
            dur = kwargs.get("duration_s", 30)
            self._inject.drop_until = self.t + (
                float(dur) if isinstance(dur, int | float) else 30.0
            )
        elif kind == "null_pid":
            key = str(kwargs["key"])
            count = kwargs.get("count", 1)
            self._inject.null_counts[key] = int(count) if isinstance(count, int | float) else 1
        elif kind == "latency":
            ms = kwargs["ms"]
            self._inject.latency_override_ms = float(ms) if isinstance(ms, int | float) else 0.0
        elif kind == "disconnect":
            self._inject.disconnected = True
        elif kind == "reconnect":
            self._inject.disconnected = False
            self._connected = True
        elif kind == "set_dtcs":
            stored = kwargs.get("stored")
            pending = kwargs.get("pending")
            self._inject.dtcs_stored = list(stored) if isinstance(stored, list) else []
            self._inject.dtcs_pending = list(pending) if isinstance(pending, list) else []
        elif kind == "set_monitors":
            raw = kwargs.get("monitors")
            parsed: dict[str, MonitorBit] = {}
            if isinstance(raw, dict):
                for name, bit in raw.items():
                    if isinstance(bit, dict):
                        parsed[str(name)] = MonitorBit(
                            available=bool(bit.get("available", True)),
                            complete=bool(bit.get("complete", False)),
                        )
            self._inject.monitors = parsed
        elif kind == "set_mil":
            self._inject.mil = bool(kwargs.get("on", True))
        else:
            raise ValueError(f"unknown inject kind {kind}")

    def _advance(self) -> None:
        now = self.clock.monotonic()
        if self._last_mono is None:
            self._last_mono = now
            return
        dt = (now - self._last_mono) * self.speed_factor
        self._last_mono = now
        if dt > 0:
            self._integrate_truth(self.t, self.t + dt)
            self.t += dt

    def _integrate_truth(self, t0: float, t1: float) -> None:
        """Trapezoid the continuous profile. Dropout does not change what the car did."""
        step = 0.25
        t = t0
        while t < t1 - 1e-9:
            nxt = min(t1, t + step)
            a = self._physics(t, 1.0)
            b = self._physics(nxt, 1.0)
            dt = nxt - t
            self._fuel_used_l += (
                ((a["maf"] and _fuel_lph(a["maf"])) + _fuel_lph(b["maf"])) / 2 * dt / 3600
            )
            t = nxt

    def query(self, key: str) -> Sample:
        self._advance()
        self._query_n += 1
        lat = self._latency()
        if self.sleep_latency:
            self.clock.sleep(lat / 1000.0)
        wall = self.clock.time()
        mono = self.clock.monotonic()
        if self.status() != "CAR_CONNECTED":
            return Sample(mono, wall, key, None, None, lat, False, "not_connected")
        if self._inject.drop_until is not None and self.t < self._inject.drop_until:
            return Sample(mono, wall, key, None, None, lat, False, "dropout")
        if self._inject.null_counts.get(key, 0) > 0:
            self._inject.null_counts[key] -= 1
            return Sample(mono, wall, key, None, None, lat, False, "injected_null")
        if key not in self._pids and key not in ("STATUS", "ELM_VOLTAGE"):
            return Sample(mono, wall, key, None, None, lat, False, "unsupported")
        st = self._physics(self.t, self.speed_bias)
        self._last_rpm = st["rpm"]
        value, unit, ok, reason = self._value(key, st)
        return Sample(mono, wall, key, value, unit, lat, ok, reason)

    def _value(
        self, key: str, st: dict[str, float]
    ) -> tuple[float | str | bool | None, str | None, bool, str | None]:
        if key == "RPM":
            return st["rpm"], "rpm", True, None
        if key == "SPEED":
            return st["speed"], "kph", True, None
        if key == "COOLANT_TEMP":
            return st["coolant"], "degC", True, None
        if key == "INTAKE_TEMP":
            return st["iat"], "degC", True, None
        if key == "INTAKE_PRESSURE":
            return st["map"], "kPa", True, None
        if key == "ENGINE_LOAD":
            return st["load"], "percent", True, None
        if key == "THROTTLE_POS":
            return st["throttle"], "percent", True, None
        if key == "MAF":
            if self.scenario == "maf_glitch" and self._query_n % 10 == 0 and st["rpm"] > 400:
                return 0.0, "g/s", False, "maf_zero_glitch"
            return st["maf"], "g/s", True, None
        if key == "FUEL_RATE":
            return _fuel_lph(st["maf"]), "L/h", True, None
        if key == "SHORT_FUEL_TRIM_1":
            return st["stft"], "percent", True, None
        if key == "LONG_FUEL_TRIM_1":
            return st["ltft"], "percent", True, None
        if key == "O2_B1S1":
            return st["o2"], "V", True, None
        if key == "FUEL_LEVEL":
            tank_l = 23.0 * 3.785411784
            used = self.truth().fuel_l
            pct = max(0.0, 70.0 - (used / tank_l) * 100.0)
            return pct, "percent", True, None
        if key == "CONTROL_MODULE_VOLTAGE":
            return st["voltage"], "V", True, None
        if key == "ELM_VOLTAGE":
            return 12.6 if st["rpm"] < 100 else 14.1, "V", True, None
        if key == "OIL_TEMP":
            return st["oil"], "degC", True, None
        if key == "BAROMETRIC_PRESSURE":
            return st["baro"], "kPa", True, None
        if key == "AMBIANT_AIR_TEMP":
            return st["ambient"], "degC", True, None
        if key == "TIMING_ADVANCE":
            return st["timing"], "degree", True, None
        if key == "RUN_TIME":
            return self.t, "s", True, None
        if key == "WARMUPS_SINCE_DTC_CLEAR":
            return 0.0 if self.scenario == "readiness_incomplete" else 12.0, "count", True, None
        if key == "DISTANCE_SINCE_DTC_CLEAR":
            return 0.0 if self.scenario == "readiness_incomplete" else 340.0, "km", True, None
        if key == "FUEL_STATUS":
            if st["coolant"] < 60:
                return "Open loop due to insufficient engine temperature", None, True, None
            return (
                "Closed loop, using oxygen sensor feedback to determine fuel mix",
                None,
                True,
                None,
            )
        return None, None, False, "unsupported"

    def _latency(self) -> float:
        if self._inject.latency_override_ms is not None:
            return self._inject.latency_override_ms
        if self.vehicle_class == "obd2_1996_slow":
            return 120.0 + self._rng.random() * 180.0
        return 15.0 + self._rng.random() * 25.0

    def read_status(self) -> StatusSnapshot:
        monitors = self._inject.monitors or _default_monitors(self.scenario)
        mil = self._inject.mil
        if mil is None:
            mil = self.scenario in ("dtc_p0420", "mil_on")
        stored = self.read_dtcs("stored")
        return StatusSnapshot(
            mil=mil,
            dtc_count=len(stored) if mil or stored else 0,
            ignition_type="spark",
            monitors=monitors,
            warmups_since_clear=0 if self.scenario == "readiness_incomplete" else 12,
            km_since_clear=0.0 if self.scenario == "readiness_incomplete" else 340.0,
            drive_cycle=dict(monitors),
        )

    def read_dtcs(self, kind: str) -> list[DtcRaw]:
        if self._inject.dtcs_stored is not None or self._inject.dtcs_pending is not None:
            codes = self._inject.dtcs_stored if kind == "stored" else self._inject.dtcs_pending
            return [DtcRaw(code=c, kind=kind) for c in (codes or [])]
        if kind == "stored" and self.scenario in ("dtc_p0420", "mil_on"):
            return [DtcRaw("P0420", "stored")]
        if kind == "pending" and self.scenario == "dtc_pending_p0171":
            return [DtcRaw("P0171", "pending")]
        return []

    def read_freeze_frame(self) -> dict[str, float]:
        if self.scenario not in ("dtc_p0420", "mil_on"):
            return {}
        return {"RPM": 1800.0, "SPEED": 55.0, "COOLANT_TEMP": 88.0, "ENGINE_LOAD": 42.0}

    def read_vin(self) -> str | None:
        return None

    def clear_dtcs(self) -> None:
        self._inject.dtcs_stored = []
        self._inject.dtcs_pending = []
        self._inject.mil = False
        self.scenario = "readiness_incomplete"
        self._inject.monitors = _default_monitors("readiness_incomplete")

    def truth(self) -> SimTruth:
        """Integrate the unbiased scenario from 0 to now. Independent of query rate."""
        step = 0.25
        dist = 0.0
        fuel = 0.0
        moving = 0.0
        idle = 0.0
        t = 0.0
        end = self.t
        while t < end - 1e-9:
            nxt = min(end, t + step)
            a = self._physics(t, 1.0)
            b = self._physics(nxt, 1.0)
            dt = nxt - t
            v = (a["speed_true"] + b["speed_true"]) / 2.0
            dist += v * dt / 3600.0
            fuel += (_fuel_lph(a["maf"]) + _fuel_lph(b["maf"])) / 2.0 * dt / 3600.0
            rpm = (a["rpm"] + b["rpm"]) / 2.0
            if v >= 0.5:
                moving += dt
            elif rpm > 0:
                idle += dt
            t = nxt
        return SimTruth(dist, fuel, moving, idle, end)

    def _physics(self, t: float, bias: float) -> dict[str, float]:
        hybrid = self.vehicle_class == "ford_maverick_2024_hybrid"
        displacement = 2.49 if hybrid else SIM_DISPLACEMENT_L
        return _state(
            self.scenario,
            t,
            bias,
            hybrid=hybrid,
            displacement_l=displacement,
        )

    def advance(self, seconds: float) -> None:
        """Test helper: move scenario time without touching the clock."""
        self._integrate_truth(self.t, self.t + seconds)
        self.t += seconds


def _fuel_lph(maf_gps: float) -> float:
    """Gasoline MAF → L/h using the SPEC §13.3 constants (14.7 AFR, 6.17 lb/gal)."""
    if maf_gps <= 0:
        return 0.0
    m_fuel_gps = maf_gps / 14.7
    rho_g_per_l = 6.17 * 453.59237 / 3.785411784
    return m_fuel_gps * 3600.0 / rho_g_per_l


def _class_pids(vehicle_class: str) -> set[str]:
    base = {
        "STATUS",
        "FUEL_STATUS",
        "ENGINE_LOAD",
        "COOLANT_TEMP",
        "SHORT_FUEL_TRIM_1",
        "LONG_FUEL_TRIM_1",
        "INTAKE_PRESSURE",
        "RPM",
        "SPEED",
        "TIMING_ADVANCE",
        "INTAKE_TEMP",
        "THROTTLE_POS",
        "OBD_COMPLIANCE",
        "RUN_TIME",
        "FUEL_LEVEL",
        "ELM_VOLTAGE",
        "WARMUPS_SINCE_DTC_CLEAR",
        "DISTANCE_SINCE_DTC_CLEAR",
    }
    if vehicle_class == "obd2_1996_slow":
        return base
    # modern_can, both Maverick classes: standard Mode 01 set. No Ford enhanced PIDs.
    return base | {
        "MAF",
        "O2_B1S1",
        "BAROMETRIC_PRESSURE",
        "STATUS_DRIVE_CYCLE",
        "CONTROL_MODULE_VOLTAGE",
        "AMBIANT_AIR_TEMP",
        "OIL_TEMP",
        "FUEL_RATE",
    }


def _default_monitors(scenario: str) -> dict[str, MonitorBit]:
    names = [
        "MISFIRE_MONITORING",
        "FUEL_SYSTEM_MONITORING",
        "COMPONENT_MONITORING",
        "CATALYST_MONITORING",
        "HEATED_CATALYST_MONITORING",
        "EVAPORATIVE_SYSTEM_MONITORING",
        "SECONDARY_AIR_SYSTEM_MONITORING",
        "OXYGEN_SENSOR_MONITORING",
        "OXYGEN_SENSOR_HEATER_MONITORING",
        "EGR_VVT_SYSTEM_MONITORING",
    ]
    monitors = {name: MonitorBit(True, True) for name in names}
    # Heated catalyst is often unsupported on a simple 1996 gas vehicle.
    monitors["HEATED_CATALYST_MONITORING"] = MonitorBit(False, False)
    if scenario == "readiness_incomplete":
        for name in names:
            monitors[name] = MonitorBit(available=True, complete=False)
        monitors["HEATED_CATALYST_MONITORING"] = MonitorBit(False, False)
    if scenario == "mil_on":
        monitors["CATALYST_MONITORING"] = MonitorBit(True, False)
    return monitors
