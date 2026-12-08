"""Host serial ports, with macOS cu/tty called out separately from USB."""

from __future__ import annotations

import glob
from dataclasses import dataclass


@dataclass(frozen=True)
class HostPort:
    path: str
    kind: str
    preferred: bool
    note: str

    def as_dict(self) -> dict[str, object]:
        return {
            "path": self.path,
            "kind": self.kind,
            "preferred": self.preferred,
            "note": self.note,
        }


def classify_ports(paths: list[str]) -> list[HostPort]:
    """Label each device. Prefer ``cu.*`` over the matching ``tty.*`` twin."""
    seen: set[str] = set()
    unique: list[str] = []
    for path in paths:
        if path in seen:
            continue
        seen.add(path)
        unique.append(path)
    present = {_name(path) for path in unique}
    found: list[HostPort] = []
    for path in unique:
        name = _name(path)
        if name.endswith("Bluetooth-Incoming-Port"):
            continue
        kind, preferred, note = _label(name, present)
        found.append(HostPort(path, kind, preferred, note))
    found.sort(key=lambda item: (not item.preferred, item.kind != "usb", item.path))
    return found


def list_host_ports() -> list[HostPort]:
    """Scan this machine. Safe to call when nothing is plugged in."""
    patterns = (
        "/dev/cu.*",
        "/dev/tty.*",
        "/dev/ttyUSB*",
        "/dev/ttyACM*",
        "/dev/rfcomm*",
    )
    paths = {match for pattern in patterns for match in glob.glob(pattern)}
    return classify_ports(sorted(paths))


def _name(path: str) -> str:
    return path.rstrip("/").rsplit("/", 1)[-1]


def _label(name: str, present: set[str]) -> tuple[str, bool, str]:
    if name.startswith("rfcomm"):
        return (
            "bluetooth",
            True,
            "Linux RFCOMM port from bluetoothctl. Point adapter.port here.",
        )
    if "usbserial" in name or name.startswith("ttyUSB") or name.startswith("ttyACM"):
        return (
            "usb",
            True,
            "USB serial. On a Mac this is the cu.usbserial device from the FTDI driver.",
        )
    if name.startswith("cu."):
        return (
            "bluetooth",
            True,
            "Call-out port (cu). Open this one. It does not wait for a carrier signal.",
        )
    if name.startswith("tty."):
        twin = "cu." + name[4:]
        if twin in present:
            return (
                "bluetooth",
                False,
                "Dial-in twin (tty). It waits for carrier and often hangs. Use the cu. port instead.",
            )
        return (
            "bluetooth",
            False,
            "Dial-in port (tty). It waits for carrier. Prefer a cu. port with the same name if one appears.",
        )
    return ("other", True, "Serial device reported by the host.")
