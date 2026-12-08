"""How a live adapter is opened: USB serial, classic Bluetooth, or experimental BLE."""

from __future__ import annotations

from dataclasses import dataclass

from obd2app.settings import AdapterConfig, BluetoothConfig

# Floors used only when transport is bluetooth and the yaml still has USB-sized timeouts.
_BT_CONNECT_FLOOR_S = 8.0
_BT_QUERY_FLOOR_S = 2.0


@dataclass(frozen=True)
class LiveLink:
    port: str | None
    baudrate: int | None
    fast: bool
    query_timeout_s: float
    connect_timeout_s: float | None
    wake_on_connect: bool
    check_voltage: bool
    protocol: str | None
    ble: bool
    ble_name: str
    service_uuid: str | None
    write_uuid: str | None
    notify_uuid: str | None


def advertised_name(bluetooth: BluetoothConfig) -> str:
    """Swap the two stock Vgate names when the kind changes and the name was left at the default."""
    if bluetooth.kind == "ble" and bluetooth.device_name == "Android-Vlink":
        return "IOS-Vlink"
    if bluetooth.kind == "spp" and bluetooth.device_name == "IOS-Vlink":
        return "Android-Vlink"
    return bluetooth.device_name


def live_link(adapter: AdapterConfig) -> LiveLink:
    """USB keeps the yaml timeouts. Bluetooth wakes a sleeping adapter and waits longer for ATZ."""
    ble = adapter.transport == "bluetooth" and adapter.bluetooth.kind == "ble"
    connect_timeout: float | None
    if adapter.transport == "bluetooth":
        connect = adapter.connect_timeout_s if adapter.connect_timeout_s is not None else 0.0
        connect_timeout = max(connect, _BT_CONNECT_FLOOR_S)
        query = max(adapter.timeout_s, _BT_QUERY_FLOOR_S)
        fast = False
        wake = True
    else:
        connect_timeout = adapter.connect_timeout_s
        query = adapter.timeout_s
        fast = adapter.fast
        wake = adapter.wake_on_connect
    baud = adapter.baudrate
    port = None if adapter.port in ("", "auto") else adapter.port
    if ble and baud is None:
        # The bridge is a TCP socket, not a UART. An explicit baud skips python-OBD's probe.
        baud = 9600
    return LiveLink(
        port=port,
        baudrate=baud,
        fast=fast,
        query_timeout_s=query,
        connect_timeout_s=connect_timeout,
        wake_on_connect=wake,
        check_voltage=adapter.check_voltage,
        protocol=adapter.protocol,
        ble=ble,
        ble_name=advertised_name(adapter.bluetooth),
        service_uuid=adapter.bluetooth.service_uuid,
        write_uuid=adapter.bluetooth.write_uuid,
        notify_uuid=adapter.bluetooth.notify_uuid,
    )


def backoff_delay(attempt: int, initial_s: float, max_s: float, multiplier: float) -> float:
    """Exponential delay. ``attempt`` 0 is the first retry."""
    step = max(0, attempt)
    delay = initial_s * (multiplier**step)
    if delay > max_s:
        return max_s
    return delay
