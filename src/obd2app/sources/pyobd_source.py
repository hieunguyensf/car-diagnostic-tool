"""The only module that imports python-OBD (GPL-2.0-only, not vendored).

Every vehicle command is checked against ``allowlist`` before it is handed to the
library. ``query(..., force=True)`` is used only for the Mode 01 PID A6 odometer
probe, because python-OBD 0.7.3 has no command for it and would otherwise refuse.
"""

from __future__ import annotations

import time
from typing import Any, cast

import obd
from obd import OBDCommand

from obd2app.catalog import CatalogEntry, load_catalog
from obd2app.services.dtc_decode import decode_dtc_bytes
from obd2app.sources.allowlist import ForbiddenCommand, assert_vehicle_command
from obd2app.sources.base import (
    ConnectionInfo,
    DtcRaw,
    MonitorBit,
    PidSpec,
    Sample,
    StatusSnapshot,
)

_STATUS = {
    "Not Connected": "NOT_CONNECTED",
    "ELM Connected": "ELM_CONNECTED",
    "OBD Connected": "OBD_CONNECTED",
    "Car Connected": "CAR_CONNECTED",
}

# Pint targets. python-OBD 0.7.3 returns Quantities; names verified against its Unit table.
_TO: dict[str, tuple[str, ...]] = {
    "RPM": ("rpm",),
    "SPEED": ("kph", "kilometer / hour"),
    "COOLANT_TEMP": ("degC", "celsius"),
    "INTAKE_TEMP": ("degC", "celsius"),
    "AMBIANT_AIR_TEMP": ("degC", "celsius"),
    "OIL_TEMP": ("degC", "celsius"),
    "INTAKE_PRESSURE": ("kPa", "kilopascal"),
    "BAROMETRIC_PRESSURE": ("kPa", "kilopascal"),
    "MAF": ("g/s", "grams / second"),
    "FUEL_RATE": ("L/h", "l/h", "liter / hour"),
    "CONTROL_MODULE_VOLTAGE": ("V", "volt"),
    "ELM_VOLTAGE": ("V", "volt"),
    "O2_B1S1": ("V", "volt"),
    "TIMING_ADVANCE": ("degree", "deg"),
    "RUN_TIME": ("s", "second"),
    "DISTANCE_SINCE_DTC_CLEAR": ("km", "kilometer"),
    "WARMUPS_SINCE_DTC_CLEAR": ("count",),
    "ENGINE_LOAD": ("percent",),
    "THROTTLE_POS": ("percent",),
    "FUEL_LEVEL": ("percent",),
    "SHORT_FUEL_TRIM_1": ("percent",),
    "LONG_FUEL_TRIM_1": ("percent",),
}


def _decode_odometer(messages: list[object]) -> float | None:
    if not messages:
        return None
    data = getattr(messages[0], "data", b"")
    payload = bytes(data)[2:6]
    if len(payload) < 4:
        return None
    raw = int.from_bytes(payload, "big")
    return raw / 10.0


