"""python-OBD 0.7.3 talks to fake_elm327 over socket:// and only sends reads."""

from __future__ import annotations

import obd

from obd2app.sources.allowlist import wire_line_ok
from obd2app.sources.fake_elm327 import FakeElm327
from obd2app.sources.pyobd_source import PyObdSource
from obd2app.sources.sim_source import SimSource


def test_socket_connect_reaches_car_connected() -> None:
    fake = FakeElm327(SimSource(vehicle_class="modern_can", scenario="dtc_p0420"))
    fake.start()
    try:
        connection = obd.OBD(fake.url, fast=False, timeout=1)
        try:
            assert str(connection.status()) == "Car Connected"
            rpm = connection.query(obd.commands.RPM)
            assert not rpm.is_null()
            assert float(rpm.value.magnitude) == 800
            codes = connection.query(obd.commands.GET_DTC)
            assert codes.value[0][0] == "P0420"
        finally:
            connection.close()
        for line in fake.log:
            assert wire_line_ok(line), line
        assert "04" not in {line.strip().upper() for line in fake.log}
    finally:
        fake.stop()


def test_pyobd_source_round_trip_and_guarded_clear() -> None:
    fake = FakeElm327(SimSource(vehicle_class="modern_can", scenario="dtc_p0420"))
    fake.start()
    try:
        source = PyObdSource(
            port=fake.url,
            baudrate=38400,
            protocol=None,
            fast=False,
            timeout_s=1,
            check_voltage=True,
        )
        info = source.connect()
        assert info.state == "CAR_CONNECTED"
        sample = source.query("RPM")
        assert sample.ok and sample.value == 800
        codes = source.read_dtcs("stored")
        assert [item.code for item in codes] == ["P0420"]
        source.clear_dtcs()
        assert source.read_dtcs("stored") == []
        assert any(line.strip() == "04" for line in fake.log)
        for line in fake.log:
            assert wire_line_ok(line, allow_clear=True), line
        source.close()
    finally:
        fake.stop()
