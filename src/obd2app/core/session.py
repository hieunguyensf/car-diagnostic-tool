"""Live session: one OBD thread, services, and the WebSocket fan-out."""

from __future__ import annotations

import asyncio
import json
import sqlite3
import threading
from collections.abc import Sequence
from pathlib import Path

from obd2app.api.errors import AppError
from obd2app.catalog import load_catalog
from obd2app.core.bus import EventBus
from obd2app.core.capture import CaptureHeader, CaptureWriter
from obd2app.core.clock import Clock, SystemClock, epoch_ms
from obd2app.core.db import Database
from obd2app.core.scheduler import Scheduler
from obd2app.services.anomalies import AnomalyEngine, AnomalyHint
from obd2app.services.dtc_data import describe
from obd2app.services.fuel import FuelAccumulator
from obd2app.services.maintenance import oil_life_estimate, status_for
from obd2app.services.manual.dtc_links import links_for
from obd2app.services.manual.dtc_links import pin as pin_link
from obd2app.services.manual.index import ManualIndex
from obd2app.services.odometer import OdometerService
from obd2app.services.readiness import MONITOR_LABELS, evaluate
from obd2app.settings import AppConfig, VehicleProfile, data_dir
from obd2app.sources.base import DtcRaw, Sample, StatusSnapshot
from obd2app.sources.ble_bridge import SocketBridge
from obd2app.sources.link import advertised_name, backoff_delay, live_link
from obd2app.sources.pyobd_source import PyObdSource
from obd2app.sources.replay_source import ReplaySource
from obd2app.sources.sim_source import SimSource
from obd2app.units import mi_to_km

# Monitor bitfields belong on the Diagnostics page, not as a gauge number.
_NOT_A_GAUGE = frozenset({"STATUS", "STATUS_DRIVE_CYCLE"})

HINTS = {
    "NOT_CONNECTED": "Not connected. Plug the adapter into the truck and turn the ignition on. The app keeps trying and will connect when the adapter wakes up.",
    "RECONNECTING": "Reconnecting. A new connection wakes an adapter that slept. Leave the ignition on.",
    "ELM_CONNECTED": "The adapter is on, but the truck is not answering. Push the plug in firmly.",
    "OBD_CONNECTED": "The truck's computers are asleep. Turn the ignition on. The engine can stay off.",
    "CAR_CONNECTED": "Talking to the truck.",
}