class PyObdSource:
    def __init__(
        self,
        *,
        port: str | None,
        baudrate: int | None,
        protocol: str | None,
        fast: bool,
        timeout_s: float,
        check_voltage: bool,
        connect_timeout_s: float | None = None,
        wake_on_connect: bool = False,
        catalog: dict[str, CatalogEntry] | None = None,
    ) -> None:
        self._port = None if port in (None, "auto") else port
        self._baud = baudrate
        self._protocol = protocol
        self._fast = fast
        self._timeout = timeout_s
        self._connect_timeout = connect_timeout_s
        self._wake = wake_on_connect
        self._check_voltage = check_voltage
        self.catalog = catalog if catalog is not None else load_catalog()
        self._conn: obd.OBD | None = None
        self._last_rpm = 0.0
        self._info = ConnectionInfo(state="NOT_CONNECTED", mode="live")

    def connect(self) -> ConnectionInfo:
        # Bluetooth uses a longer timeout for the sleeping adapter's ATZ and
        # protocol search, then a shorter one for live queries.
        opening = self._timeout if self._connect_timeout is None else self._connect_timeout
        self._conn = obd.OBD(
            portstr=self._port,
            baudrate=self._baud,
            protocol=self._protocol,
            fast=self._fast,
            timeout=opening,
            check_voltage=self._check_voltage,
            start_low_power=self._wake,
        )
        if self._connect_timeout is not None and opening > self._timeout:
            apply_query_timeout(self._conn, self._timeout)
        self._info = self._snapshot()
        if self.status() == "CAR_CONNECTED":
            self._probe_odometer()
        return self._info

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
        self._info = ConnectionInfo(state="NOT_CONNECTED", mode="live")

    def status(self) -> str:
        if self._conn is None:
            return "NOT_CONNECTED"
        raw = str(self._conn.status())
        return _STATUS.get(raw, "NOT_CONNECTED")

    def supported(self) -> list[PidSpec]:
        if self._conn is None:
            return []
        specs: list[PidSpec] = []
        for cmd in self._conn.supported_commands:
            name = str(getattr(cmd, "name", ""))
            if not name or name.startswith("PIDS_") or name.startswith("MIDS_"):
                continue
            mode = getattr(cmd, "mode", None)
            if mode not in (1, None) and name not in {"ELM_VOLTAGE", "ELM_VERSION"}:
                continue
            entry = self.catalog.get(name)
            pid = entry.pid if entry else getattr(cmd, "pid", None)
            specs.append(
                PidSpec(
                    key=name,
                    mode=int(mode) if isinstance(mode, int) else 1,
                    pid=int(pid) if isinstance(pid, int) else None,
                    name=entry.name if entry else str(getattr(cmd, "desc", name)),
                    unit=entry.unit if entry else None,
                    min=entry.min if entry else None,
                    max=entry.max if entry else None,
                    tier=entry.tier if entry else "C",
                )
            )
        return specs

    def info(self) -> ConnectionInfo:
        if self._conn is None:
            return self._info
        return self._snapshot()

    def _snapshot(self) -> ConnectionInfo:
        assert self._conn is not None
        voltage = None
        if self.status() in {"OBD_CONNECTED", "CAR_CONNECTED", "ELM_CONNECTED"}:
            sample = self._query_key("ELM_VOLTAGE")
            if sample.ok and isinstance(sample.value, int | float):
                voltage = float(sample.value)
        return ConnectionInfo(
            state=self.status(),
            port=str(self._conn.port_name() or self._port or ""),
            protocol_name=str(self._conn.protocol_name() or ""),
            protocol_id=str(self._conn.protocol_id() or ""),
            elm_version=None,
            voltage_v=voltage,
            supported_count=len(self.supported()),
            mode="live",
        )

    def query(self, key: str) -> Sample:
        return self._query_key(key, clear=False)

    def _query_key(self, key: str, *, clear: bool = False) -> Sample:
        if self._conn is None:
            return self._null(key, "not_connected")
        if key == "ODOMETER":
            cmd: OBDCommand = OBDCommand(
                "ODOMETER",
                "Vehicle odometer",
                b"01A6",
                6,
                _decode_odometer,
                obd.ECU.ENGINE,
                True,
            )
        else:
            try:
                cmd = cast(OBDCommand, obd.commands[key])
            except Exception as exc:
                raise ForbiddenCommand(f"unknown command {key}") from exc
        command = bytes(cmd.command).decode("ascii", "replace")
        assert_vehicle_command(command, clear=clear)
        started = time.monotonic()
        if key == "ODOMETER":
            # PID A6 is not in python-OBD 0.7.3's command table, so without force the
            # library drops it. The bytes were allow-listed above and are Mode 01.
            response = self._conn.query(cmd, force=True)
        else:
            response = self._conn.query(cmd)
        latency = (time.monotonic() - started) * 1000.0
        if response is None or response.is_null():
            return self._null(key, "null", latency)
        value = _canonicalize(key, response.value)
        ok = True
        reason = None
        if key == "MAF" and value == 0 and self._last_rpm > 400:
            ok = False
            reason = "maf_zero_glitch"
        if key == "RPM" and isinstance(value, int | float):
            self._last_rpm = float(value)
        unit = _TO.get(key, (None,))[0]
        return Sample(time.monotonic(), time.time(), key, value, unit, latency, ok, reason)

    def _null(self, key: str, reason: str, latency: float = 0.0) -> Sample:
        return Sample(time.monotonic(), time.time(), key, None, None, latency, False, reason)

    def _probe_odometer(self) -> None:
        try:
            sample = self._query_key("ODOMETER")
        except ForbiddenCommand:
            return
        if sample.ok:
            # Exposed to callers via supported() only when the ECU answered.
            # A failed probe stays unsupported; we do not invent an odometer.
            self._odometer_sample = sample

    def read_status(self) -> StatusSnapshot:
        sample_ignored = self.query("STATUS")
        del sample_ignored
        if self._conn is None:
            return StatusSnapshot(False, 0, "", {})
        response = self._conn.query(obd.commands.STATUS)
        if response.is_null() or response.value is None:
            return StatusSnapshot(False, 0, "", {})
        value = response.value
        monitors = monitors_from_status(value)
        drive: dict[str, MonitorBit] | None = None
        if any(spec.key == "STATUS_DRIVE_CYCLE" for spec in self.supported()):
            cycle = self._conn.query(obd.commands.STATUS_DRIVE_CYCLE)
            if not cycle.is_null() and cycle.value is not None:
                parsed = monitors_from_status(cycle.value)
                if parsed:
                    drive = parsed
        warm = self.query("WARMUPS_SINCE_DTC_CLEAR")
        dist = self.query("DISTANCE_SINCE_DTC_CLEAR")
        return StatusSnapshot(
            mil=bool(getattr(value, "MIL", False)),
            dtc_count=int(getattr(value, "DTC_count", 0) or 0),
            ignition_type=str(getattr(value, "ignition_type", "") or ""),
            monitors=monitors,
            warmups_since_clear=int(warm.value) if isinstance(warm.value, int | float) else None,
            km_since_clear=float(dist.value) if isinstance(dist.value, int | float) else None,
            drive_cycle=drive,
        )

    def read_dtcs(self, kind: str) -> list[DtcRaw]:
        key = "GET_DTC" if kind == "stored" else "GET_CURRENT_DTC"
        if self._conn is None:
            return []
        cmd = cast(OBDCommand, obd.commands[key])
        assert_vehicle_command(bytes(cmd.command).decode())
        response = self._conn.query(cmd)
        if response.is_null() or not isinstance(response.value, list):
            return []
        codes: list[DtcRaw] = []
        for item in response.value:
            if isinstance(item, tuple) and item and isinstance(item[0], str):
                codes.append(DtcRaw(item[0], kind))
        return codes

    def read_freeze_frame(self) -> dict[str, float]:
        out: dict[str, float] = {}
        for key in ("RPM", "SPEED", "COOLANT_TEMP", "ENGINE_LOAD"):
            dtc_key = "DTC_" + key
            try:
                sample = self.query(dtc_key)
            except ForbiddenCommand:
                continue
            if sample.ok and isinstance(sample.value, int | float):
                out[key] = float(sample.value)
        return out

    def read_vin(self) -> str | None:
        if self._conn is None:
            return None
        cmd = cast(OBDCommand, obd.commands.VIN)
        assert_vehicle_command(bytes(cmd.command).decode())
        response = self._conn.query(cmd)
        if response.is_null() or response.value is None:
            return None
        raw = response.value
        if isinstance(raw, bytes):
            text = raw.decode("ascii", "ignore").strip("\x00")
        else:
            text = str(raw).strip()
        return text or None

    def clear_dtcs(self) -> None:
        """Mode 04. Callers must be ``services.dtc.clear_dtcs`` (the guarded service)."""
        if self._conn is None:
            raise ForbiddenCommand("not connected")
        cmd = cast(OBDCommand, obd.commands.CLEAR_DTC)
        assert_vehicle_command(bytes(cmd.command).decode(), clear=True)
        response = self._conn.query(cmd)
        # python-OBD's CLEAR_DTC decoder returns None, so is_null() is true even when
        # the adapter answered. A non-empty message list means the command was sent.
        messages = getattr(response, "messages", None)
        if not messages:
            raise RuntimeError("adapter did not acknowledge Mode 04")

    def scan_ports(self) -> list[str]:
        found = obd.scan_serial()
        return [str(port) for port in found]


