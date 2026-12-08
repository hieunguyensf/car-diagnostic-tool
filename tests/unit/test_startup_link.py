"""The server must start when the adapter is asleep, then connect when it appears."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi.testclient import TestClient

from obd2app.core.db import Database
from obd2app.main import create_app
from obd2app.settings import load_config, load_vehicle
from obd2app.sources.base import ConnectionInfo
from obd2app.sources.pyobd_source import PyObdSource


class _Bridge:
    url = "socket://127.0.0.1:9"

    def close(self) -> None:
        return None


class _FakeConn:
    supported_commands: list[object] = []

    def status(self) -> str:
        return "Car Connected"

    def close(self) -> None:
        return None


def _live_config(tmp_path: Path, *, ble: bool):
    cfg = load_config()
    cfg.storage.data_dir = str(tmp_path)
    cfg.adapter.mode = "live"
    cfg.adapter.transport = "bluetooth" if ble else "usb"
    cfg.adapter.port = "auto" if ble else "/dev/cu.usbserial-missing"
    cfg.adapter.bluetooth.kind = "ble" if ble else "spp"
    cfg.adapter.bluetooth.device_name = "IOS-Vlink"
    cfg.adapter.reconnect.initial_delay_s = 0.05
    cfg.adapter.reconnect.max_delay_s = 0.1
    cfg.adapter.reconnect.multiplier = 1.0
    return cfg


def _patch_source(monkeypatch, available: dict[str, bool], *, ble: bool) -> None:
    def fake_open(name: str, **_kwargs: object) -> tuple[object, _Bridge]:
        if not available["up"]:
            raise RuntimeError(
                f"No BLE device named {name!r} is advertising. "
                "IOS-Vlink does not pair in System Settings; it has to be awake and in range."
            )
        return object(), _Bridge()

    def fake_connect(self: PyObdSource) -> ConnectionInfo:
        if not available["up"]:
            raise RuntimeError("could not open port /dev/cu.usbserial-missing")
        self._conn = _FakeConn()
        return ConnectionInfo(state="CAR_CONNECTED", mode="live", port="socket://test")

    def fake_info(self: PyObdSource) -> ConnectionInfo:
        return ConnectionInfo(state=self.status(), mode="live", port="socket://test")

    def fake_supported(self: PyObdSource) -> list[object]:
        return []

    monkeypatch.setattr("obd2app.sources.ble_link.open_experimental_ble", fake_open)
    monkeypatch.setattr(PyObdSource, "connect", fake_connect)
    monkeypatch.setattr(PyObdSource, "info", fake_info)
    monkeypatch.setattr(PyObdSource, "supported", fake_supported)


def _wait_state(client: TestClient, state: str) -> dict[str, object]:
    body: dict[str, object] = {}
    deadline = time.time() + 3
    while time.time() < deadline:
        body = client.get("/api/connection").json()
        if body.get("state") == state:
            return body
        time.sleep(0.05)
    return body


def test_missing_ble_adapter_does_not_stop_startup(tmp_path: Path, monkeypatch) -> None:
    available = {"up": False}
    _patch_source(monkeypatch, available, ble=True)
    app = create_app(
        _live_config(tmp_path, ble=True), load_vehicle(), Database(tmp_path / "t.sqlite")
    )
    with TestClient(app) as client:
        health = client.get("/api/health")
        assert health.status_code == 200
        body = _wait_state(client, "NOT_CONNECTED")
        assert body["state"] == "NOT_CONNECTED"
        hint = str(body["hint"]).lower()
        assert "plug the adapter" in hint
        assert "turn the ignition on" in hint
        assert client.get("/api/trips").status_code == 200
        assert client.get("/api/maintenance").status_code == 200
        assert client.get("/api/manual").status_code == 200
        retry = client.post("/api/connection/retry")
        assert retry.status_code == 200
        assert retry.json()["state"] in {"NOT_CONNECTED", "RECONNECTING"}
        available["up"] = True
        connected = _wait_state(client, "CAR_CONNECTED")
        assert connected["state"] == "CAR_CONNECTED"


def test_missing_serial_port_does_not_stop_startup(tmp_path: Path, monkeypatch) -> None:
    available = {"up": False}
    _patch_source(monkeypatch, available, ble=False)
    app = create_app(
        _live_config(tmp_path, ble=False), load_vehicle(), Database(tmp_path / "t.sqlite")
    )
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        assert _wait_state(client, "NOT_CONNECTED")["state"] == "NOT_CONNECTED"
        available["up"] = True
        assert _wait_state(client, "CAR_CONNECTED")["state"] == "CAR_CONNECTED"
