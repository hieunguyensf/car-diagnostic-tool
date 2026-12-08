"""Bluetooth port choice, GATT discovery, the byte bridge, and reconnect timing."""

from __future__ import annotations

import asyncio
import socket
import time
from types import SimpleNamespace

import obd
import pytest

from obd2app.ble_dump import _dump
from obd2app.settings import AdapterConfig, BluetoothConfig
from obd2app.sources.ble_bridge import ByteLink, SocketBridge
from obd2app.sources.ble_gatt import GattChar, select_elm_channel
from obd2app.sources.ble_link import BleByteLink, chars_from_client, require_bleak
from obd2app.sources.link import advertised_name, backoff_delay, live_link
from obd2app.sources.ports import classify_ports
from obd2app.sources.pyobd_source import PyObdSource, apply_query_timeout


def test_duplicate_paths_are_listed_once() -> None:
    ports = classify_ports(
        [
            "/dev/tty.J90Pro",
            "/dev/tty.J90Pro",
            "/dev/cu.J90Pro",
            "/dev/tty.debug-console",
            "/dev/tty.debug-console",
        ]
    )
    paths = [item.path for item in ports]
    assert paths.count("/dev/tty.J90Pro") == 1
    assert paths.count("/dev/tty.debug-console") == 1


def test_vgate_notify_write_pair_wins_over_an_earlier_service() -> None:
    other = GattChar(
        "0000ff12-0000-1000-8000-00805f9b34fb",
        "0000ff15-0000-1000-8000-00805f9b34fb",
        frozenset({"write"}),
    )
    other_n = GattChar(
        "0000ff12-0000-1000-8000-00805f9b34fb",
        "0000ff14-0000-1000-8000-00805f9b34fb",
        frozenset({"notify"}),
    )
    write = GattChar(
        "000018f0-0000-1000-8000-00805f9b34fb",
        "00002af1-0000-1000-8000-00805f9b34fb",
        frozenset({"write"}),
    )
    notify = GattChar(
        "000018f0-0000-1000-8000-00805f9b34fb",
        "00002af0-0000-1000-8000-00805f9b34fb",
        frozenset({"notify"}),
    )
    channel = select_elm_channel([other, other_n, write, notify])
    assert "2af1" in channel.write_uuid
    assert "2af0" in channel.notify_uuid


def test_macos_callout_port_is_preferred_over_its_tty_twin() -> None:
    ports = classify_ports(
        [
            "/dev/tty.Android-Vlink",
            "/dev/cu.Android-Vlink",
            "/dev/cu.Bluetooth-Incoming-Port",
            "/dev/cu.usbserial-EX123",
            "/dev/rfcomm0",
        ]
    )
    by_path = {item.path: item for item in ports}
    assert "/dev/cu.Bluetooth-Incoming-Port" not in by_path
    cu = by_path["/dev/cu.Android-Vlink"]
    tty = by_path["/dev/tty.Android-Vlink"]
    assert cu.preferred is True
    assert "carrier" in cu.note
    assert tty.preferred is False
    assert "cu." in tty.note
    assert by_path["/dev/cu.usbserial-EX123"].kind == "usb"
    assert by_path["/dev/rfcomm0"].kind == "bluetooth"
    assert ports[0].preferred is True


def test_gatt_discovery_skips_standard_services_and_honors_overrides() -> None:
    battery = GattChar(
        "0000180f-0000-1000-8000-00805f9b34fb",
        "00002a19-0000-1000-8000-00805f9b34fb",
        frozenset({"read", "notify"}),
    )
    pipe = "12345678-1234-1234-1234-1234567890ab"
    write = GattChar(pipe, "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa", frozenset({"write"}))
    notify = GattChar(pipe, "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb", frozenset({"notify"}))
    channel = select_elm_channel([battery, write, notify])
    assert channel.service_uuid == pipe
    assert channel.write_uuid == write.uuid
    assert channel.notify_uuid == notify.uuid
    same = GattChar(
        pipe,
        "cccccccc-cccc-cccc-cccc-cccccccccccc",
        frozenset({"write-without-response", "notify"}),
    )
    both = select_elm_channel([same])
    assert both.write_uuid == both.notify_uuid == same.uuid
    forced = select_elm_channel([], write_uuid="w", notify_uuid="n")
    assert forced.write_uuid == "w"
    with pytest.raises(LookupError, match="ble_dump"):
        select_elm_channel([battery])
    with pytest.raises(LookupError, match="both"):
        select_elm_channel([], write_uuid="w")


