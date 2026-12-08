"""Minimal ELM327 TCP emulator so python-OBD can connect via ``socket://`` (SPEC §10.4).

Speaks the init sequence of python-OBD 0.7.3 (``ATZ``, ``ATE0``, ``ATH1``, ``ATL0``,
``AT RV``, ``ATSP0``, ``0100``, ``ATDPN``) and CAN 11-bit single frames (header ``7E8``).
Every received line is recorded for the wire allow-list test. This is not a full ELM327.
"""

from __future__ import annotations

import contextlib
import socket
import threading

from obd2app.catalog import load_catalog
from obd2app.services.dtc_decode import encode_dtc
from obd2app.sources.allowlist import wire_line_ok
from obd2app.sources.sim_source import SimSource

_PID_OF: dict[str, int] = {}


def _pid_map() -> dict[int, str]:
    if not _PID_OF:
        for entry in load_catalog().values():
            if entry.pid is not None and entry.mode == 1:
                _PID_OF[entry.key] = entry.pid
    return {pid: key for key, pid in _PID_OF.items()}


def _support_bytes(pids: set[int], base: int) -> bytes:
    val = 0
    for pid in pids:
        if base < pid <= base + 0x20:
            val |= 1 << (31 - (pid - (base + 1)))
    return val.to_bytes(4, "big")


def _can(data: bytes) -> bytes:
    raw = bytes([len(data)]) + data
    return f"7E8{raw.hex().upper()}\r>".encode("ascii")


def _u8(value: float, lo: float, hi: float) -> int:
    return max(0, min(255, int(round(value))))


def _u16(value: float) -> tuple[int, int]:
    n = max(0, min(65535, int(round(value))))
    return (n >> 8) & 0xFF, n & 0xFF


class FakeElm327:
    def __init__(self, vehicle: SimSource | None = None) -> None:
        self.vehicle = vehicle or SimSource(vehicle_class="modern_can", scenario="dtc_p0420")
        self.log: list[str] = []
        self._last = b">"
        self._stop = threading.Event()
        self._ready = threading.Event()
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = int(self._sock.getsockname()[1])
        self._thread = threading.Thread(target=self._serve, name="fake-elm", daemon=True)

    @property
    def url(self) -> str:
        return f"socket://127.0.0.1:{self.port}"

    def start(self) -> None:
        if self.vehicle.status() == "NOT_CONNECTED":
            self.vehicle.connect()
        self._thread.start()
        if not self._ready.wait(2):
            raise RuntimeError("fake ELM failed to listen")

    def stop(self) -> None:
        self._stop.set()
        with contextlib.suppress(OSError):
            self._sock.close()
        self._thread.join(timeout=2)

    def _serve(self) -> None:
        self._sock.listen(4)
        self._sock.settimeout(0.2)
        self._ready.set()
        while not self._stop.is_set():
            try:
                conn, _addr = self._sock.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            self._handle(conn)

    def _handle(self, conn: socket.socket) -> None:
        conn.settimeout(0.5)
        buf = b""
        with contextlib.suppress(OSError):
            while not self._stop.is_set():
                try:
                    data = conn.recv(4096)
                except TimeoutError:
                    continue
                if not data:
                    break
                buf += data
                while b"\r" in buf:
                    line, buf = buf.split(b"\r", 1)
                    reply = self._on_line(line)
                    self._last = reply
                    conn.sendall(reply)
        with contextlib.suppress(OSError):
            conn.close()

    def _on_line(self, raw: bytes) -> bytes:
        if raw == b"\x7f\x7f":
            self.log.append("\x7f\x7f")
            return b">"
        text = raw.decode("latin-1", "replace").strip()
        if text == "":
            self.log.append("")
            return self._last
        self.log.append(text)
        # Record-only check. Mode 04 is accepted here so the guarded clear test can
        # observe it; PyObdSource is what refuses an unguarded 04.
        if not wire_line_ok(text, allow_clear=True):
            return b"?\r>"
        upper = text.upper()
        if upper in {"ATZ", "ATI"}:
            return b"ELM327 v1.5\r>"
        if (
            upper in {"ATE0", "ATH1", "ATL0", "ATSP0"}
            or upper.startswith("ATTP")
            or upper.startswith("ATSH")
            or upper.startswith("AT SP")
            or upper.startswith("AT SH")
        ):
            return b"OK\r>"
        if upper in {"ATRV", "AT RV"}:
            return b"12.6V\r>"
        if upper == "ATDPN":
            return b"A6\r>"
        if upper == "ATDP":
            return b"ISO 15765-4 (CAN 11/500)\r>"
        if upper.startswith("AT"):
            return b"OK\r>"
        return self._obd(self._strip_frame_count(upper))

    @staticmethod
    def _strip_frame_count(cmd: str) -> str:
        if (
            len(cmd) in {5, 6}
            and cmd[-1].isdigit()
            and all(c in "0123456789ABCDEF" for c in cmd[:-1])
        ):
            # ``010C1`` (fast) or ``09001``. Mode 03 is ``03`` and is not stripped.
            body = cmd[:-1]
            if body.startswith(("01", "02", "09", "06")) and len(body) in {4, 5}:
                return body
        return cmd

    def _pids(self) -> set[int]:
        _pid_map()
        names = {spec.key for spec in self.vehicle.supported()}
        pids = {pid for key, pid in _PID_OF.items() if key in names}
        # Next-range bits so python-OBD walks 0100/0120/0140 only as far as needed.
        if any(0x20 < pid <= 0x40 for pid in pids):
            pids.add(0x20)
        if any(0x40 < pid <= 0x60 for pid in pids):
            pids.add(0x40)
        if any(0x60 < pid <= 0x80 for pid in pids):
            pids.add(0x60)
        return pids

    def _obd(self, cmd: str) -> bytes:
        if cmd in {"0100", "0120", "0140", "0160", "0180", "01A0", "01C0"}:
            base = int(cmd[2:], 16)
            return _can(bytes([0x41, base]) + _support_bytes(self._pids(), base))
        if cmd == "0900":
            return _can(bytes([0x49, 0x00, 0x00, 0x00, 0x00, 0x00]))
        if cmd == "0600":
            return _can(bytes([0x46, 0x00, 0x00, 0x00, 0x00, 0x00]))
        if cmd == "03":
            return _can(self._dtc_payload(0x43, "stored"))
        if cmd == "07":
            return _can(self._dtc_payload(0x47, "pending"))
        if cmd == "04":
            self.vehicle.clear_dtcs()
            return _can(b"\x44")
        if cmd == "0101":
            return _can(bytes([0x41, 0x01]) + self._status_bytes())
        if len(cmd) == 4 and cmd.startswith("01"):
            pid = int(cmd[2:], 16)
            key = _pid_map().get(pid)
            if key is None:
                return b"NO DATA\r>"
            sample = self.vehicle.query(key)
            if not sample.ok or not isinstance(sample.value, int | float):
                return b"NO DATA\r>"
            encoded = _encode_pid(pid, float(sample.value))
            if encoded is None:
                return b"NO DATA\r>"
            return _can(bytes([0x41, pid]) + encoded)
        return b"NO DATA\r>"

    def _dtc_payload(self, service: int, kind: str) -> bytes:
        codes = [item.code for item in self.vehicle.read_dtcs(kind)]
        body = bytearray([service, len(codes)])
        for code in codes:
            a, b = encode_dtc(code)
            body += bytes((a, b))
        return bytes(body)

    def _status_bytes(self) -> bytes:
        snap = self.vehicle.read_status()
        # byte0: MIL + 7-bit count. byte1: spark, base monitors available.
        # byte2: spark monitors available. byte3: 0 → those monitors complete.
        mil = 0x80 if snap.mil else 0x00
        count = min(snap.dtc_count, 0x7F)
        return bytes((mil | count, 0x07, 0xFF, 0x00))


