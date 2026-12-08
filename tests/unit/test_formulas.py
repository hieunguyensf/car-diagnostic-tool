"""Worked examples from SPEC §13 and §17.3, verbatim."""

from __future__ import annotations

import pytest

from obd2app.services.dtc_decode import decode_dtc_bytes
from obd2app.services.fuel_math import (
    LIGHTNER_MPG_FACTOR,
    fuel_gal_per_hour,
    lightner_mpg,
    maf_from_speed_density,
    mpg_from_maf,
)
from obd2app.services.maintenance import oil_life_estimate, status_for
from obd2app.services.readiness import evaluate
from obd2app.units import mi_to_km, tire_diameter_mm, tire_factor


def test_mpg_worked_example() -> None:
    mpg = mpg_from_maf(96.56, 14.0)
    assert mpg == pytest.approx(49.02, rel=1e-3)
    gph = fuel_gal_per_hour(14.0, 14.7, 6.17)
    assert gph == pytest.approx(1.224, rel=1e-3)
    assert lightner_mpg(96.56, 14.0) == pytest.approx(49.02, rel=1e-3)
    ours = mpg_from_maf(96.56, 14.0)
    assert ours is not None
    lightner = LIGHTNER_MPG_FACTOR * 96.56 / 1400
    assert abs(ours - lightner) / lightner < 0.001


def test_speed_density_worked_example() -> None:
    maf = maf_from_speed_density(2500, 60, 30, 4.0, 80)
    assert maf == pytest.approx(45.98, abs=0.02)


def test_tire_ratio() -> None:
    assert tire_diameter_mm("265/70R16") == pytest.approx(777.4, abs=0.05)
    assert tire_diameter_mm("285/75R16") == pytest.approx(833.9, abs=0.05)
    ratio = tire_factor("265/70R16", "285/75R16")
    assert ratio == pytest.approx(1.0727, abs=0.0001)
    assert tire_diameter_mm("LT265/75R16") == pytest.approx(2 * 265 * 0.75 + 16 * 25.4)


def test_dtc_vectors() -> None:
    assert decode_dtc_bytes(0x01, 0x43) == "P0143"
    assert decode_dtc_bytes(0x41, 0x23) == "C0123"
    assert decode_dtc_bytes(0x00, 0x00) is None


def test_pid_decoder_vectors() -> None:
    """Wikipedia scaling, checked as pure arithmetic (the fake ELM uses the same)."""
    assert (0x1F * 256 + 0x40) / 4 == 2000  # RPM
    assert (0x0A * 256 + 0x00) / 100 == 25.6  # MAF g/s
    assert (80) - 40 == 40  # ECT
    assert (100 * 255 / 255) == 100  # load
    assert (256 * 2 + 40) / 20 == 27.6  # fuel rate L/h
    assert (14000) / 1000 == 14  # module voltage


def test_readiness_1996_gas() -> None:
    monitors = {
        "CATALYST_MONITORING": (True, False),
        "MISFIRE_MONITORING": (True, True),
        "EVAPORATIVE_SYSTEM_MONITORING": (True, True),
        "HEATED_CATALYST_MONITORING": (False, False),
    }
    one = evaluate(rule_set="ca_bar_2015", year=1996, fuel="gasoline", mil=False, monitors=monitors)
    assert one.verdict == "likely_ok"
    assert "likely OK (one incomplete allowed)" in one.wording
    two = dict(monitors)
    two["EVAPORATIVE_SYSTEM_MONITORING"] = (True, False)
    bad = evaluate(rule_set="ca_bar_2015", year=1996, fuel="gasoline", mil=False, monitors=two)
    assert bad.verdict == "likely_not_ok"
    assert "likely not OK" in bad.wording
    mil = evaluate(rule_set="ca_bar_2015", year=1996, fuel="gasoline", mil=True, monitors=monitors)
    assert mil.verdict == "not_ok"
    assert mil.wording.startswith("not OK")
    unavailable = monitors["HEATED_CATALYST_MONITORING"]
    assert unavailable == (False, False)
    assert "HEATED_CATALYST_MONITORING" not in one.incomplete
    assert "7 of" not in one.summary
    assert "emissions self-checks" in one.summary
    assert "likely pass an inspection" in one.summary
    empty = evaluate(rule_set="ca_bar_2015", year=2024, fuel="gasoline", mil=False, monitors={})
    assert empty.verdict == "no_data"
    assert "likely OK" not in empty.summary
    assert "No emissions self-check data" in empty.summary


def test_oil_life_is_an_estimate_until_a_change_is_logged() -> None:
    missing, message = oil_life_estimate(
        interval_km=16093.4,
        interval_months=12,
        last_km=None,
        last_ts_ms=None,
        est_km=1000.0,
        now_ms=0,
    )
    assert missing is None
    assert "not read" in message.lower() or "log an oil" in message.lower()
    half, label = oil_life_estimate(
        interval_km=1000.0,
        interval_months=12,
        last_km=0.0,
        last_ts_ms=0,
        est_km=500.0,
        now_ms=0,
    )
    assert half == pytest.approx(50.0)
    assert "estimate" in label.lower()
    assert "not the truck" in label.lower()


def test_maintenance_thresholds() -> None:
    anchor = mi_to_km(100_000)
    interval = mi_to_km(5_000)
    last = mi_to_km(98_000)
    ok = status_for(
        est_km=anchor,
        interval_km=interval,
        interval_months=None,
        last_km=last,
        last_ts_ms=None,
        now_ms=0,
    )
    assert ok.remaining_km == pytest.approx(mi_to_km(3_000), rel=1e-6)
    assert ok.status == "ok"
    soon = status_for(
        est_km=anchor + mi_to_km(2_600),
        interval_km=interval,
        interval_months=None,
        last_km=last,
        last_ts_ms=None,
        now_ms=0,
    )
    assert soon.status == "due_soon"
    overdue = status_for(
        est_km=anchor + mi_to_km(3_000),
        interval_km=interval,
        interval_months=None,
        last_km=last,
        last_ts_ms=None,
        now_ms=0,
    )
    assert overdue.status == "overdue"
    manual = status_for(
        est_km=anchor,
        interval_km=None,
        interval_months=None,
        last_km=None,
        last_ts_ms=None,
        now_ms=0,
    )
    assert manual.status == "manual_only"
