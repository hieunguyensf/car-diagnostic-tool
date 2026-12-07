"""2024 Maverick hybrid: a stopped gasoline engine is not 0 mpg."""

from obd2app.core.clock import VirtualClock
from obd2app.settings import load_vehicle
from obd2app.sources.sim_source import SimSource


def test_default_profile_is_the_hybrid(monkeypatch) -> None:
    monkeypatch.delenv("OBD2APP_VEHICLE", raising=False)
    monkeypatch.delenv("OBD2APP_VARIANT", raising=False)
    vehicle = load_vehicle()
    assert vehicle.year == 2024
    assert vehicle.model == "Maverick"
    assert vehicle.powertrain.hybrid is True
    assert vehicle.powertrain.variant == "hybrid"
    assert vehicle.fuel.tank_gal == 13.8
    assert vehicle.engine.displacement_l == 2.49
    assert vehicle.appearance.paint_code == "B3"
    assert vehicle.image is not None
    assert vehicle.image.jpeg.endswith("atlas-blue-1280.jpg")
    assert vehicle.image.webp is not None and vehicle.image.webp.endswith(".webp")
    assert {spot.id for spot in vehicle.image.hotspots} == {"engine", "wheel", "battery"}
    assert "personal use" in (vehicle.image.note or "")
    assert vehicle.tires.current.size == "225/65R17"
    oil = next(item for item in vehicle.maintenance if item.name == "Engine oil & filter")
    assert oil.interval_miles == 10000
    assert oil.interval_months == 12


def test_ecoboost_variant_is_selectable(monkeypatch) -> None:
    monkeypatch.setenv("OBD2APP_VARIANT", "ecoboost")
    vehicle = load_vehicle()
    assert vehicle.powertrain.hybrid is False
    assert vehicle.fuel.tank_gal == 16.5
    assert vehicle.engine.aspiration == "turbo"


def test_warm_hybrid_stops_the_engine_at_low_speed() -> None:
    clock = VirtualClock()
    sim = SimSource(
        scenario="city_loop",
        vehicle_class="ford_maverick_2024_hybrid",
        clock=clock,
    )
    sim.connect()
    clock.advance(300)
    rpm = sim.query("RPM")
    speed = sim.query("SPEED")
    maf = sim.query("MAF")
    rate = sim.query("FUEL_RATE")
    assert rpm.ok and rpm.value == 0
    assert isinstance(speed.value, float) and speed.value < 5
    assert maf.ok and maf.value == 0 and maf.reason != "maf_zero_glitch"
    assert rate.ok and rate.value == 0


def test_start_offset_opens_already_in_electric_drive() -> None:
    sim = SimSource(scenario="city_loop", vehicle_class="ford_maverick_2024_hybrid", start_s=300)
    sim.connect()
    rpm = sim.query("RPM")
    assert rpm.ok and rpm.value == 0


def test_ecoboost_sim_keeps_the_engine_running() -> None:
    clock = VirtualClock()
    sim = SimSource(
        scenario="city_loop",
        vehicle_class="ford_maverick_2024_ecoboost",
        clock=clock,
    )
    sim.connect()
    clock.advance(300)
    rpm = sim.query("RPM")
    assert rpm.ok and isinstance(rpm.value, float) and rpm.value > 400
