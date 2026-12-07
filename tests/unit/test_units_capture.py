"""Unit round-trips and a capture that replays to the same distance."""

from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from obd2app.core.capture import CaptureHeader, CaptureWriter, read_capture
from obd2app.core.clock import VirtualClock
from obd2app.services.odometer import Integrator
from obd2app.sources.base import Sample
from obd2app.sources.replay_source import ReplaySource
from obd2app.units import (
    c_to_f,
    display_distance,
    f_to_c,
    gal_to_l,
    km_to_mi,
    kpa_to_psi,
    l_to_gal,
    mi_to_km,
    psi_to_kpa,
)


@given(st.floats(min_value=-40, max_value=200, allow_nan=False))
def test_temperature_round_trip(value: float) -> None:
    assert f_to_c(c_to_f(value)) == pytest.approx(value)


@given(st.floats(min_value=0, max_value=500, allow_nan=False))
def test_distance_and_volume_round_trip(value: float) -> None:
    assert mi_to_km(km_to_mi(value)) == pytest.approx(value)
    assert gal_to_l(l_to_gal(value)) == pytest.approx(value, rel=1e-9)
    assert psi_to_kpa(kpa_to_psi(value)) == pytest.approx(value, rel=1e-6)


def test_display_rounds_whole_miles_when_uncertain() -> None:
    assert display_distance(160.9344, "mi", uncertainty_km=10) == "100 mi"
    text = display_distance(1.609344, "mi", uncertainty_km=0.1)
    assert text.endswith(" mi")


def test_capture_replay_preserves_distance(tmp_path: Path) -> None:
    path = tmp_path / "drive.obdcap.gz"
    header = CaptureHeader(
        created="2026-12-07T00:00:00Z",
        source="sim",
        adapter={
            "port": "sim://local",
            "protocol_name": "ISO 15765-4 (CAN 11/500)",
            "protocol_id": "6",
            "voltage_v": 12.6,
        },
        vehicle={"year": 1996, "make": "EXAMPLE", "model": "EXAMPLE", "vin": None},
        supported=[{"key": "SPEED", "mode": 1, "pid": 13, "unit": "kph"}],
    )
    writer = CaptureWriter(path, header)
    writer.event(0, "connection", state="CAR_CONNECTED")
    for index in range(11):
        writer.sample(
            float(index),
            Sample(float(index), 1_700_000_000 + index, "SPEED", 100.0, "kph", 20.0, True),
        )
    writer.event(5, "dtc", stored=["P0420"], pending=[])
    writer.close()
    loaded, rows = read_capture(path)
    assert loaded["pii_scrubbed"] is True
    assert loaded["vehicle"]["vin"] is None  # type: ignore[index]
    clock = VirtualClock()
    replay = ReplaySource(path, clock=clock, speed_factor=1)
    replay.connect()
    info = replay.info()
    assert info.mode == "replay"
    assert info.protocol_id == "6"
    assert replay.supported()[0].key == "SPEED"
    clock.advance(10.1)
    samples = replay.ready()
    speeds = [sample for sample in samples if sample.key == "SPEED"]
    assert len(speeds) == 11
    direct = Integrator()
    for index, sample in enumerate(speeds):
        assert sample.ok and sample.value == 100.0
        direct.step(float(index), 100.0, True)
    assert direct.distance_km == pytest.approx(100 * 10 / 3600)
    assert replay.query("SPEED").value == 100.0
    assert replay.read_dtcs("stored")[0].code == "P0420"
    assert replay.read_freeze_frame() == {}
    assert replay.read_vin() is None
    replay.clear_dtcs()
    assert replay.read_dtcs("stored") == []
    replay.seek(0)
    assert replay.status() == "CAR_CONNECTED"
    assert rows[0]["type"] == "event"