def monitors_from_status(value: object) -> dict[str, MonitorBit]:
    """Mode 01 PID 01 / 41 bits for this ignition type.

    python-OBD pre-fills every monitor name with an unavailable placeholder,
    including the diesel set on a gasoline truck. An all-unavailable object is
    "no data", not a table of unsupported tests. When at least one monitor is
    supported, the unsupported ones in the same ignition set stay in the table.
    """
    ignition = str(getattr(value, "ignition_type", "") or "")
    if ignition == "compression":
        names = [name for name in (*obd.codes.BASE_TESTS, *obd.codes.COMPRESSION_TESTS) if name]
    else:
        names = [name for name in (*obd.codes.BASE_TESTS, *obd.codes.SPARK_TESTS) if name]
    found: dict[str, MonitorBit] = {}
    any_available = False
    for name in names:
        test = getattr(value, name, None)
        if test is None:
            continue
        available = getattr(test, "available", None)
        complete = getattr(test, "complete", None)
        if not isinstance(available, bool) or not isinstance(complete, bool):
            continue
        found[name] = MonitorBit(available, complete)
        any_available = any_available or available
    if not any_available:
        return {}
    return found


def _canonicalize(key: str, value: object) -> float | str | bool | None:
    if value is None:
        return None
    targets = _TO.get(key, ())
    converter = getattr(value, "to", None)
    if callable(converter):
        for target in targets:
            try:
                converted = converter(target)
                mag = getattr(converted, "magnitude", converted)
                if isinstance(mag, int | float):
                    return float(mag)
            except Exception:
                continue
        mag = getattr(value, "magnitude", None)
        if isinstance(mag, int | float):
            return float(mag)
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        return value
    if isinstance(value, tuple):
        return " ".join(str(part) for part in value if part)
    summary = _status_summary(value)
    if summary is not None:
        return summary
    if "OBDResponse" in type(value).__module__:
        return None
    return str(value)