def test_socket_bridge_forwards_an_elm_command() -> None:
    class Echo(ByteLink):
        def __init__(self) -> None:
            self.sent: list[bytes] = []
            self._notify = None
            self.closed = False

        def set_on_notify(self, callback):  # type: ignore[no-untyped-def]
            self._notify = callback

        def write(self, data: bytes) -> None:
            self.sent.append(data)
            if self._notify is not None:
                self._notify(b"ELM327 v2.1\r>")

        def close(self) -> None:
            self.closed = True

    link = Echo()
    bridge = SocketBridge(link)
    try:
        client = socket.create_connection(("127.0.0.1", bridge.port), timeout=2)
        client.sendall(b"ATI\r")
        client.settimeout(2)
        heard = client.recv(64)
        client.close()
    finally:
        bridge.close()
    assert link.sent == [b"ATI\r"]
    assert heard == b"ELM327 v2.1\r>"
    assert link.closed is True


def test_bluetooth_link_wakes_and_waits_usb_link_does_not() -> None:
    usb = live_link(AdapterConfig())
    assert usb.fast is True
    assert usb.wake_on_connect is False
    assert usb.connect_timeout_s is None
    assert usb.ble is False
    blue = live_link(
        AdapterConfig(transport="bluetooth", timeout_s=0.1, bluetooth=BluetoothConfig(kind="spp"))
    )
    assert blue.fast is False
    assert blue.wake_on_connect is True
    assert blue.connect_timeout_s == 8
    assert blue.query_timeout_s == 2
    ble = live_link(AdapterConfig(transport="bluetooth", bluetooth=BluetoothConfig(kind="ble")))
    assert ble.ble is True
    assert ble.ble_name == "IOS-Vlink"
    assert ble.baudrate == 9600
    assert advertised_name(BluetoothConfig(kind="spp", device_name="IOS-Vlink")) == "Android-Vlink"
    custom = live_link(
        AdapterConfig(
            transport="bluetooth",
            connect_timeout_s=30,
            timeout_s=10,
            bluetooth=BluetoothConfig(kind="ble", device_name="Shop-Dongle"),
        )
    )
    assert custom.connect_timeout_s == 30
    assert custom.query_timeout_s == 10
    assert custom.ble_name == "Shop-Dongle"


def test_backoff_grows_then_caps() -> None:
    assert backoff_delay(0, 1, 30, 2) == 1
    assert backoff_delay(1, 1, 30, 2) == 2
    assert backoff_delay(2, 1, 30, 2) == 4
    assert backoff_delay(8, 1, 30, 2) == 30


def test_connect_uses_a_long_timeout_then_relaxes_queries(monkeypatch: pytest.MonkeyPatch) -> None:
    port = SimpleNamespace(timeout=10.0)
    interface = SimpleNamespace(timeout=8.0)
    interface._ELM327__port = port  # type: ignore[attr-defined]
    captured: dict[str, object] = {}

    class FakeOBD:
        def __init__(self, **kwargs: object) -> None:
            captured.update(kwargs)
            self.interface = interface
            self.supported_commands: set[object] = set()

        def status(self) -> str:
            return "ELM Connected"

        def port_name(self) -> str:
            return "/dev/cu.Android-Vlink"

        def protocol_name(self) -> str:
            return ""

        def protocol_id(self) -> str:
            return ""

        def query(self, *_args: object, **_kwargs: object) -> SimpleNamespace:
            return SimpleNamespace(is_null=lambda: True, value=None)

        def close(self) -> None:
            return None

    monkeypatch.setattr(obd, "OBD", FakeOBD)
    source = PyObdSource(
        port="/dev/cu.Android-Vlink",
        baudrate=None,
        protocol=None,
        fast=False,
        timeout_s=2,
        check_voltage=False,
        connect_timeout_s=8,
        wake_on_connect=True,
    )
    source.connect()
    assert captured["timeout"] == 8
    assert captured["start_low_power"] is True
    assert captured["fast"] is False
    assert interface.timeout == 2
    assert port.timeout == 2


