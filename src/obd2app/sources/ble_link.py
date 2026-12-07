"""Experimental BLE client for an ELM327 clone such as IOS-Vlink.

The GATT UUIDs come from the connected device, or from values the operator
copied out of ``python -m obd2app.ble_dump``. Nothing here is a Vgate UUID.
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Callable
from typing import Any, Protocol

from obd2app.sources.ble_bridge import ByteLink, SocketBridge
from obd2app.sources.ble_gatt import ElmChannel, GattChar, select_elm_channel


class _GattClient(Protocol):
    services: object

    async def write_gatt_char(self, uuid: str, data: bytes, *, response: bool) -> None: ...

    async def disconnect(self) -> None: ...


def require_bleak() -> Any:
    try:
        import bleak
    except ImportError as exc:
        raise RuntimeError(
            "BLE is experimental and optional. Install it with: uv sync --extra ble"
        ) from exc
    return bleak


class BleByteLink(ByteLink):
    """Forwards socket bytes onto one write characteristic and notifies back."""

    def __init__(
        self,
        loop: asyncio.AbstractEventLoop,
        client: _GattClient,
        channel: ElmChannel,
        *,
        response: bool,
    ) -> None:
        self._loop = loop
        self._client = client
        self._channel = channel
        self._response = response
        self._on: Callable[[bytes], None] | None = None

    def set_on_notify(self, callback: Callable[[bytes], None]) -> None:
        self._on = callback

    def handle_notify(self, _sender: object, data: bytearray) -> None:
        if self._on is not None:
            self._on(bytes(data))

    def write(self, data: bytes) -> None:
        future = asyncio.run_coroutine_threadsafe(self._write(data), self._loop)
        future.result(timeout=8)

    async def _write(self, data: bytes) -> None:
        await self._client.write_gatt_char(self._channel.write_uuid, data, response=self._response)

    def close(self) -> None:
        future = asyncio.run_coroutine_threadsafe(self._client.disconnect(), self._loop)
        try:
            future.result(timeout=5)
        except Exception:
            return


def chars_from_client(client: object) -> list[GattChar]:
    services = getattr(client, "services", None)
    if services is None:
        return []
    found: list[GattChar] = []
    for service in services:
        service_uuid = str(getattr(service, "uuid", ""))
        for char in getattr(service, "characteristics", []):
            props = getattr(char, "properties", [])
            found.append(
                GattChar(
                    service_uuid,
                    str(getattr(char, "uuid", "")),
                    frozenset(str(item) for item in props),
                )
            )
    return found


def open_experimental_ble(
    name: str,
    *,
    service_uuid: str | None = None,
    write_uuid: str | None = None,
    notify_uuid: str | None = None,
) -> tuple[ElmChannel, SocketBridge]:
    """Connect to a BLE adapter by advertised name and bridge it to socket://."""
    bleak = require_bleak()
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, name="ble-loop", daemon=True)
    thread.start()

    async def _open() -> tuple[ElmChannel, BleByteLink]:
        scanner = bleak.BleakScanner
        device = await scanner.find_device_by_name(name, timeout=15.0)
        if device is None:
            raise RuntimeError(
                f"No BLE device named {name!r} is advertising. "
                "IOS-Vlink does not pair in System Settings; it has to be awake and in range."
            )
        client = bleak.BleakClient(device)
        await client.connect()
        channel = select_elm_channel(
            chars_from_client(client),
            service_uuid=service_uuid,
            write_uuid=write_uuid,
            notify_uuid=notify_uuid,
        )
        response = True
        for char in chars_from_client(client):
            write_only = (
                char.uuid == channel.write_uuid
                and "write-without-response" in char.properties
                and "write" not in char.properties
            )
            if write_only:
                response = False
        link = BleByteLink(loop, client, channel, response=response)
        await client.start_notify(channel.notify_uuid, link.handle_notify)
        return channel, link

    try:
        channel, link = asyncio.run_coroutine_threadsafe(_open(), loop).result(timeout=25)
    except Exception:
        loop.call_soon_threadsafe(loop.stop)
        raise
    return channel, SocketBridge(link)