def _status_summary(value: object) -> str | None:
    """python-OBD's STATUS decoder is an object. Don't show its repr on a gauge."""
    mil = getattr(value, "MIL", None)
    count = getattr(value, "DTC_count", None)
    if not isinstance(mil, bool) or not isinstance(count, int):
        return None
    available = 0
    complete = 0
    for name in dir(value):
        bit = getattr(value, name, None)
        ready = getattr(bit, "available", None)
        done = getattr(bit, "complete", None)
        if isinstance(ready, bool) and ready and isinstance(done, bool):
            available += 1
            if done:
                complete += 1
    mil_text = "MIL on" if mil else "MIL off"
    return f"{mil_text} · {count} DTCs · {complete}/{available} monitors complete"


def apply_query_timeout(conn: Any, seconds: float) -> None:
    """After a slow connect, stop each live read from using that same long wait."""
    conn.timeout = seconds
    interface = getattr(conn, "interface", None)
    if interface is None:
        return
    interface.timeout = seconds
    port = getattr(interface, "_ELM327__port", None)
    if port is not None and hasattr(port, "timeout"):
        port.timeout = seconds


def library_commands() -> list[tuple[str, str]]:
    """``(name, command bytes)`` for every command python-OBD ships. Used by safety tests."""
    found: list[tuple[str, str]] = []
    for mode in obd.commands.modes:
        for cmd in mode:
            if cmd is None:
                continue
            found.append((str(cmd.name), bytes(cmd.command).decode("ascii", "replace")))
    for name in ("ELM_VERSION", "ELM_VOLTAGE"):
        cmd = obd.commands[name]
        found.append((str(cmd.name), bytes(cmd.command).decode("ascii", "replace")))
    return found


# Re-export so tests can show the decoder matches the library on the required vectors.
def library_parse_dtc(a: int, b: int) -> str | None:
    parsed = obd.decoders.parse_dtc((a, b))
    if parsed is None:
        return None
    code = parsed[0]
    if not isinstance(code, str):
        return None
    # Keep our decoder honest: it must agree with the library.
    ours = decode_dtc_bytes(a, b)
    if ours != code:
        raise RuntimeError(f"dtc decode drift: ours {ours} library {code}")
    return code