def test_apply_query_timeout_ignores_a_missing_port() -> None:
    conn = SimpleNamespace(timeout=8.0, interface=None)
    apply_query_timeout(conn, 2)
    assert conn.timeout == 2


def test_ble_link_writes_on_the_asyncio_loop() -> None:
    loop = asyncio.new_event_loop()
    thread_ready = asyncio.Event()

    async def _mark() -> None:
        thread_ready.set()

    import threading

    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    asyncio.run_coroutine_threadsafe(_mark(), loop).result(timeout=2)
    seen: list[bytes] = []

    class Client:
        async def write_gatt_char(self, uuid: str, data: bytes, *, response: bool) -> None:
            assert uuid == "write-me"
            assert response is True
            seen.append(data)

        async def disconnect(self) -> None:
            return None

    from obd2app.sources.ble_gatt import ElmChannel

    link = BleByteLink(
        loop,
        Client(),
        ElmChannel("svc", "write-me", "notify-me"),
        response=True,
    )
    heard: list[bytes] = []
    link.set_on_notify(heard.append)
    link.handle_notify(None, bytearray(b"OK\r>"))
    link.write(b"ATI\r")
    link.close()
    loop.call_soon_threadsafe(loop.stop)
    thread.join(timeout=2)
    assert heard == [b"OK\r>"]
    assert seen == [b"ATI\r"]


def test_chars_from_a_client_shaped_object() -> None:
    client = SimpleNamespace(
        services=[
            SimpleNamespace(
                uuid="abc",
                characteristics=[SimpleNamespace(uuid="def", properties=["notify", "write"])],
            )
        ]
    )
    chars = chars_from_client(client)
    assert chars[0].uuid == "def"
    assert "notify" in chars[0].properties


def test_missing_bleak_explains_the_extra(monkeypatch: pytest.MonkeyPatch) -> None:
    import builtins

    real = builtins.__import__

    def guarded(name: str, *args: object, **kwargs: object) -> object:
        if name == "bleak":
            raise ImportError("no bleak")
        return real(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded)
    with pytest.raises(RuntimeError, match="uv sync --extra ble"):
        require_bleak()


def test_ble_dump_lists_characteristics(capsys: pytest.CaptureFixture[str]) -> None:
    class _Char:
        uuid = "write-uuid"
        properties = ["write", "notify"]

    class _Service:
        uuid = "service-uuid"
        characteristics = [_Char()]

    class _Client:
        services = [_Service()]

        def __init__(self, device: object) -> None:
            self.device = device

        async def connect(self) -> None:
            return None

        async def disconnect(self) -> None:
            return None

    class _Scanner:
        @staticmethod
        async def find_device_by_name(name: str, timeout: float) -> SimpleNamespace:
            assert name == "IOS-Vlink"
            assert timeout == 1
            return SimpleNamespace(name=name, address="AA:BB:CC:DD:EE:FF")

    bleak = SimpleNamespace(BleakScanner=_Scanner, BleakClient=_Client)
    asyncio.run(_dump(bleak, "IOS-Vlink", 1))
    out = capsys.readouterr().out
    assert "service service-uuid" in out
    assert "write-uuid" in out
    assert (
        "experimental" in out.lower()
        or "Experimental" in out
        or "GATT" in out
        or "write_uuid" in out
    )


def test_ble_dump_reports_a_missing_adapter() -> None:
    class _Scanner:
        @staticmethod
        async def find_device_by_name(name: str, timeout: float) -> None:
            del name, timeout
            return None

    bleak = SimpleNamespace(BleakScanner=_Scanner, BleakClient=object)
    with pytest.raises(SystemExit) as raised:
        asyncio.run(_dump(bleak, "IOS-Vlink", 0.1))
    assert raised.value.code == 1


def test_bridge_close_is_safe_before_a_client_connects() -> None:
    link = ByteLink()
    bridge = SocketBridge(link)
    time.sleep(0.05)
    bridge.close()
