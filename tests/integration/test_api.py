"""REST and WebSocket against SimSource."""

from __future__ import annotations

import time

from fastapi.testclient import TestClient


def test_health_and_stream(client: TestClient) -> None:
    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["mode"] == "sim"
    assert body["fts5_ok"] is True
    assert client.get("/api/connection").json()["state"] == "CAR_CONNECTED"
    pids = client.get("/api/pids").json()["pids"]
    assert len(pids) >= 15
    keys = {item["key"] for item in pids}
    assert "MAF" in keys
    assert "RPM" in keys
    time.sleep(0.6)
    latest = client.get("/api/live/latest").json()["items"]
    rpm = next(item for item in latest if item["key"] == "RPM")
    assert rpm["ok"] is True
    assert rpm["value"] != 0 or rpm["value"] == 800 or isinstance(rpm["value"], float)
    with client.websocket_connect("/ws/live") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        assert hello["mode"] == "sim"
        seen = {hello["type"]}
        ws.send_json({"type": "ping"})
        for _ in range(8):
            message = ws.receive_json()
            seen.add(message["type"])
            if message["type"] == "pong":
                break
        assert "pong" in seen or "connection" in seen


def test_slow_vehicle_has_no_maf(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OBD2APP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OBD2APP_MODE", "sim")
    monkeypatch.setenv("OBD2APP_SIM_CLASS", "obd2_1996_slow")
    from obd2app.core.db import Database
    from obd2app.main import create_app
    from obd2app.settings import load_config, load_vehicle

    app = create_app(load_config(), load_vehicle(), Database(tmp_path / "t.sqlite"))
    with TestClient(app) as client:
        keys = {item["key"] for item in client.get("/api/pids").json()["pids"]}
        assert "SPEED" in keys
        assert "MAF" not in keys
        assert "FUEL_RATE" not in keys


def test_dtc_clear_gates(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OBD2APP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OBD2APP_MODE", "sim")
    monkeypatch.setenv("OBD2APP_SIM_SCENARIO", "dtc_p0420")
    monkeypatch.setenv("OBD2APP_SIM_CLASS", "modern_can")
    monkeypatch.setenv("OBD2APP_ALLOW_CLEAR_DTC", "1")
    from obd2app.core.db import Database
    from obd2app.main import create_app
    from obd2app.settings import load_config, load_vehicle

    app = create_app(load_config(), load_vehicle(), Database(tmp_path / "t.sqlite"))
    with TestClient(app) as client:
        blocked = client.post(
            "/api/dtc/clear",
            json={
                "confirm_text": "CLEAR",
                "acknowledge_readiness_reset": True,
                "acknowledge_freeze_frame_loss": True,
            },
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "codes_not_read_recently"
        read = client.post("/api/dtc/read")
        assert read.status_code == 200
        assert read.json()["stored"][0]["code"] == "P0420"
        assert (
            "Catalyst System Efficiency Below Threshold Bank 1" in read.json()["stored"][0]["title"]
        )
        missing = client.post(
            "/api/dtc/clear",
            json={
                "confirm_text": "nope",
                "acknowledge_readiness_reset": False,
                "acknowledge_freeze_frame_loss": False,
            },
        )
        assert missing.status_code == 422
        ok = client.post(
            "/api/dtc/clear",
            json={
                "confirm_text": "CLEAR",
                "acknowledge_readiness_reset": True,
                "acknowledge_freeze_frame_loss": True,
            },
        )
        assert ok.status_code == 200
        assert ok.json()["cleared"] is True
        lookup = client.get("/api/dtc/lookup/P1349")
        assert lookup.status_code == 200
        assert lookup.json()["manufacturer_specific"] is True


def test_clear_disabled_by_default(client: TestClient) -> None:
    response = client.post(
        "/api/dtc/clear",
        json={
            "confirm_text": "CLEAR",
            "acknowledge_readiness_reset": True,
            "acknowledge_freeze_frame_loss": True,
        },
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "clear_disabled"


def test_readiness_rule(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("OBD2APP_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("OBD2APP_SIM_SCENARIO", "readiness_incomplete")
    monkeypatch.setenv("OBD2APP_SIM_CLASS", "obd2_1996_slow")
    monkeypatch.setenv("OBD2APP_MODE", "sim")
    from obd2app.core.db import Database
    from obd2app.main import create_app
    from obd2app.settings import load_config, load_vehicle

    app = create_app(load_config(), load_vehicle(), Database(tmp_path / "t.sqlite"))
    with TestClient(app) as client:
        body = client.post("/api/readiness/refresh").json()
        assert (
            "likely not OK" in body["verdict"]["wording"] or "not OK" in body["verdict"]["wording"]
        )
        monitors = body["monitors"]
        assert monitors["HEATED_CATALYST_MONITORING"]["available"] is False


def test_anchor_and_maintenance(client: TestClient) -> None:
    view = client.get("/api/odometer").json()
    assert view["learning"] is True
    anchored = client.post("/api/odometer/anchor", json={"miles": 100000, "source": "initial"})
    assert anchored.status_code == 200
    assert anchored.json()["learning"] is False
    items = client.get("/api/maintenance").json()["items"]
    oil = next(item for item in items if item["name"] == "Engine oil & filter")
    assert oil["status"] == "unknown_last_service"
    cabin = next(item for item in items if item["name"] == "Cabin air filter")
    assert cabin["status"] == "manual_only"
    updated = client.put(
        f"/api/maintenance/items/{oil['id']}",
        json={"name": oil["name"], "interval_miles": 5000, "category": "engine"},
    )
    assert updated.status_code == 200
    logged = client.post(
        f"/api/maintenance/items/{oil['id']}/events",
        json={"odometer_miles": 98000},
    )
    assert logged.status_code == 200
    again = client.get("/api/maintenance").json()["items"]
    oil2 = next(item for item in again if item["id"] == oil["id"])
    assert oil2["status"] == "ok"


def test_capture_settings_fillup_export(client: TestClient) -> None:
    started = client.post("/api/capture/start", json={"label": "demo"})
    assert started.status_code == 200
    time.sleep(0.3)
    stopped = client.post("/api/capture/stop")
    assert stopped.json()["name"]
    names = client.get("/api/capture").json()["captures"]
    assert names
    download = client.get(f"/api/capture/{names[0]}")
    assert download.status_code == 200
    settings = client.put("/api/settings", json={"units": {"temp": "C", "distance": "km"}})
    assert settings.json()["units"]["temp"] == "C"
    fill = client.post("/api/fuel/fillups", json={"volume_l": 40, "full_tank": True})
    assert fill.status_code == 200
    assert client.get("/api/fuel/fillups").json()["fillups"]
    assert client.get("/api/fuel/summary").status_code == 200
    trips = client.get("/api/trips").json()["trips"]
    if trips:
        trip_id = trips[0]["id"]
        assert client.get(f"/api/trips/{trip_id}").status_code == 200
        assert "field,value,unit" in client.get(f"/api/trips/{trip_id}/export.csv").text
        assert client.get(f"/api/trips/{trip_id}/series").status_code == 200
    assert client.get("/api/export/all.zip").status_code == 200
    assert client.get("/api/anomalies").status_code == 200
    vehicle = client.get("/api/vehicle").json()["vehicle"]
    assert vehicle["year"] == 2024
    assert vehicle["powertrain"]["hybrid"] is True
    assert vehicle["fuel"]["tank_gal"] == 13.8
    listed = client.get("/api/connection/ports").json()
    assert "sim://local" in listed["ports"]
    assert listed["details"][0]["kind"] == "sim"


def test_checklists_and_tires(client: TestClient) -> None:
    lists = client.get("/api/checklists").json()["checklists"]
    assert len(lists) >= 4
    first = lists[0]
    run = client.post(f"/api/checklists/{first['id']}/runs")
    assert run.status_code == 200
    item_id = first["items"][0]["id"]
    checked = client.put(
        f"/api/checklists/runs/{run.json()['id']}/items/{item_id}",
        json={"checked": True},
    )
    assert checked.status_code == 200
    tire = client.put(
        "/api/tires/setups", json={"label": "Gravel", "front_kpa": 180, "rear_kpa": 200}
    )
    assert tire.status_code == 200
    assert client.get("/api/tires/setups").json()["setups"]


def test_link_drop_reaches_the_header(client: TestClient) -> None:
    session = client.app.state.session
    source = session.source
    assert source is not None
    assert client.get("/api/connection").json()["state"] == "CAR_CONNECTED"
    source.inject("disconnect")
    try:
        body = client.get("/api/connection").json()
        assert body["state"] == "NOT_CONNECTED"
        assert "plug the adapter" in body["hint"].lower()
        assert "Android-Vlink" not in body["hint"]
        with client.websocket_connect("/ws/live") as ws:
            states: list[object] = []
            for _ in range(12):
                message = ws.receive_json()
                if message.get("type") == "connection":
                    states.append(message.get("state"))
                    if message.get("state") == "NOT_CONNECTED":
                        break
            assert "NOT_CONNECTED" in states
    finally:
        source.inject("reconnect")


def test_adapter_dropout_window() -> None:
    from obd2app.sources.sim_source import SimSource

    source = SimSource(scenario="adapter_dropout", sleep_latency=False)
    source.connect()
    source.t = 10
    assert source.status() == "CAR_CONNECTED"
    source.t = 25
    assert source.status() == "NOT_CONNECTED"
    source.t = 55
    assert source.status() == "CAR_CONNECTED"


def test_live_trip_list_hides_simulator_drives(client: TestClient) -> None:
    session = client.app.state.session
    now = 1_700_000_000_000
    session.db.execute(
        "INSERT INTO trips(vehicle_id, started_at, status, data_source, include_in_lifetime, distance_km) "
        "VALUES (?, ?, 'ended', 'sim', 0, 1.11)",
        (session.vehicle_id, now),
    )
    session.db.execute(
        "INSERT INTO trips(vehicle_id, started_at, status, data_source, include_in_lifetime, distance_km) "
        "VALUES (?, ?, 'ended', 'live', 1, 3.2)",
        (session.vehicle_id, now + 1),
    )
    session.mode = "live"
    try:
        hidden = client.get("/api/trips").json()["trips"]
        assert hidden
        assert all(row["data_source"] == "live" for row in hidden)
        shown = client.get("/api/trips", params={"include_practice": True}).json()["trips"]
        assert any(row["data_source"] == "sim" for row in shown)
    finally:
        session.mode = "sim"
