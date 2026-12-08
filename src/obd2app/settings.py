"""Load and validate ``config.yaml`` and ``vehicle.yaml`` (SPEC §7)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

from obd2app.units import TIRE_RE

ROOT = Path(__file__).resolve().parents[2]


class ConfigError(Exception):
    """Human-readable configuration failure. Startup stops."""


class ReconnectConfig(BaseModel):
    initial_delay_s: float = 1.0
    max_delay_s: float = 30.0
    multiplier: float = 2.0


class BluetoothConfig(BaseModel):
    """Classic SPP is a serial port after the OS pairs. BLE is experimental."""

    kind: Literal["spp", "ble"] = "spp"
    device_name: str = "Android-Vlink"
    pin: str = "1234"
    # Empty UUIDs mean "discover at connect". Fill them only after ble_dump.
    service_uuid: str | None = None
    write_uuid: str | None = None
    notify_uuid: str | None = None


class AdapterConfig(BaseModel):
    mode: Literal["live", "sim", "replay"] = "sim"
    transport: Literal["usb", "bluetooth"] = "usb"
    port: str = "auto"
    baudrate: int | None = None
    protocol: str | None = None
    fast: bool = True
    timeout_s: float = 0.1
    # Used for the first ATZ and protocol search. Bluetooth raises this in live_link().
    connect_timeout_s: float | None = None
    check_voltage: bool = True
    wake_on_connect: bool = False
    bluetooth: BluetoothConfig = Field(default_factory=BluetoothConfig)
    reconnect: ReconnectConfig = Field(default_factory=ReconnectConfig)


VehicleClassName = Literal[
    "obd2_1996_slow",
    "modern_can",
    "ford_maverick_2024_hybrid",
    "ford_maverick_2024_ecoboost",
]


class SimConfig(BaseModel):
    scenario: str = "city_loop"
    vehicle_class: VehicleClassName = "ford_maverick_2024_hybrid"
    speed_factor: float = 1.0
    seed: int = 1234
    sleep_latency: bool = False
    start_s: float = 0.0


class ReplayConfig(BaseModel):
    file: str = "fixtures/captures/sim_city_loop.obdcap"
    speed_factor: float = 1.0
    loop: bool = True


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8000
    auth_token_env: str = "OBD2APP_TOKEN"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])
    upload_max_bytes: int = 2_000_000_000


class StorageConfig(BaseModel):
    data_dir: str = "./var"
    keep_raw_samples_days: int = 30


class PollTiers(BaseModel):
    A: float = 0.5
    B: float = 2.0
    C: float = 10.0
    D: float = 60.0


class PollingConfig(BaseModel):
    max_utilization: float = 0.85
    rtt_ewma_alpha: float = 0.2
    tiers: PollTiers = Field(default_factory=PollTiers)
    A_max_period_s: float = 1.0
    dashboard_only_visible: bool = True


class UnitsConfig(BaseModel):
    distance: Literal["mi", "km"] = "mi"
    speed: Literal["mph", "kph"] = "mph"
    volume: Literal["gal", "L"] = "gal"
    temp: Literal["F", "C"] = "F"
    pressure: Literal["psi", "kPa"] = "psi"
    economy: Literal["mpg", "l_per_100km"] = "mpg"


class OdometerConfig(BaseModel):
    max_hold_s: float = 2.0
    gap_threshold_s: float = 5.0
    min_integrate_kph: float = 0.5
    min_calibration_km: float = 50.0  # [HEURISTIC] SPEC §12.3
    flush_s: float = 10.0


class FuelConfig(BaseModel):
    method: Literal["auto", "fuel_rate_pid", "maf", "speed_density"] = "auto"
    apply_fuel_trims: bool = False
    volumetric_efficiency_pct: float = 80.0  # [HEURISTIC] SPEC §13.4
    below_speed_show_rate_kph: float = 5.0


class TripStart(BaseModel):
    rpm_gt: float = 300


class TripEnd(BaseModel):
    rpm_eq_0_for_s: float = 120
    or_disconnect_for_s: float = 300


class TripsConfig(BaseModel):
    start_when: TripStart = Field(default_factory=TripStart)
    end_when: TripEnd = Field(default_factory=TripEnd)


class CoolantAnomaly(BaseModel):
    baseline_window_trips: int = 10
    over_baseline_c: float = 8
    sustained_s: float = 120
    rise_c_per_min: float = 1.5


class FuelTrimAnomaly(BaseModel):
    abs_pct: float = 10
    sustained_s: float = 120


class AnomalyConfig(BaseModel):
    enabled: bool = True
    coolant: CoolantAnomaly = Field(default_factory=CoolantAnomaly)
    fuel_trim: FuelTrimAnomaly = Field(default_factory=FuelTrimAnomaly)
    voltage_running_low_v: float = 13.0


class ManualConfig(BaseModel):
    semantic_search: bool = False


class SafetyConfig(BaseModel):
    allow_clear_dtc: bool = False
    refuse_clear_if_moving: bool = True


class CaptureConfig(BaseModel):
    auto_record_trips: bool = False


class MaintenanceConfig(BaseModel):
    due_soon_pct: float = 10.0  # [HEURISTIC]
    due_soon_days: int = 30


class AppConfig(BaseModel):
    adapter: AdapterConfig = Field(default_factory=AdapterConfig)
    sim: SimConfig = Field(default_factory=SimConfig)
    replay: ReplayConfig = Field(default_factory=ReplayConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    storage: StorageConfig = Field(default_factory=StorageConfig)
    polling: PollingConfig = Field(default_factory=PollingConfig)
    units: UnitsConfig = Field(default_factory=UnitsConfig)
    odometer: OdometerConfig = Field(default_factory=OdometerConfig)
    fuel: FuelConfig = Field(default_factory=FuelConfig)
    trips: TripsConfig = Field(default_factory=TripsConfig)
    anomalies: AnomalyConfig = Field(default_factory=AnomalyConfig)
    manual: ManualConfig = Field(default_factory=ManualConfig)
    safety: SafetyConfig = Field(default_factory=SafetyConfig)
    capture: CaptureConfig = Field(default_factory=CaptureConfig)
    maintenance: MaintenanceConfig = Field(default_factory=MaintenanceConfig)


class TireSpec(BaseModel):
    size: str

    @field_validator("size")
    @classmethod
    def _size(cls, value: str) -> str:
        if not TIRE_RE.match(value.strip().replace(" ", "")):
            raise ValueError(f"tire size {value!r} must look like 265/70R16 or LT265/75R16")
        return value.strip()


class EngineSpec(BaseModel):
    description: str | None = None
    displacement_l: float | None = None
    cylinders: int | None = None
    cycle: Literal["four_stroke"] = "four_stroke"
    aspiration: Literal["naturally_aspirated", "turbo", "supercharged"] = "naturally_aspirated"


class FuelSpec(BaseModel):
    type: Literal["gasoline", "diesel", "custom"] = "gasoline"
    afr_stoich: float | None = 14.7
    density_lb_per_gal: float | None = 6.17
    tank_gal: float | None = None


class SpeedCorrection(BaseModel):
    manual_factor: float = 1.0


class OdometerAnchorSpec(BaseModel):
    anchor_miles: float | None = None
    anchor_date: str | None = None


class ThermalSpec(BaseModel):
    coolant_warn_c: float | None = None
    coolant_crit_c: float | None = None


class EmissionsSpec(BaseModel):
    rule_set: Literal["ca_bar_2015", "custom", "none"] = "ca_bar_2015"


class ServiceManualSpec(BaseModel):
    path: str | None = None
    title: str | None = None


class MaintenanceItemSpec(BaseModel):
    name: str
    interval_miles: float | None = None
    interval_months: int | None = None
    category: str | None = None
    notes: str | None = None


class HotspotSpec(BaseModel):
    """Percent position on the vehicle image. ``watches`` names maintenance categories."""

    id: str
    label: str
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)
    watches: list[str] = Field(default_factory=list)


class ImageSourceSpec(BaseModel):
    src: str
    width: int


class VehicleImageSpec(BaseModel):
    """Hero photo. Paths are site URLs, not filesystem paths."""

    alt: str
    jpeg: str
    webp: str | None = None
    width: int = 1280
    height: int = 720
    sources: list[ImageSourceSpec] = Field(default_factory=list)
    jpeg_sources: list[ImageSourceSpec] = Field(default_factory=list)
    hotspots: list[HotspotSpec] = Field(default_factory=list)
    note: str | None = None


class AppearanceSpec(BaseModel):
    """Paint is an approximation for the illustration. Ford does not publish sRGB values."""

    paint: str = "atlas_blue"
    paint_name: str = "Atlas Blue Metallic"
    paint_code: str = "B3"
    paint_hex: str = "#1B4E8C"


class PowertrainSpec(BaseModel):
    variant: str = "unspecified"
    hybrid: bool = False
    notes: str | None = None


class TiresSpec(BaseModel):
    stock: TireSpec
    current: TireSpec
    pressure_unit: str = "psi"


class VehicleProfile(BaseModel):
    name: str = "My truck"
    year: int = 1996
    make: str = "EXAMPLE"
    model: str = "EXAMPLE"
    trim: str | None = None
    vin: str | None = None
    engine: EngineSpec = Field(default_factory=EngineSpec)
    fuel: FuelSpec = Field(default_factory=FuelSpec)
    tires: TiresSpec = Field(
        default_factory=lambda: TiresSpec(
            stock=TireSpec(size="265/70R16"),
            current=TireSpec(size="265/70R16"),
        )
    )
    speed_correction: SpeedCorrection = Field(default_factory=SpeedCorrection)
    odometer: OdometerAnchorSpec = Field(default_factory=OdometerAnchorSpec)
    thermal: ThermalSpec = Field(default_factory=ThermalSpec)
    emissions: EmissionsSpec = Field(default_factory=EmissionsSpec)
    service_manual: ServiceManualSpec = Field(default_factory=ServiceManualSpec)
    maintenance: list[MaintenanceItemSpec] = Field(default_factory=list)
    appearance: AppearanceSpec = Field(default_factory=AppearanceSpec)
    image: VehicleImageSpec | None = None
    powertrain: PowertrainSpec = Field(default_factory=PowertrainSpec)

    @model_validator(mode="after")
    def _rules(self) -> VehicleProfile:
        if self.year < 1996:
            raise ValueError("vehicle.year must be 1996 or newer (OBD-II)")
        if self.fuel.type != "gasoline" and (
            self.fuel.afr_stoich is None or self.fuel.density_lb_per_gal is None
        ):
            raise ValueError(
                "fuel.type is not gasoline: set both afr_stoich and density_lb_per_gal"
            )
        return self

    def tire_stock(self) -> str | None:
        return self.tires.stock.size

    def tire_current(self) -> str | None:
        return self.tires.current.size


class VehicleFile(BaseModel):
    vehicle: VehicleProfile


def _read_yaml(path: Path) -> dict[str, object]:
    if not path.is_file():
        raise ConfigError(f"missing config file: {path}")
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if loaded is None:
        return {}
    if not isinstance(loaded, dict):
        raise ConfigError(f"{path} must be a YAML mapping")
    result: dict[str, object] = {}
    for key, value in loaded.items():
        result[str(key)] = value
    return result


def _resolve(name: str, env: str) -> Path:
    override = os.environ.get(env)
    if override:
        return Path(override)
    preferred = ROOT / "config" / name
    if name == "vehicle.yaml":
        if preferred.is_file():
            return preferred
        # Confirmed owner vehicle. Generic example remains for a different truck.
        maverick = ROOT / "config" / "vehicles" / "ford-maverick-2024.yaml"
        if maverick.is_file():
            return maverick
    example = ROOT / "config" / name.replace(".yaml", ".example.yaml")
    if preferred.is_file():
        return preferred
    return example


def load_config() -> AppConfig:
    path = _resolve("config.yaml", "OBD2APP_CONFIG")
    try:
        cfg = AppConfig.model_validate(_read_yaml(path))
    except ConfigError:
        raise
    except Exception as exc:
        raise ConfigError(f"invalid {path}: {exc}") from exc
    mode = os.environ.get("OBD2APP_MODE")
    if mode in ("live", "sim", "replay"):
        cfg.adapter.mode = mode  # type: ignore[assignment]  # narrowed above
    transport = os.environ.get("OBD2APP_TRANSPORT")
    if transport in ("usb", "bluetooth"):
        cfg.adapter.transport = transport  # type: ignore[assignment]
    kind = os.environ.get("OBD2APP_BT_KIND")
    if kind in ("spp", "ble"):
        cfg.adapter.bluetooth.kind = kind  # type: ignore[assignment]
    scenario = os.environ.get("OBD2APP_SIM_SCENARIO")
    if scenario:
        cfg.sim.scenario = scenario
    klass = os.environ.get("OBD2APP_SIM_CLASS")
    allowed = (
        "obd2_1996_slow",
        "modern_can",
        "ford_maverick_2024_hybrid",
        "ford_maverick_2024_ecoboost",
    )
    if klass in allowed:
        cfg.sim.vehicle_class = klass  # type: ignore[assignment]
    speed = os.environ.get("OBD2APP_SIM_SPEED")
    if speed:
        cfg.sim.speed_factor = float(speed)
    seed = os.environ.get("OBD2APP_SIM_SEED")
    if seed:
        cfg.sim.seed = int(seed)
    if os.environ.get("OBD2APP_SIM_SLEEP") == "1":
        cfg.sim.sleep_latency = True
    start_s = os.environ.get("OBD2APP_SIM_START_S")
    if start_s:
        cfg.sim.start_s = float(start_s)
    data_dir = os.environ.get("OBD2APP_DATA_DIR")
    if data_dir:
        cfg.storage.data_dir = data_dir
    if os.environ.get("OBD2APP_ALLOW_CLEAR_DTC") == "1":
        cfg.safety.allow_clear_dtc = True
    token = os.environ.get(cfg.server.auth_token_env, "")
    if cfg.server.host not in ("127.0.0.1", "localhost", "::1") and not token:
        raise ConfigError(
            f"refusing to bind {cfg.server.host}: set {cfg.server.auth_token_env} to a non-empty token"
        )
    return cfg


def load_vehicle() -> VehicleProfile:
    path = _resolve("vehicle.yaml", "OBD2APP_VEHICLE")
    raw = _read_yaml(path)
    variant = os.environ.get("OBD2APP_VARIANT")
    if "variants" in raw:
        raw = _select_variant(raw, variant)
    try:
        wrapped = VehicleFile.model_validate(raw)
    except ConfigError:
        raise
    except Exception as exc:
        raise ConfigError(f"invalid {path}: {exc}") from exc
    return wrapped.vehicle


def _select_variant(raw: dict[str, object], variant: str | None) -> dict[str, object]:
    """Pick `variants.<name>.vehicle` and keep appearance from the file root."""
    variants = raw.get("variants")
    if not isinstance(variants, dict):
        raise ConfigError("vehicle file variants must be a mapping")
    name = variant or raw.get("active_variant") or "hybrid"
    if not isinstance(name, str) or name not in variants:
        known = ", ".join(str(key) for key in variants)
        raise ConfigError(f"unknown variant {name!r}; choose one of: {known}")
    chosen = variants[name]
    if not isinstance(chosen, dict) or not isinstance(chosen.get("vehicle"), dict):
        raise ConfigError(f"variant {name} is missing a vehicle mapping")
    vehicle = dict(chosen["vehicle"])
    if "appearance" in raw and "appearance" not in vehicle:
        vehicle["appearance"] = raw["appearance"]
    if "image" in raw and "image" not in vehicle:
        vehicle["image"] = raw["image"]
    return {"vehicle": vehicle}


def data_dir(cfg: AppConfig) -> Path:
    path = Path(cfg.storage.data_dir)
    if not path.is_absolute():
        path = ROOT / path
    path.mkdir(parents=True, exist_ok=True)
    return path
