"""REST routes. SI units in, SI units out. The UI converts."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from pathlib import Path

from fastapi import APIRouter, File, Request, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from obd2app import __version__
from obd2app.api.errors import AppError
from obd2app.core.db import fts5_available
from obd2app.core.session import Session
from obd2app.services.manual.extract import OCR_INSTRUCTION
from obd2app.services.readiness import BAR_REFERENCE
from obd2app.units import mi_to_km

router = APIRouter(prefix="/api")


def _session(request: Request) -> Session:
    session = request.app.state.session
    assert isinstance(session, Session)
    return session


class ModeBody(BaseModel):
    mode: str
    scenario: str | None = None
    file: str | None = None


class AnchorBody(BaseModel):
    km: float | None = None
    miles: float | None = None
    source: str = "initial"
    confirm_out_of_range: bool = False


class ClearBody(BaseModel):
    confirm_text: str
    acknowledge_readiness_reset: bool = False
    acknowledge_freeze_frame_loss: bool = False


class FillupBody(BaseModel):
    ts: int | None = None
    volume_l: float
    full_tank: bool = True
    odometer_km_user: float | None = None
    price_total: float | None = None
    note: str | None = None


class ItemBody(BaseModel):
    name: str
    category: str | None = None
    interval_km: float | None = None
    interval_miles: float | None = None
    interval_months: int | None = None
    notes: str | None = None


class EventBody(BaseModel):
    performed_at: int | None = None
    odometer_km: float | None = None
    odometer_miles: float | None = None
    cost: float | None = None
    parts: str | None = None
    notes: str | None = None


class SettingsBody(BaseModel):
    units: dict[str, str] | None = None


class PinBody(BaseModel):
    chunk_id: int
    pinned: bool = True


class CaptureBody(BaseModel):
    label: str | None = None


class ReplayBody(BaseModel):
    name: str | None = None
    file: str | None = None
    speed: float = 1.0


class ChecklistItemBody(BaseModel):
    label: str
    detail: str | None = None
    qty: int | None = None


class TireBody(BaseModel):
    label: str
    front_kpa: float | None = None
    rear_kpa: float | None = None
    tire_size: str | None = None
    notes: str | None = None


class ConnectBody(BaseModel):
    port: str | None = None
    protocol: str | None = None
    transport: str | None = None
    bluetooth_kind: str | None = None


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    session = _session(request)
    return {
        "status": "ok",
        "version": __version__,
        "mode": session.mode,
        "db_ok": True,
        "fts5_ok": session.db.fts5 and fts5_available(session.db._conn),
    }


@router.get("/connection")
def connection(request: Request) -> dict[str, object]:
    return _session(request).connection_view()


@router.post("/connection/connect")
def connect(request: Request, body: ConnectBody | None = None) -> dict[str, object]:
    session = _session(request)
    if body and body.port:
        session.cfg.adapter.port = body.port
    if body and body.protocol:
        session.cfg.adapter.protocol = body.protocol
    if body and body.transport in ("usb", "bluetooth"):
        session.cfg.adapter.transport = body.transport  # type: ignore[assignment]
    if body and body.bluetooth_kind in ("spp", "ble"):
        session.cfg.adapter.bluetooth.kind = body.bluetooth_kind  # type: ignore[assignment]
    return session.set_mode(session.mode)


@router.post("/connection/retry")
def connection_retry(request: Request) -> dict[str, object]:
    """Look for the adapter again. Does not fail the request when it is still absent."""
    return _session(request).request_retry()


@router.post("/connection/disconnect")
def disconnect(request: Request) -> dict[str, object]:
    session = _session(request)
    if session.source is not None and hasattr(session.source, "close"):
        session.source.close()
    return session.connection_view()


@router.get("/connection/ports")
def ports(request: Request) -> dict[str, object]:
    from obd2app.sources.ports import classify_ports, list_host_ports

    session = _session(request)
    extra: list[str] = []
    if session.mode == "live":
        from obd2app.sources.pyobd_source import PyObdSource

        extra = PyObdSource(
            port=None,
            baudrate=None,
            protocol=None,
            fast=True,
            timeout_s=0.1,
            check_voltage=False,
        ).scan_ports()
    discovered = [item.path for item in list_host_ports()]
    details = [item.as_dict() for item in classify_ports([*discovered, *extra])]
    adapter = session.cfg.adapter
    if adapter.transport == "bluetooth" and adapter.bluetooth.kind == "ble":
        from obd2app.sources.link import advertised_name

        name = advertised_name(adapter.bluetooth)
        details.insert(
            0,
            {
                "path": f"ble://{name}",
                "kind": "ble",
                "preferred": True,
                "note": (
                    f"BLE device {name}. macOS does not give this adapter a serial port; "
                    "the app connects to it directly."
                ),
            },
        )
    if session.mode != "live":
        details.insert(
            0,
            {
                "path": "sim://local",
                "kind": "sim",
                "preferred": True,
                "note": "Built-in simulator. Switch to live to open a USB or Bluetooth adapter.",
            },
        )
    return {"ports": [str(item["path"]) for item in details], "details": details}


@router.put("/mode")
def set_mode(request: Request, body: ModeBody) -> dict[str, object]:
    return _session(request).set_mode(body.mode, body.scenario, body.file)


@router.get("/pids")
def pids(request: Request) -> dict[str, object]:
    return {"pids": _session(request).pids_view()}


@router.get("/live/latest")
def latest(request: Request) -> dict[str, object]:
    return _session(request).latest_view()


@router.get("/vehicle")
def get_vehicle(request: Request) -> dict[str, object]:
    return {"vehicle": json.loads(_session(request).vehicle.model_dump_json())}


@router.put("/vehicle")
def put_vehicle(request: Request, body: dict[str, object]) -> dict[str, object]:
    # Re-validate through the same model the file loader uses. Unknown intervals stay null.
    from obd2app.settings import VehicleProfile

    try:
        profile = VehicleProfile.model_validate(body.get("vehicle", body))
    except Exception as exc:
        raise AppError(422, "invalid_vehicle", str(exc)) from exc
    session = _session(request)
    session.vehicle = profile
    session.db.execute(
        "UPDATE vehicles SET profile_json=?, name=? WHERE id=?",
        (profile.model_dump_json(), profile.name, session.vehicle_id),
    )
    return {"vehicle": json.loads(profile.model_dump_json())}


@router.get("/odometer")
def odometer(request: Request) -> dict[str, object]:
    return _session(request).odo.view()


@router.post("/odometer/anchor")
def anchor(request: Request, body: AnchorBody) -> dict[str, object]:
    session = _session(request)
    km = body.km if body.km is not None else (None if body.miles is None else mi_to_km(body.miles))
    if km is None:
        raise AppError(422, "missing_km", "Provide km or miles")
    if body.source == "calibration":
        try:
            factor = session.odo.calibrate(
                km, session.clock.time(), confirm_out_of_range=body.confirm_out_of_range
            )
        except ValueError as exc:
            raise AppError(422, "calibration_refused", str(exc)) from exc
        session.db.execute(
            "INSERT INTO odometer_anchors(vehicle_id, anchor_km, anchor_ts, source, correction_factor) "
            "VALUES (?, ?, ?, 'calibration', ?)",
            (session.vehicle_id, km, int(session.clock.time() * 1000), factor),
        )
        view = session.odo.view()
        view["calibration_factor"] = factor
        return view
    session.odo.set_anchor(
        km, session.clock.time(), body.source if body.source != "calibration" else "initial"
    )
    session.db.execute(
        "INSERT INTO odometer_anchors(vehicle_id, anchor_km, anchor_ts, source) VALUES (?, ?, ?, ?)",
        (session.vehicle_id, km, int(session.clock.time() * 1000), body.source),
    )
    return session.odo.view()


@router.get("/trips")
def trips(request: Request, limit: int = 50, include_practice: bool = False) -> dict[str, object]:
    session = _session(request)
    practice = ""
    if session.mode == "live" and not include_practice:
        practice = " AND data_source='live'"
    rows = session.db.query(
        f"SELECT * FROM trips WHERE vehicle_id=?{practice} ORDER BY started_at DESC LIMIT ?",
        (session.vehicle_id, limit),
    )
    return {"trips": [_public_row(row) for row in rows], "mode": session.mode}


@router.get("/trips/{trip_id}")
def trip_detail(request: Request, trip_id: int) -> dict[str, object]:
    session = _session(request)
    row = session.db.query_one(
        "SELECT * FROM trips WHERE id=? AND vehicle_id=?", (trip_id, session.vehicle_id)
    )
    if row is None:
        raise AppError(404, "not_found", "trip not found")
    return {"trip": _public_row(row)}


@router.get("/trips/{trip_id}/series")
def trip_series(
    request: Request, trip_id: int, keys: str = "SPEED,RPM,COOLANT_TEMP"
) -> dict[str, object]:
    session = _session(request)
    wanted = [key.strip() for key in keys.split(",") if key.strip()]
    rows = session.db.query(
        "SELECT ts, key, value FROM samples WHERE trip_id=? ORDER BY ts",
        (trip_id,),
    )
    series: dict[str, list[dict[str, object]]] = {key: [] for key in wanted}
    for row in rows:
        key = str(row["key"])
        if key in series:
            series[key].append({"t": row["ts"], "v": row["value"]})
    return {"series": series}


@router.get("/trips/{trip_id}/export.csv")
def trip_csv(request: Request, trip_id: int) -> Response:
    session = _session(request)
    row = session.db.query_one("SELECT * FROM trips WHERE id=?", (trip_id,))
    if row is None:
        raise AppError(404, "not_found", "trip not found")
    lines = ["field,value,unit"]
    for key in ("distance_km", "fuel_l", "moving_s", "idle_s", "gap_s", "max_speed_kph"):
        lines.append(f"{key},{row[key]},")
    lines[1] = f"distance_km,{row['distance_km']},km"
    body = "\n".join(lines) + "\n"
    return Response(content=body, media_type="text/csv")


@router.delete("/trips/{trip_id}")
def delete_trip(request: Request, trip_id: int) -> dict[str, bool]:
    _session(request).db.execute("DELETE FROM trips WHERE id=?", (trip_id,))
    return {"deleted": True}


@router.get("/fuel/summary")
def fuel_summary(request: Request) -> dict[str, object]:
    session = _session(request)
    rate, method = session._rate()
    return {
        "method": method,
        "fuel_l": session.fuel.fuel_l,
        "mpg_trip": session.fuel.mpg(),
        "fuel_lph": rate,
        "instant": session.fuel.instant(session._last_speed, rate),
        "k_fuel": session.fuel.k_fuel,
        "coverage": session.fuel.coverage(session.odo.integrator.distance_km),
        "confidence": "low" if session.mode != "live" else "medium",
        "note": "Estimate. Method and fill-up calibration are shown; this is not a lab measurement.",
    }


@router.post("/fuel/fillups")
def add_fillup(request: Request, body: FillupBody) -> dict[str, object]:
    session = _session(request)
    ts = body.ts or int(session.clock.time() * 1000)
    cur = session.db.execute(
        "INSERT INTO fillups(vehicle_id, ts, volume_l, full_tank, odometer_km_est, odometer_km_user, price_total, note) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            session.vehicle_id,
            ts,
            body.volume_l,
            1 if body.full_tank else 0,
            session.odo.est_km(),
            body.odometer_km_user,
            body.price_total,
            body.note,
        ),
    )
    _maybe_calibrate_fuel(session)
    return {"id": int(cur.lastrowid or 0), "k_fuel": session.fuel.k_fuel}


@router.get("/fuel/fillups")
def list_fillups(request: Request) -> dict[str, object]:
    session = _session(request)
    rows = session.db.query(
        "SELECT * FROM fillups WHERE vehicle_id=? ORDER BY ts",
        (session.vehicle_id,),
    )
    return {"fillups": [_public_row(row) for row in rows], "k_fuel": session.fuel.k_fuel}


@router.delete("/fuel/fillups/{fillup_id}")
def delete_fillup(request: Request, fillup_id: int) -> dict[str, bool]:
    _session(request).db.execute("DELETE FROM fillups WHERE id=?", (fillup_id,))
    return {"deleted": True}


@router.get("/maintenance")
def maintenance(request: Request) -> dict[str, object]:
    return {"items": _session(request).maintenance_view(), "odometer": _session(request).odo.view()}


@router.post("/maintenance/items")
def add_item(request: Request, body: ItemBody) -> dict[str, object]:
    session = _session(request)
    interval_km = body.interval_km
    if interval_km is None and body.interval_miles is not None:
        interval_km = mi_to_km(body.interval_miles)
    cur = session.db.execute(
        "INSERT INTO maintenance_items(vehicle_id, name, category, interval_km, interval_months, notes, manual_query) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            session.vehicle_id,
            body.name,
            body.category,
            interval_km,
            body.interval_months,
            body.notes,
            f"{body.name} interval OR schedule OR replace",
        ),
    )
    return {"id": int(cur.lastrowid or 0)}


@router.put("/maintenance/items/{item_id}")
def update_item(request: Request, item_id: int, body: ItemBody) -> dict[str, object]:
    session = _session(request)
    interval_km = body.interval_km
    if interval_km is None and body.interval_miles is not None:
        interval_km = mi_to_km(body.interval_miles)
    session.db.execute(
        "UPDATE maintenance_items SET name=?, category=?, interval_km=?, interval_months=?, notes=? WHERE id=?",
        (body.name, body.category, interval_km, body.interval_months, body.notes, item_id),
    )
    return {"id": item_id}


@router.delete("/maintenance/items/{item_id}")
def deactivate_item(request: Request, item_id: int) -> dict[str, bool]:
    _session(request).db.execute("UPDATE maintenance_items SET active=0 WHERE id=?", (item_id,))
    return {"deactivated": True}


@router.post("/maintenance/items/{item_id}/events")
def log_service(request: Request, item_id: int, body: EventBody) -> dict[str, object]:
    session = _session(request)
    odo = body.odometer_km
    if odo is None and body.odometer_miles is not None:
        odo = mi_to_km(body.odometer_miles)
    if odo is None:
        odo = session.odo.est_km()
    ts = body.performed_at or int(session.clock.time() * 1000)
    cur = session.db.execute(
        "INSERT INTO maintenance_events(item_id, performed_at, odometer_km, odometer_is_estimate, cost, parts, notes) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            item_id,
            ts,
            odo,
            1 if body.odometer_km is None and body.odometer_miles is None else 0,
            body.cost,
            body.parts,
            body.notes,
        ),
    )
    session.db.execute("UPDATE maintenance_items SET last_alert_status=NULL WHERE id=?", (item_id,))
    return {"id": int(cur.lastrowid or 0)}


@router.get("/dtc")
def dtc_cached(request: Request) -> dict[str, object]:
    session = _session(request)
    rows = session.db.query(
        "SELECT * FROM dtc_events WHERE vehicle_id=? AND cleared_at IS NULL ORDER BY last_seen DESC",
        (session.vehicle_id,),
    )
    return {
        "codes": [session.lookup(str(row["code"])) | {"kind": row["kind"]} for row in rows],
        "footer": "Hints only — your factory manual is the source of truth.",
    }


@router.post("/dtc/read")
def dtc_read(request: Request) -> dict[str, object]:
    return _session(request).read_codes()


@router.post("/dtc/clear")
def dtc_clear(request: Request, body: ClearBody) -> dict[str, object]:
    return _session(request).clear_codes(body.model_dump())


@router.get("/dtc/lookup/{code}")
def dtc_lookup(request: Request, code: str) -> dict[str, object]:
    return _session(request).lookup(code)


@router.put("/dtc/{code}/manual-links")
def dtc_pin(request: Request, code: str, body: PinBody) -> dict[str, bool]:
    _session(request).pin_manual(code.upper(), body.chunk_id, body.pinned)
    return {"ok": True}


@router.get("/readiness")
def readiness(request: Request) -> dict[str, object]:
    payload = _session(request).readiness(refresh=False)
    payload["reference"] = BAR_REFERENCE
    return payload


@router.post("/readiness/refresh")
def readiness_refresh(request: Request) -> dict[str, object]:
    payload = _session(request).readiness(refresh=True)
    payload["reference"] = BAR_REFERENCE
    return payload


@router.get("/anomalies")
def anomalies(request: Request, active: bool = True) -> dict[str, object]:
    session = _session(request)
    sql = "SELECT * FROM anomaly_events WHERE vehicle_id=?"
    if active:
        sql += " AND acknowledged_at IS NULL"
    sql += " ORDER BY ts DESC LIMIT 50"
    rows = session.db.query(sql, (session.vehicle_id,))
    return {"anomalies": [_public_row(row) for row in rows]}


@router.post("/anomalies/{event_id}/ack")
def ack_anomaly(request: Request, event_id: int) -> dict[str, bool]:
    session = _session(request)
    session.db.execute(
        "UPDATE anomaly_events SET acknowledged_at=? WHERE id=?",
        (int(session.clock.time() * 1000), event_id),
    )
    return {"ok": True}


@router.get("/manual")
def manuals(request: Request) -> dict[str, object]:
    session = _session(request)
    rows = session.db.query(
        "SELECT * FROM manuals WHERE vehicle_id=? ORDER BY id DESC", (session.vehicle_id,)
    )
    return {"manuals": [_public_row(row) for row in rows], "ocr_instruction": OCR_INSTRUCTION}


@router.post("/manual")
async def add_manual(
    request: Request, file: UploadFile | None = File(default=None)
) -> dict[str, object]:
    session = _session(request)
    if file is None:
        raise AppError(422, "missing_file", "Upload a PDF")
    if file.content_type not in {None, "application/pdf", "application/octet-stream"} and not (
        file.filename or ""
    ).lower().endswith(".pdf"):
        raise AppError(415, "not_pdf", "Only PDF manuals can be indexed")
    data = await file.read()
    if len(data) > session.cfg.server.upload_max_bytes:
        raise AppError(413, "too_large", "PDF exceeds the upload cap")
    dest = session.manuals.dir / "upload.pdf"
    dest.write_bytes(data)
    manual_id = session.manuals.add_file(session.vehicle_id, dest, file.filename)
    return {"id": manual_id}


@router.post("/manual/path")
def add_manual_path(request: Request, body: dict[str, str]) -> dict[str, object]:
    session = _session(request)
    raw = body.get("path")
    if not raw:
        raise AppError(422, "missing_path", "path is required")
    path = Path(raw).expanduser()
    if not path.is_file() or path.suffix.lower() != ".pdf":
        raise AppError(422, "bad_path", "path must be an existing PDF")
    manual_id = session.manuals.add_file(session.vehicle_id, path, path.stem)
    return {"id": manual_id}


@router.get("/manual/{manual_id}/status")
def manual_status(request: Request, manual_id: int) -> dict[str, object]:
    found = _session(request).manuals.status(manual_id)
    if found is None:
        raise AppError(404, "not_found", "manual not found")
    return found


@router.get("/manual/{manual_id}/locate")
def manual_locate(request: Request, manual_id: int, page: int) -> dict[str, object]:
    session = _session(request)
    row = session.db.query_one("SELECT id FROM manuals WHERE id=?", (manual_id,))
    if row is None:
        raise AppError(404, "not_found", "manual not found")
    return session.manuals.locate_page(manual_id, page)


@router.get("/manual/{manual_id}/search")
def manual_search(
    request: Request, manual_id: int, q: str = "", limit: int = 10, torque_only: bool = False
) -> dict[str, object]:
    rows = _session(request).manuals.search(manual_id, q, limit=limit, torque_only=torque_only)
    return {"results": rows, "verify": "Verify against the original manual page."}


@router.get("/manual/{manual_id}/page/{page}.png")
def manual_page(request: Request, manual_id: int, page: int, scale: float = 1.5) -> Response:
    session = _session(request)
    row = session.db.query_one("SELECT file_path FROM manuals WHERE id=?", (manual_id,))
    if row is None:
        raise AppError(404, "not_found", "manual not found")
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(row["file_path"]))
    if page < 1 or page > len(pdf):
        raise AppError(404, "bad_page", "page out of range")
    rendered = pdf[page - 1].render(scale=scale)
    image = rendered.to_pil()
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


@router.get("/manual/{manual_id}/file")
def manual_file(request: Request, manual_id: int) -> FileResponse:
    row = _session(request).db.query_one(
        "SELECT file_path, title FROM manuals WHERE id=?", (manual_id,)
    )
    if row is None:
        raise AppError(404, "not_found", "manual not found")
    return FileResponse(
        str(row["file_path"]),
        media_type="application/pdf",
        filename=str(row["title"] or "manual") + ".pdf",
        content_disposition_type="inline",
    )


@router.get("/checklists")
def checklists(request: Request) -> dict[str, object]:
    session = _session(request)
    lists = session.db.query(
        "SELECT * FROM checklists WHERE vehicle_id=? ORDER BY sort", (session.vehicle_id,)
    )
    payload = []
    for item in lists:
        children = session.db.query(
            "SELECT * FROM checklist_items WHERE checklist_id=? AND archived=0 ORDER BY sort",
            (int(item["id"]),),
        )
        payload.append({**_public_row(item), "items": [_public_row(child) for child in children]})
    return {"checklists": payload}


@router.post("/checklists/{checklist_id}/items")
def add_check_item(request: Request, checklist_id: int, body: ChecklistItemBody) -> dict[str, int]:
    cur = _session(request).db.execute(
        "INSERT INTO checklist_items(checklist_id, label, detail, qty) VALUES (?, ?, ?, ?)",
        (checklist_id, body.label, body.detail, body.qty),
    )
    return {"id": int(cur.lastrowid or 0)}


@router.post("/checklists/{checklist_id}/runs")
def start_run(request: Request, checklist_id: int) -> dict[str, object]:
    session = _session(request)
    now = int(session.clock.time() * 1000)
    cur = session.db.execute(
        "INSERT INTO checklist_runs(checklist_id, started_at) VALUES (?, ?)",
        (checklist_id, now),
    )
    run_id = int(cur.lastrowid or 0)
    items = session.db.query(
        "SELECT id FROM checklist_items WHERE checklist_id=? AND archived=0",
        (checklist_id,),
    )
    for item in items:
        session.db.execute(
            "INSERT INTO checklist_run_items(run_id, item_id, checked) VALUES (?, ?, 0)",
            (run_id, int(item["id"])),
        )
    return {"id": run_id}


@router.put("/checklists/runs/{run_id}/items/{item_id}")
def check_item(
    request: Request, run_id: int, item_id: int, body: dict[str, object]
) -> dict[str, bool]:
    checked = 1 if body.get("checked") else 0
    _session(request).db.execute(
        "UPDATE checklist_run_items SET checked=?, note=? WHERE run_id=? AND item_id=?",
        (checked, body.get("note"), run_id, item_id),
    )
    return {"ok": True}


@router.post("/checklists/runs/{run_id}/complete")
def complete_run(request: Request, run_id: int) -> dict[str, bool]:
    session = _session(request)
    session.db.execute(
        "UPDATE checklist_runs SET completed_at=? WHERE id=?",
        (int(session.clock.time() * 1000), run_id),
    )
    return {"ok": True}


@router.get("/tires/setups")
def tire_setups(request: Request) -> dict[str, object]:
    session = _session(request)
    rows = session.db.query(
        "SELECT * FROM tire_setups WHERE vehicle_id=? ORDER BY updated_at DESC",
        (session.vehicle_id,),
    )
    return {"setups": [_public_row(row) for row in rows]}


@router.put("/tires/setups")
def put_tire(request: Request, body: TireBody) -> dict[str, object]:
    session = _session(request)
    now = int(session.clock.time() * 1000)
    cur = session.db.execute(
        "INSERT INTO tire_setups(vehicle_id, label, front_kpa, rear_kpa, tire_size, notes, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            session.vehicle_id,
            body.label,
            body.front_kpa,
            body.rear_kpa,
            body.tire_size,
            body.notes,
            now,
        ),
    )
    return {"id": int(cur.lastrowid or 0)}


@router.post("/capture/start")
def capture_start(request: Request, body: CaptureBody | None = None) -> dict[str, str]:
    label = body.label if body else None
    return {"name": _session(request).start_capture(label)}


@router.post("/capture/stop")
def capture_stop(request: Request) -> dict[str, object]:
    return {"name": _session(request).stop_capture()}


@router.get("/capture")
def capture_list(request: Request) -> dict[str, object]:
    session = _session(request)
    files = sorted(path.name for path in session.captures_dir.glob("*.obdcap*"))
    return {"captures": files}


@router.get("/capture/{name}")
def capture_download(request: Request, name: str) -> FileResponse:
    session = _session(request)
    path = (session.captures_dir / name).resolve()
    if not str(path).startswith(str(session.captures_dir.resolve())) or not path.is_file():
        raise AppError(404, "not_found", "capture not found")
    return FileResponse(path, filename=name)


@router.post("/replay/start")
def replay_start(request: Request, body: ReplayBody) -> dict[str, object]:
    session = _session(request)
    target = body.file
    if body.name and not target:
        target = str(session.captures_dir / body.name)
    session.cfg.replay.speed_factor = body.speed
    return session.set_mode("replay", file=target)


@router.get("/settings")
def get_settings(request: Request) -> dict[str, object]:
    session = _session(request)
    return {"units": session.cfg.units.model_dump(), "safety": session.cfg.safety.model_dump()}


@router.put("/settings")
def put_settings(request: Request, body: SettingsBody) -> dict[str, object]:
    session = _session(request)
    if body.units:
        data = session.cfg.units.model_dump()
        data.update(body.units)
        from obd2app.settings import UnitsConfig

        session.cfg.units = UnitsConfig.model_validate(data)
        session.db.execute(
            "INSERT INTO settings(key, value_json) VALUES ('units', ?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json",
            (session.cfg.units.model_dump_json(),),
        )
    return get_settings(request)


@router.get("/export/all.zip")
def export_all(request: Request) -> StreamingResponse:
    session = _session(request)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as archive:
        archive.write(session.db.path, arcname="obd2.sqlite")
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/zip")


def _public_row(row: sqlite3.Row) -> dict[str, object]:
    return {str(key): row[key] for key in row.keys()}  # noqa: SIM118


def _maybe_calibrate_fuel(session: Session) -> None:
    rows = session.db.query(
        "SELECT * FROM fillups WHERE vehicle_id=? AND full_tank=1 ORDER BY ts",
        (session.vehicle_id,),
    )
    if len(rows) < 2:
        return
    # Two full tanks: compare the latest added volume to fuel integrated since the previous one.
    # With a faithful sim this ratio is near 1. We still record it.
    actual = float(rows[-1]["volume_l"])
    estimated = session.fuel.fuel_l or actual
    if estimated <= 0:
        return
    factor = actual / estimated
    if 0.6 <= factor <= 1.6:
        session.fuel.k_fuel = factor