class Session:
    def __init__(
        self,
        cfg: AppConfig,
        vehicle: VehicleProfile,
        db: Database,
        clock: Clock | None = None,
    ) -> None:
        self.cfg = cfg
        self.vehicle = vehicle
        self.db = db
        self.clock: Clock = clock or SystemClock()
        self.bus = EventBus()
        self.catalog = load_catalog()
        self.vehicle_id = self._ensure_vehicle()
        self.odo = self._new_odo()
        self.fuel = FuelAccumulator(below_speed_kph=cfg.fuel.below_speed_show_rate_kph)
        self.anomalies = AnomalyEngine(
            clock=self.clock,
            enabled=cfg.anomalies.enabled,
            over_baseline_c=cfg.anomalies.coolant.over_baseline_c,
            sustained_s=cfg.anomalies.coolant.sustained_s,
            rise_c_per_min=cfg.anomalies.coolant.rise_c_per_min,
            trim_abs_pct=cfg.anomalies.fuel_trim.abs_pct,
            trim_sustained_s=cfg.anomalies.fuel_trim.sustained_s,
            voltage_low_v=cfg.anomalies.voltage_running_low_v,
            coolant_warn_c=vehicle.thermal.coolant_warn_c,
            coolant_crit_c=vehicle.thermal.coolant_crit_c,
            baseline_window=cfg.anomalies.coolant.baseline_window_trips,
        )
        root = data_dir(cfg)
        self.manuals = ManualIndex(db, self.clock, root / "manuals")
        self.captures_dir = root / "captures"
        self.captures_dir.mkdir(parents=True, exist_ok=True)
        self.latest: dict[str, Sample] = {}
        self.mode: str = cfg.adapter.mode
        self.source: SimSource | ReplaySource | PyObdSource | None = None
        self.scheduler: Scheduler | None = None
        self._ble_bridge: SocketBridge | None = None
        self._reconnect_attempt = 0
        self.loop: asyncio.AbstractEventLoop | None = None
        self._ws: list[asyncio.Queue[dict[str, object]]] = []
        self._ws_lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._batch: list[dict[str, object]] = []
        self._last_ws = 0.0
        self._last_derived = 0.0
        self._last_flush = 0.0
        self._trip_id: int | None = None
        self._rpm_zero_since: float | None = None
        self._disconnect_since: float | None = None
        self._announced_link: str | None = None
        self._link_override: str | None = None
        self._last_open_error: str | None = None
        self._retry_event = threading.Event()
        self._last_dtc_read: float | None = None
        self._last_speed = 0.0
        self._last_speed_mono = 0.0
        self._stft = 0.0
        self._ltft = 0.0
        self._capture: CaptureWriter | None = None
        self._capture_t0: float | None = None
        self._events: list[dict[str, object]] = []
        self._seed_reference()
        self._abort_open_trips()

    def _new_odo(self) -> OdometerService:
        odo = OdometerService(
            stock_tire=self.vehicle.tire_stock(),
            current_tire=self.vehicle.tire_current(),
            manual_factor=self.vehicle.speed_correction.manual_factor,
            min_calibration_km=self.cfg.odometer.min_calibration_km,
            source=self.cfg.adapter.mode,
        )
        odo.integrator.max_hold_s = self.cfg.odometer.max_hold_s
        odo.integrator.gap_threshold_s = self.cfg.odometer.gap_threshold_s
        odo.integrator.min_integrate_kph = self.cfg.odometer.min_integrate_kph
        odo.retarget()
        if self.vehicle.odometer.anchor_miles is not None:
            odo.set_anchor(
                mi_to_km(self.vehicle.odometer.anchor_miles), self.clock.time(), "initial"
            )
        return odo

    def _ensure_vehicle(self) -> int:
        row = self.db.query_one("SELECT id FROM vehicles ORDER BY id LIMIT 1")
        profile = self.vehicle.model_dump_json()
        now = epoch_ms(self.clock)
        if row is None:
            cur = self.db.execute(
                "INSERT INTO vehicles(name, profile_json, vin, created_at, updated_at) VALUES (?, ?, ?, ?, ?)",
                (self.vehicle.name, profile, self.vehicle.vin, now, now),
            )
            return int(cur.lastrowid or 1)
        self.db.execute(
            "UPDATE vehicles SET name=?, profile_json=?, updated_at=? WHERE id=?",
            (self.vehicle.name, profile, now, int(row["id"])),
        )
        return int(row["id"])

    def _seed_reference(self) -> None:
        count = self.db.query_one(
            "SELECT COUNT(*) AS n FROM maintenance_items WHERE vehicle_id=?",
            (self.vehicle_id,),
        )
        if count and int(count["n"]) == 0:
            for item in self.vehicle.maintenance:
                interval_km = None if item.interval_miles is None else mi_to_km(item.interval_miles)
                self.db.execute(
                    "INSERT INTO maintenance_items(vehicle_id, name, category, interval_km, interval_months, notes, manual_query) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (
                        self.vehicle_id,
                        item.name,
                        item.category,
                        interval_km,
                        item.interval_months,
                        item.notes,
                        f"{item.name} interval OR schedule OR replace",
                    ),
                )
        checks = self.db.query_one(
            "SELECT COUNT(*) AS n FROM checklists WHERE vehicle_id=?",
            (self.vehicle_id,),
        )
        if checks and int(checks["n"]) == 0:
            self._import_checklists()

    def _import_checklists(self) -> None:
        folder = Path(__file__).resolve().parents[3] / "data" / "checklists"
        if not folder.is_dir():
            return
        for sort, path in enumerate(sorted(folder.glob("*.yaml"))):
            import yaml

            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
            if not isinstance(loaded, dict):
                continue
            name = str(loaded.get("name") or path.stem)
            kind = str(loaded.get("kind") or "custom")
            cur = self.db.execute(
                "INSERT INTO checklists(vehicle_id, name, kind, template_id, sort) VALUES (?, ?, ?, ?, ?)",
                (self.vehicle_id, name, kind, path.stem, sort),
            )
            list_id = int(cur.lastrowid or 0)
            items = loaded.get("items") or []
            if isinstance(items, list):
                for index, item in enumerate(items):
                    if not isinstance(item, dict):
                        continue
                    self.db.execute(
                        "INSERT INTO checklist_items(checklist_id, label, detail, qty, sort) VALUES (?, ?, ?, ?, ?)",
                        (
                            list_id,
                            str(item.get("label") or "item"),
                            item.get("detail"),
                            item.get("qty"),
                            index,
                        ),
                    )

    def _abort_open_trips(self) -> None:
        self.db.execute(
            "UPDATE trips SET status='aborted', ended_at=? WHERE vehicle_id=? AND status='active'",
            (epoch_ms(self.clock), self.vehicle_id),
        )

    def start(self, loop: asyncio.AbstractEventLoop) -> None:
        """Start the session thread. A missing adapter must not stop the server."""
        self.loop = loop
        self._stop.clear()
        try:
            self._open_source()
        except Exception as exc:
            self._note_unavailable(exc)
        self._thread = threading.Thread(target=self._run, name="obd-session", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._finish_capture()
        self._close_source()

    def _close_source(self) -> None:
        source = self.source
        self.source = None
        self.scheduler = None
        if source is not None and hasattr(source, "close"):
            source.close()
        bridge = self._ble_bridge
        self._ble_bridge = None
        if bridge is not None:
            bridge.close()

    def _open_source(self) -> None:
        self._close_source()
        try:
            self._open_source_inner()
        except Exception:
            self._close_source()
            raise

    def _open_source_inner(self) -> None:
        mode = self.mode
        source: SimSource | ReplaySource | PyObdSource
        if mode == "replay":
            path = Path(self.cfg.replay.file)
            if not path.is_absolute():
                path = Path(__file__).resolve().parents[3] / path
            source = ReplaySource(
                path,
                clock=self.clock,
                speed_factor=self.cfg.replay.speed_factor,
                loop=self.cfg.replay.loop,
            )
        elif mode == "live":
            link = live_link(self.cfg.adapter)
            port = link.port
            if link.ble:
                from obd2app.sources.ble_link import open_experimental_ble

                _ignored, bridge = open_experimental_ble(
                    link.ble_name,
                    service_uuid=link.service_uuid,
                    write_uuid=link.write_uuid,
                    notify_uuid=link.notify_uuid,
                )
                self._ble_bridge = bridge
                port = bridge.url
            source = PyObdSource(
                port=port,
                baudrate=link.baudrate,
                protocol=link.protocol,
                fast=link.fast,
                timeout_s=link.query_timeout_s,
                connect_timeout_s=link.connect_timeout_s,
                wake_on_connect=link.wake_on_connect,
                check_voltage=link.check_voltage,
                catalog=self.catalog,
            )
        else:
            source = SimSource(
                scenario=self.cfg.sim.scenario,
                vehicle_class=self.cfg.sim.vehicle_class,
                speed_factor=self.cfg.sim.speed_factor,
                seed=self.cfg.sim.seed,
                clock=self.clock,
                sleep_latency=self.cfg.sim.sleep_latency,
                start_s=self.cfg.sim.start_s,
                catalog=self.catalog,
            )
        connect = source.connect
        connect()
        self.source = source
        self.odo.source = mode
        tiers = self.cfg.polling.tiers
        defaults = {"A": tiers.A, "B": tiers.B, "C": tiers.C, "D": tiers.D}
        scheduler = Scheduler(
            source=source,
            clock=self.clock,
            max_utilization=self.cfg.polling.max_utilization,
            ewma_alpha=self.cfg.polling.rtt_ewma_alpha,
            a_max_period_s=self.cfg.polling.A_max_period_s,
            tier_defaults=defaults,
        )
        self.scheduler = scheduler
        self._retarget_polls()

    def _reconnect_live(self, message: str) -> None:
        """Close and open again. A fresh open is what wakes a Vgate that slept."""
        retry = self.cfg.adapter.reconnect
        delay = backoff_delay(
            self._reconnect_attempt,
            retry.initial_delay_s,
            retry.max_delay_s,
            retry.multiplier,
        )
        self._reconnect_attempt += 1
        # Stay on "Not connected" during the wait so the hint stays plain.
        # "Reconnecting" is only for the attempt itself.
        self._link_override = "NOT_CONNECTED"
        self._announce_link()
        self._publish(
            {"type": "error", "code": "adapter_lost", "message": message, "retry_s": delay}
        )
        self._wait_retry(delay)
        if self._stop.is_set() or self.mode != "live":
            self._announce_link()
            return
        self._link_override = "RECONNECTING"
        self._announce_link()
        try:
            self._open_source()
        except Exception as exc:
            self._note_unavailable(exc)
            return
        self._link_override = None
        if self.source is not None and self.source.status() != "NOT_CONNECTED":
            self._reconnect_attempt = 0
        self._announce_link()

    def _retarget_polls(self) -> None:
        if self.scheduler is None or self.source is None:
            return
        supported = {spec.key: spec for spec in self.source.supported()}
        required = {"SPEED", "RPM", "COOLANT_TEMP"}
        if "FUEL_RATE" in supported:
            required.add("FUEL_RATE")
        elif "MAF" in supported:
            required.add("MAF")
        else:
            required.update({"INTAKE_PRESSURE", "INTAKE_TEMP"})
        required.add("FUEL_LEVEL")
        wanted: list[tuple[str, str, bool]] = []
        for key, spec in supported.items():
            if key in _NOT_A_GAUGE:
                continue
            entry = self.catalog.get(key)
            tier = entry.tier if entry else spec.tier
            is_required = key in required
            if self.cfg.polling.dashboard_only_visible and not is_required and tier in {"B", "C"}:
                # Still poll a useful default set so the dashboard is populated before a client subscribes.
                pass
            wanted.append((key, tier, is_required))
        self.scheduler.set_pids(wanted)

    def subscribe_keys(self, keys: list[str]) -> None:
        if self.scheduler is None or self.source is None:
            return
        supported = {spec.key for spec in self.source.supported()}
        wanted: list[tuple[str, str, bool]] = []
        required = {"SPEED", "RPM", "COOLANT_TEMP"}
        for key in supported:
            entry = self.catalog.get(key)
            tier = entry.tier if entry else "B"
            needed = key in required or key in keys or not self.cfg.polling.dashboard_only_visible
            if key in _NOT_A_GAUGE:
                continue
            if needed:
                wanted.append((key, tier, key in required))
        self.scheduler.set_pids(wanted)

    def _run(self) -> None:
        while not self._stop.is_set():
            scheduler = self.scheduler
            if scheduler is None:
                if self.mode == "live" and not self._stop.is_set():
                    self._reconnect_live(self._last_open_error or "Adapter is not available yet.")
                else:
                    self.clock.sleep(0.05)
                continue
            try:
                sample = scheduler.step()
            except Exception as exc:
                if self.mode == "live":
                    self._reconnect_live(str(exc))
                else:
                    self._publish({"type": "error", "code": "adapter_lost", "message": str(exc)})
                    self.clock.sleep(self.cfg.adapter.reconnect.initial_delay_s)
                continue
            if (
                self.mode == "live"
                and self.source is not None
                and self.source.status() == "NOT_CONNECTED"
            ):
                self._reconnect_live(
                    "Adapter link dropped. A new connection wakes a Vgate that slept while the hybrid was sitting."
                )
                continue
            if sample is not None:
                self._on_sample(sample)
            else:
                self.clock.sleep(scheduler.wait_hint())
            now = self.clock.monotonic()
            if now - self._last_ws >= 0.1 and self._batch:
                self._flush_ws()
            if now - self._last_derived >= 1.0:
                self._publish_derived()
                self._last_derived = now
            if self._trip_id and now - self._last_flush >= self.cfg.odometer.flush_s:
                self._flush_trip()
                self._last_flush = now
            self._watch_trip_end()
            self._announce_link()

    def _on_sample(self, sample: Sample) -> None:
        publish = remember_sample(self.latest, sample)
        self.fuel.observe(sample)
        if self._capture is not None and self._capture_t0 is not None:
            self._capture.sample(sample.t_mono - self._capture_t0, sample)
        value = sample.value if isinstance(sample.value, int | float) else None
        if sample.key == "SPEED":
            speed = float(value) if sample.ok and value is not None else None
            self.odo.step(sample.t_mono, speed, sample.ok and speed is not None)
            if speed is not None:
                self._last_speed = speed
                self._last_speed_mono = sample.t_mono
            rate, _method = self._rate()
            self.fuel.step(sample.t_mono, speed, rate)
        elif sample.key == "RPM":
            self._on_rpm(float(value) if sample.ok and value is not None else None, sample.t_mono)
        elif sample.key == "SHORT_FUEL_TRIM_1" and sample.ok and value is not None:
            self._stft = float(value)
        elif sample.key == "LONG_FUEL_TRIM_1" and sample.ok and value is not None:
            self._ltft = float(value)
            hint = self.anomalies.note_trim_pair(sample.t_mono, self._stft, self._ltft)
            if hint:
                self._hint(hint)
        if sample.key in {"COOLANT_TEMP", "RPM", "CONTROL_MODULE_VOLTAGE", "ELM_VOLTAGE"}:
            for hint in self.anomalies.update(
                sample.key, float(value) if value is not None else None, sample.ok, sample.t_mono
            ):
                self._hint(hint)
        if publish:
            self._batch.append(
                {
                    "k": sample.key,
                    "v": sample.value,
                    "ok": True,
                    "t": _sample_ms(sample),
                }
            )
        self._maybe_store(sample)

    def _rate(self) -> tuple[float | None, str]:
        fuel = self.vehicle.fuel
        return self.fuel.rate_lph(
            supported=set(self.latest),
            fuel_type=fuel.type,
            afr=fuel.afr_stoich,
            density=fuel.density_lb_per_gal,
            displacement_l=self.vehicle.engine.displacement_l,
            ve_pct=self.cfg.fuel.volumetric_efficiency_pct,
            aspiration=self.vehicle.engine.aspiration,
        )

    def _on_rpm(self, rpm: float | None, t: float) -> None:
        if rpm is not None and rpm > self.cfg.trips.start_when.rpm_gt:
            self._rpm_zero_since = None
            if self._trip_id is None:
                self._start_trip()
        elif rpm is None or rpm == 0:
            if self._rpm_zero_since is None:
                self._rpm_zero_since = t
        else:
            self._rpm_zero_since = None

    def _watch_trip_end(self) -> None:
        if self._trip_id is None or self._rpm_zero_since is None:
            return
        if self.clock.monotonic() - self._rpm_zero_since >= self.cfg.trips.end_when.rpm_eq_0_for_s:
            self._end_trip("ended")

    def _start_trip(self) -> None:
        now = epoch_ms(self.clock)
        cur = self.db.execute(
            "INSERT INTO trips(vehicle_id, started_at, status, data_source, include_in_lifetime) "
            "VALUES (?, ?, 'active', ?, ?)",
            (self.vehicle_id, now, self.mode, 1 if self.mode == "live" else 0),
        )
        self._trip_id = int(cur.lastrowid or 0)
        self._publish({"type": "event", "kind": "trip_started", "trip_id": self._trip_id})

    def _flush_trip(self) -> None:
        if self._trip_id is None:
            return
        rate, method = self._rate()
        del rate
        self.db.execute(
            "UPDATE trips SET distance_km=?, distance_km_raw=?, gap_s=?, gap_unaccounted_km=?, gap_count=?, "
            "moving_s=?, idle_s=?, fuel_l=?, fuel_method=? WHERE id=?",
            (
                self.odo.integrator.distance_km,
                self.odo.integrator.distance_raw_km,
                self.odo.integrator.gap_s,
                self.odo.integrator.gap_unaccounted_km,
                self.odo.integrator.gap_count,
                self.odo.integrator.moving_s,
                self.odo.integrator.idle_s,
                self.fuel.fuel_l,
                method,
                self._trip_id,
            ),
        )

    def _end_trip(self, status: str) -> None:
        self._flush_trip()
        if self._trip_id is None:
            return
        self.db.execute(
            "UPDATE trips SET status=?, ended_at=? WHERE id=?",
            (status, epoch_ms(self.clock), self._trip_id),
        )
        summary = {"trip_id": self._trip_id, "distance_km": self.odo.integrator.distance_km}
        self._publish(
            {"type": "event", "kind": "trip_ended", "trip_id": self._trip_id, "summary": summary}
        )
        self._trip_id = None

    def _maybe_store(self, sample: Sample) -> None:
        if self._trip_id is None or not sample.ok or not isinstance(sample.value, int | float):
            return
        ts = int(sample.t_wall * 1000)
        # Keep about 1 Hz per key.
        bucket = ts - (ts % 1000)
        try:
            self.db.execute(
                "INSERT OR IGNORE INTO samples(trip_id, ts, key, value) VALUES (?, ?, ?, ?)",
                (self._trip_id, bucket, sample.key, float(sample.value)),
            )
        except Exception:
            return

    def _hint(self, hint: AnomalyHint) -> None:
        cur = self.db.execute(
            "INSERT INTO anomaly_events(vehicle_id, trip_id, ts, rule_id, severity, message, evidence_json, manual_query, last_seen) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                self.vehicle_id,
                self._trip_id,
                epoch_ms(self.clock),
                hint.rule_id,
                hint.severity,
                hint.message,
                json.dumps(hint.evidence),
                hint.manual_query,
                epoch_ms(self.clock),
            ),
        )
        self._publish(
            {
                "type": "event",
                "kind": "anomaly",
                "id": int(cur.lastrowid or 0),
                "rule": hint.rule_id,
                "severity": hint.severity,
                "message": hint.message,
            }
        )

    def _flush_ws(self) -> None:
        if not self._batch:
            return
        self._batch = []
        self._last_ws = self.clock.monotonic()
        # Full last-good snapshot, not a delta. A phone that drops a socket
        # message, or reconnects, still has every PID that has ever succeeded.
        self._publish({"type": "samples", "t": epoch_ms(self.clock), "items": self._live_items()})

    def derived_view(self) -> dict[str, object]:
        """Current trip/economy message. Sent on publish and to each new socket."""
        view = self.odo.view()
        rate, method = self._rate()
        speed = self._last_speed
        instant = self.fuel.instant(speed, rate)
        mpg_trip = self.fuel.mpg()
        engine_off = self._engine_off()
        if engine_off:
            instant = {**instant, "mpg_inst": None, "show": "engine_off"}
        return {
            "type": "derived",
            "t": epoch_ms(self.clock),
            "odometer_km_est": view["est_km"],
            "trip_km": self.odo.integrator.distance_km,
            "fuel_lph": 0.0 if engine_off else rate,
            "mpg_inst": None if engine_off else instant["mpg_inst"],
            "mpg_trip": mpg_trip,
            "mpg_method": method,
            "confidence": view["confidence"],
            "learning": view["learning"],
            "uncertainty_km": view["uncertainty_km"],
            "engine_off": engine_off,
            "economy_label": "engine off" if engine_off else None,
        }

    def _publish_derived(self) -> None:
        self._publish(self.derived_view())

    def _engine_off(self) -> bool:
        if not self.vehicle.powertrain.hybrid:
            return False
        rpm = self.latest.get("RPM")
        if rpm is None or not rpm.ok or not isinstance(rpm.value, int | float):
            return False
        return float(rpm.value) < 50.0

    def _publish(self, message: dict[str, object]) -> None:
        self._events.append(message)
        if len(self._events) > 200:
            self._events = self._events[-200:]
        loop = self.loop
        if loop is None:
            return
        with self._ws_lock:
            queues = list(self._ws)
        for q in queues:
            loop.call_soon_threadsafe(_offer, q, message)

    def add_ws(self, q: asyncio.Queue[dict[str, object]]) -> None:
        with self._ws_lock:
            self._ws.append(q)

    def remove_ws(self, q: asyncio.Queue[dict[str, object]]) -> None:
        with self._ws_lock:
            if q in self._ws:
                self._ws.remove(q)

    def hello(self) -> dict[str, object]:
        return {
            "type": "hello",
            "protocol": 1,
            "server_time": epoch_ms(self.clock),
            "mode": self.mode,
            "vehicle_id": self.vehicle_id,
        }

    def connection_view(self) -> dict[str, object]:
        info = (
            self.source.info() if self.source is not None and hasattr(self.source, "info") else None
        )
        state = self._link_override or (info.state if info else "NOT_CONNECTED")
        return {
            "state": state,
            "port": info.port if info else None,
            "protocol_name": info.protocol_name if info else None,
            "protocol_id": info.protocol_id if info else None,
            "elm_version": info.elm_version if info else None,
            "voltage_v": info.voltage_v if info else None,
            "supported_count": info.supported_count if info else 0,
            "mode": self.mode,
            "transport": self.cfg.adapter.transport,
            "bluetooth_kind": self.cfg.adapter.bluetooth.kind,
            "device_name": advertised_name(self.cfg.adapter.bluetooth),
            "hint": HINTS.get(state, ""),
            "ladder": ["NOT_CONNECTED", "ELM_CONNECTED", "OBD_CONNECTED", "CAR_CONNECTED"],
        }

    def _announce_link(self) -> None:
        """Push connection changes. The header must not stay green after a dropout."""
        view = self.connection_view()
        state = str(view.get("state") or "NOT_CONNECTED")
        if state == self._announced_link:
            return
        self._announced_link = state
        self._publish({"type": "connection", **view})

    def pids_view(self) -> list[dict[str, object]]:
        if self.source is None:
            return []
        out: list[dict[str, object]] = []
        periods = self.scheduler.pids if self.scheduler else {}
        for spec in self.source.supported():
            if spec.key in _NOT_A_GAUGE:
                continue
            poll = periods.get(spec.key)
            out.append(
                {
                    "key": spec.key,
                    "name": spec.name,
                    "unit": spec.unit,
                    "min": spec.min,
                    "max": spec.max,
                    "tier": spec.tier,
                    "period_s": poll.period_s if poll else None,
                    "health": "ok",
                    "in_catalog": spec.key in self.catalog,
                }
            )
        return out

    def latest_view(self) -> dict[str, object]:
        items = []
        for key, sample in self.latest.items():
            if key in _NOT_A_GAUGE or not sample.ok or sample.value is None:
                continue
            items.append(
                {
                    "key": key,
                    "value": sample.value,
                    "unit": sample.unit,
                    "ok": True,
                    "t": _sample_ms(sample),
                    "reason": sample.reason,
                }
            )
        return {"items": items}

    def _live_items(self) -> list[dict[str, object]]:
        raw = self.latest_view().get("items")
        if not isinstance(raw, list):
            return []
        items: list[dict[str, object]] = []
        for row in raw:
            if not isinstance(row, dict):
                continue
            items.append({"k": row["key"], "v": row["value"], "ok": True, "t": row["t"]})
        return items

    def set_mode(
        self, mode: str, scenario: str | None = None, file: str | None = None
    ) -> dict[str, object]:
        if mode not in {"live", "sim", "replay"}:
            raise AppError(422, "bad_mode", "mode must be live, sim, or replay")
        self.mode = mode
        if mode == "live":
            self.cfg.adapter.mode = "live"
        elif mode == "replay":
            self.cfg.adapter.mode = "replay"
        else:
            self.cfg.adapter.mode = "sim"
        if scenario:
            self.cfg.sim.scenario = scenario
        if file:
            self.cfg.replay.file = file
        try:
            self._open_source()
        except Exception as exc:
            # Live mode stays up while the adapter is asleep, unplugged, or out of range.
            if self.mode != "live":
                raise AppError(502, "adapter", str(exc)) from exc
            self._note_unavailable(exc)
        return self.connection_view()

    def request_retry(self) -> dict[str, object]:
        """Skip the backoff and look for the adapter again. Safe while it is still absent."""
        self._reconnect_attempt = 0
        self._retry_event.set()
        if self.mode == "live" and (self.source is None or self.source.status() == "NOT_CONNECTED"):
            self._link_override = "RECONNECTING"
            self._announced_link = None
            self._announce_link()
        return self.connection_view()

    def _note_unavailable(self, exc: Exception) -> None:
        self._last_open_error = str(exc)
        self._link_override = "NOT_CONNECTED"
        self._announced_link = None
        self._announce_link()

    def _wait_retry(self, delay: float) -> None:
        """Sleep, but wake early when the owner presses Try again or the process stops."""
        if delay <= 0 or self._retry_event.is_set():
            self._retry_event.clear()
            return
        waited = 0.0
        while waited < delay and not self._stop.is_set():
            if self._retry_event.is_set():
                self._retry_event.clear()
                return
            step = min(0.25, delay - waited)
            self.clock.sleep(step)
            waited += step

    def read_codes(self) -> dict[str, object]:
        if self.scheduler is None:
            raise AppError(409, "not_connected", "no adapter session")
        result = self.scheduler.enqueue("read_dtcs")
        if isinstance(result, Exception):
            raise AppError(502, "adapter", str(result))
        if not isinstance(result, dict):
            raise AppError(502, "adapter", "empty response")
        stored = result["stored"]
        pending = result["pending"]
        status = result["status"]
        assert isinstance(stored, list) and isinstance(pending, list)
        assert isinstance(status, StatusSnapshot)
        now = epoch_ms(self.clock)
        cards = []
        for raw in [*stored, *pending]:
            assert isinstance(raw, DtcRaw)
            text = describe(raw.code)
            self._upsert_dtc(raw, now)
            cards.append(
                self._card(raw.code, raw.kind, text_title=text.title, in_dataset=text.in_dataset)
            )
        self._last_dtc_read = self.clock.time()
        self._save_readiness(status)
        return {
            "mil": status.mil,
            "dtc_count": status.dtc_count,
            "stored": [c for c in cards if c["kind"] == "stored"],
            "pending": [c for c in cards if c["kind"] == "pending"],
            "freeze_frame": result["freeze"],
            "read_at": now,
            "footer": "Hints only — your factory manual is the source of truth.",
        }

    def _upsert_dtc(self, raw: DtcRaw, now: int) -> None:
        row = self.db.query_one(
            "SELECT id FROM dtc_events WHERE vehicle_id=? AND code=? AND kind=? AND cleared_at IS NULL",
            (self.vehicle_id, raw.code, raw.kind),
        )
        if row:
            self.db.execute("UPDATE dtc_events SET last_seen=? WHERE id=?", (now, int(row["id"])))
        else:
            self.db.execute(
                "INSERT INTO dtc_events(vehicle_id, ts, code, kind, trip_id, first_seen, last_seen) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.vehicle_id, now, raw.code, raw.kind, self._trip_id, now, now),
            )
            self._publish({"type": "event", "kind": "dtc_new", "codes": [raw.code]})

    def _card(
        self, code: str, kind: str, *, text_title: str | None, in_dataset: bool
    ) -> dict[str, object]:
        text = describe(code)
        manual_id = self._ready_manual()
        links: list[dict[str, object]] = []
        if manual_id is not None:
            links = links_for(self.db, self.manuals, manual_id, code)
        return {
            "code": code,
            "kind": kind,
            "title": text.title,
            "description": text.description,
            "symptoms": list(text.symptoms),
            "causes": [{"id": c[0], "likelihood": c[1], "label": c[2]} for c in text.causes],
            "in_dataset": in_dataset,
            "manufacturer_specific": not in_dataset,
            "note": None
            if in_dataset
            else "Manufacturer-specific or unlisted — search your manual",
            "manual_links": links,
            "footer": "Hints only — your factory manual is the source of truth.",
        }

    def lookup(self, code: str) -> dict[str, object]:
        text = describe(code.upper())
        return self._card(code.upper(), "stored", text_title=text.title, in_dataset=text.in_dataset)

    def clear_codes(self, body: dict[str, object]) -> dict[str, object]:
        if not self.cfg.safety.allow_clear_dtc:
            raise AppError(
                403,
                "clear_disabled",
                "Clear codes is disabled. Set safety.allow_clear_dtc or OBD2APP_ALLOW_CLEAR_DTC=1.",
            )
        if (
            body.get("confirm_text") != "CLEAR"
            or not body.get("acknowledge_readiness_reset")
            or not body.get("acknowledge_freeze_frame_loss")
        ):
            raise AppError(
                422,
                "confirmation_missing",
                "Type CLEAR and acknowledge that readiness monitors reset and freeze-frame data is erased.",
            )
        if self._last_dtc_read is None or self.clock.time() - self._last_dtc_read > 600:
            raise AppError(
                409, "codes_not_read_recently", "Read codes first (within the last 10 minutes)."
            )
        if (
            self.cfg.safety.refuse_clear_if_moving
            and self._last_speed > 0
            and self.clock.monotonic() - self._last_speed_mono < 5
        ):
            raise AppError(
                409, "vehicle_moving", "Refusing to clear codes while the vehicle is moving."
            )
        if self.scheduler is None:
            raise AppError(409, "not_connected", "no adapter session")
        codes = self.db.query(
            "SELECT code, kind FROM dtc_events WHERE vehicle_id=? AND cleared_at IS NULL",
            (self.vehicle_id,),
        )
        status = self.scheduler.enqueue("read_status")
        result = self.scheduler.enqueue("clear_dtcs")
        if isinstance(result, Exception):
            self._audit(codes, status, str(body.get("confirm_text")), "error", str(result))
            raise AppError(502, "adapter", str(result))
        now = epoch_ms(self.clock)
        self.db.execute(
            "UPDATE dtc_events SET cleared_at=? WHERE vehicle_id=? AND cleared_at IS NULL",
            (now, self.vehicle_id),
        )
        audit_id = self._audit(codes, status, "CLEAR", "ok", None)
        return {"cleared": True, "audit_id": audit_id}

    def _audit(
        self,
        codes: Sequence[sqlite3.Row],
        status: object,
        text: str,
        result: str,
        error: str | None,
    ) -> int:
        dumped = json.dumps([{key: row[key] for key in row.keys()} for row in codes])  # noqa: SIM118
        cur = self.db.execute(
            "INSERT INTO clear_audit(ts, vehicle_id, dtcs_json, freeze_frame_json, readiness_json, confirmed_text, result, error) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                epoch_ms(self.clock),
                self.vehicle_id,
                dumped,
                None,
                json.dumps(status, default=str),
                text,
                result,
                error,
            ),
        )
        return int(cur.lastrowid or 0)

    def readiness(self, refresh: bool = False) -> dict[str, object]:
        if refresh and self.scheduler is not None:
            status = self.scheduler.enqueue("read_status")
            if isinstance(status, StatusSnapshot) and _worth_saving(status):
                self._save_readiness(status)
            elif isinstance(status, StatusSnapshot):
                existing = self.db.query_one(
                    "SELECT id FROM readiness_snapshots WHERE vehicle_id=? LIMIT 1",
                    (self.vehicle_id,),
                )
                if existing is None:
                    self._save_readiness(status)
        row = self.db.query_one(
            "SELECT * FROM readiness_snapshots WHERE vehicle_id=? ORDER BY ts DESC LIMIT 1",
            (self.vehicle_id,),
        )
        if row is None and self.source is not None and hasattr(self.source, "read_status"):
            snap = self.source.read_status()
            self._save_readiness(snap)
            row = self.db.query_one(
                "SELECT * FROM readiness_snapshots WHERE vehicle_id=? ORDER BY ts DESC LIMIT 1",
                (self.vehicle_id,),
            )
        if row is None:
            return {"monitors": [], "verdict": None}
        monitors = json.loads(str(row["monitors_json"]))
        verdict = json.loads(str(row["verdict_json"])) if row["verdict_json"] else None
        return {
            "ts": row["ts"],
            "mil": bool(row["mil"]),
            "dtc_count": row["dtc_count"],
            "ignition_type": row["ignition_type"],
            "monitors": monitors,
            "warmups_since_clear": row["warmups_since_clear"],
            "km_since_clear": row["km_since_clear"],
            "verdict": verdict,
        }

    def _save_readiness(self, status: StatusSnapshot) -> None:
        drive = status.drive_cycle or {}
        monitors = {
            name: {
                "available": bit.available,
                "complete": bit.complete,
                "label": MONITOR_LABELS.get(name, name.replace("_", " ").title()),
                "drive_complete": drive[name].complete if name in drive else None,
            }
            for name, bit in status.monitors.items()
        }
        verdict = evaluate(
            rule_set=self.vehicle.emissions.rule_set,
            year=self.vehicle.year,
            fuel=self.vehicle.fuel.type,
            mil=status.mil,
            monitors={name: (bit.available, bit.complete) for name, bit in status.monitors.items()},
        )
        self.db.execute(
            "INSERT INTO readiness_snapshots(vehicle_id, ts, mil, dtc_count, ignition_type, monitors_json, "
            "warmups_since_clear, km_since_clear, verdict_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                self.vehicle_id,
                epoch_ms(self.clock),
                1 if status.mil else 0,
                status.dtc_count,
                status.ignition_type,
                json.dumps(monitors),
                status.warmups_since_clear,
                status.km_since_clear,
                json.dumps(
                    {
                        "verdict": verdict.verdict,
                        "wording": verdict.wording,
                        "summary": verdict.summary,
                        "incomplete": list(verdict.incomplete),
                        "reference": verdict.reference,
                        "rule_set": verdict.rule_set,
                    }
                ),
            ),
        )

    def _ready_manual(self) -> int | None:
        row = self.db.query_one(
            "SELECT id FROM manuals WHERE vehicle_id=? AND status='ready' ORDER BY id DESC LIMIT 1",
            (self.vehicle_id,),
        )
        return int(row["id"]) if row else None

    def pin_manual(self, code: str, chunk_id: int, pinned: bool) -> None:
        manual_id = self._ready_manual()
        if manual_id is None:
            raise AppError(404, "no_manual", "Index a manual first")
        pin_link(self.db, manual_id, code, chunk_id, pinned)

    def maintenance_view(self) -> list[dict[str, object]]:
        est = self.odo.est_km()
        rows = self.db.query(
            "SELECT * FROM maintenance_items WHERE vehicle_id=? AND active=1 ORDER BY id",
            (self.vehicle_id,),
        )
        out = []
        for row in rows:
            last = self.db.query_one(
                "SELECT * FROM maintenance_events WHERE item_id=? ORDER BY performed_at DESC LIMIT 1",
                (int(row["id"]),),
            )
            stat = status_for(
                est_km=est,
                interval_km=row["interval_km"],
                interval_months=row["interval_months"],
                last_km=None if last is None else last["odometer_km"],
                last_ts_ms=None if last is None else int(last["performed_at"]),
                now_ms=epoch_ms(self.clock),
                due_soon_pct=self.cfg.maintenance.due_soon_pct,
                due_soon_days=self.cfg.maintenance.due_soon_days,
            )
            previous = row["last_alert_status"]
            if stat.status in {"due_soon", "due", "overdue"} and previous != stat.status:
                self.db.execute(
                    "UPDATE maintenance_items SET last_alert_status=? WHERE id=?",
                    (stat.status, int(row["id"])),
                )
                self._publish(
                    {
                        "type": "event",
                        "kind": "maintenance_due",
                        "item_id": int(row["id"]),
                        "status": stat.status,
                    }
                )
            name = str(row["name"] or "")
            oil_pct: float | None = None
            oil_label: str | None = None
            if "oil" in name.lower():
                last_km = None
                last_ts = None
                if last is not None and last["odometer_km"] is not None:
                    last_km = float(last["odometer_km"])
                if last is not None and last["performed_at"] is not None:
                    last_ts = int(last["performed_at"])
                oil_pct, oil_label = oil_life_estimate(
                    interval_km=None if row["interval_km"] is None else float(row["interval_km"]),
                    interval_months=None
                    if row["interval_months"] is None
                    else int(row["interval_months"]),
                    last_km=last_km,
                    last_ts_ms=last_ts,
                    est_km=est,
                    now_ms=epoch_ms(self.clock),
                )
            out.append(
                {
                    "id": int(row["id"]),
                    "name": name,
                    "category": row["category"],
                    "interval_km": row["interval_km"],
                    "interval_months": row["interval_months"],
                    "notes": row["notes"],
                    "status": stat.status,
                    "remaining_km": stat.remaining_km,
                    "remaining_days": stat.remaining_days,
                    "next_due_km": stat.next_due_km,
                    "next_due_date": stat.next_due_date,
                    "manual_query": row["manual_query"],
                    "last_odometer_km": None if last is None else last["odometer_km"],
                    "last_performed_at": None if last is None else last["performed_at"],
                    "oil_life_pct": oil_pct,
                    "oil_life_label": oil_label,
                }
            )
        return out

    def start_capture(self, label: str | None = None) -> str:
        stamp = epoch_ms(self.clock)
        name = f"{stamp}-{label or self.vehicle.name}.obdcap.gz".replace(" ", "-")
        header = CaptureHeader(
            created=str(stamp),
            source=self.mode,
            adapter={
                "port": "sim://local",
                "protocol_name": self.connection_view().get("protocol_name"),
                "voltage_v": 12.6,
            },
            vehicle={
                "year": self.vehicle.year,
                "make": self.vehicle.make,
                "model": self.vehicle.model,
                "vin": None,
            },
            supported=[{"key": spec["key"], "unit": spec["unit"]} for spec in self.pids_view()],
            pii_scrubbed=True,
        )
        self._capture = CaptureWriter(self.captures_dir / name, header)
        self._capture_t0 = self.clock.monotonic()
        return name

    def stop_capture(self) -> str | None:
        if self._capture is None:
            return None
        name = self._capture.path.name
        self._finish_capture()
        return name

    def _finish_capture(self) -> None:
        if self._capture is not None:
            self._capture.close()
            self._capture = None


def remember_sample(latest: dict[str, Sample], sample: Sample) -> bool:
    """Keep the last good value. Return True when it should be published.

    A timeout or a null read must not erase a number the gauge is already showing.
    The first failed read is stored so callers know the PID was tried, and it is
    not published (there is nothing to show yet).
    """
    previous = latest.get(sample.key)
    if sample.ok and sample.value is not None:
        latest[sample.key] = sample
        return True
    if previous is not None and previous.ok and previous.value is not None:
        return False
    latest[sample.key] = sample
    return False


def _sample_ms(sample: Sample) -> int:
    wall = sample.t_wall
    if wall > 10_000_000_000:
        return int(wall)
    return int(wall * 1000)


def _worth_saving(status: StatusSnapshot) -> bool:
    return any(bit.available for bit in status.monitors.values())


def _offer(q: asyncio.Queue[dict[str, object]], message: dict[str, object]) -> None:
    try:
        q.put_nowait(message)
    except asyncio.QueueFull:
        try:
            q.get_nowait()
        except asyncio.QueueEmpty:
            return
        try:
            q.put_nowait(message)
        except asyncio.QueueFull:
            return