def _encode_pid(pid: int, value: float) -> bytes | None:
    if pid == 0x04:  # load %
        return bytes((_u8(value * 255.0 / 100.0, 0, 255),))
    if pid == 0x05:  # ECT
        return bytes((_u8(value + 40, 0, 255),))
    if pid in (0x06, 0x07):  # trim, (A-128)*100/128
        return bytes((_u8(value * 128.0 / 100.0 + 128, 0, 255),))
    if pid == 0x0B:
        return bytes((_u8(value, 0, 255),))
    if pid == 0x0C:
        a, b = _u16(value * 4.0)
        return bytes((a, b))
    if pid == 0x0D:
        return bytes((_u8(value, 0, 255),))
    if pid == 0x0E:
        return bytes((_u8(value * 2.0 + 128, 0, 255),))
    if pid == 0x0F:
        return bytes((_u8(value + 40, 0, 255),))
    if pid == 0x10:
        a, b = _u16(value * 100.0)
        return bytes((a, b))
    if pid == 0x11:
        return bytes((_u8(value * 255.0 / 100.0, 0, 255),))
    if pid == 0x14:
        return bytes((_u8(value * 200.0, 0, 255), 0x80))
    if pid == 0x1F:
        a, b = _u16(value)
        return bytes((a, b))
    if pid == 0x2F:
        return bytes((_u8(value * 255.0 / 100.0, 0, 255),))
    if pid == 0x30:
        return bytes((_u8(value, 0, 255),))
    if pid == 0x31:
        a, b = _u16(value)
        return bytes((a, b))
    if pid == 0x33:
        return bytes((_u8(value, 0, 255),))
    if pid == 0x42:
        a, b = _u16(value * 1000.0)
        return bytes((a, b))
    if pid in (0x46, 0x5C):
        return bytes((_u8(value + 40, 0, 255),))
    if pid == 0x5E:
        a, b = _u16(value / 0.05)
        return bytes((a, b))
    return None
