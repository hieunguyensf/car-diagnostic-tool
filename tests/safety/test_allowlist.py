"""Safety net: the allow-list is the only thing that stops Mode 04."""

from __future__ import annotations

from pathlib import Path

import pytest

from obd2app.sources.allowlist import ForbiddenCommand, assert_vehicle_command, wire_line_ok
from obd2app.sources.pyobd_source import library_commands, library_parse_dtc

ROOT = Path(__file__).resolve().parents[2]


def test_library_commands_are_classified() -> None:
    for name, command in library_commands():
        if (
            command.upper().startswith("06")
            or name.startswith("MIDS_")
            or name.startswith("MONITOR_")
        ):
            with pytest.raises(ForbiddenCommand):
                assert_vehicle_command(command)
            continue
        if command.upper() == "04" or name == "CLEAR_DTC":
            with pytest.raises(ForbiddenCommand):
                assert_vehicle_command(command)
            assert_vehicle_command(command, clear=True)
            continue
        assert_vehicle_command(command)


def test_raw_hex_passthrough_rejected() -> None:
    with pytest.raises(ForbiddenCommand):
        assert_vehicle_command("22F190")
    with pytest.raises(ForbiddenCommand):
        assert_vehicle_command("0801")  # Mode 08 actuator test
    # Adapter housekeeping that python-OBD sends itself is not a vehicle write.
    assert_vehicle_command("AT SH 7E0")


def test_wire_regex_matches_observed_init() -> None:
    for line in [
        "\x7f\x7f",
        "ATZ",
        "ATE0",
        "ATH1",
        "ATL0",
        "AT RV",
        "ATSP0",
        "0100",
        "ATDPN",
        "0120",
        "0140",
        "0600",
        "0900",
        "010C",
        "03",
        "",
    ]:
        assert wire_line_ok(line)
    assert not wire_line_ok("04")
    assert wire_line_ok("04", allow_clear=True)


def test_decoder_matches_library() -> None:
    assert library_parse_dtc(0x01, 0x43) == "P0143"
    assert library_parse_dtc(0x41, 0x23) == "C0123"
    assert library_parse_dtc(0x00, 0x00) is None


def test_no_force_query_outside_pyobd_source() -> None:
    offenders: list[str] = []
    for path in (ROOT / "src").rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        if "force=True" in text and path.name != "pyobd_source.py":
            offenders.append(str(path))
    assert offenders == []


def test_only_pyobd_source_imports_obd() -> None:
    offenders: list[str] = []
    for path in (ROOT / "src" / "obd2app").rglob("*.py"):
        if path.name == "pyobd_source.py":
            continue
        text = path.read_text(encoding="utf-8")
        if "import obd" in text:
            offenders.append(str(path))
    assert offenders == []
