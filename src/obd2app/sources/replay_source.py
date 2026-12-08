"""Play a ``.obdcap`` file back through the same source interface (SPEC §10.3)."""

from __future__ import annotations

from pathlib import Path

from obd2app.core.capture import read_capture
from obd2app.core.clock import Clock, SystemClock
from obd2app.sources.base import (
    ConnectionInfo,
    DtcRaw,
    MonitorBit,
    PidSpec,
    Sample,
    StatusSnapshot,
)


class ReplaySource:
    def __init__(
        self,
        path: Path,
        *,
        clock: Clock | None = None,
        speed_factor: float = 1.0,
        loop: bool = False,
    ) -> None:
        self.path = path
        self.clock = clock or SystemClock()
        self.speed_factor = speed_factor
        self.loop = loop
        self.header, rows = read_capture(path)
        self.rows = rows
        self._i = 0
        self._origin: float | None = None
        self._elapsed = 0.0
        self._connected = False
        self._latest: dict[str, Sample] = {}
        self._dtcs_stored: list[str] = []
        self._dtcs_pending: list[str] = []
        self._status = StatusSnapshot(False, 0, "spark", {})

    def connect(self) -> ConnectionInfo:
        self._connected = True
        self._origin = self.clock.monotonic()
        return self.info()

    def close(self) -> None:
        self._connected = False

    def status(self) -> str:
        return "CAR_CONNECTED" if self._connected else "NOT_CONNECTED"

    def supported(self) -> list[PidSpec]:
        raw = self.header.get("supported")
        specs: list[PidSpec] = []
        if isinstance(raw, list):
            for item in raw:
                if isinstance(item, dict) and "key" in item:
                    pid = item.get("pid")
                    specs.append(
                        PidSpec(
                            key=str(item["key"]),
                            mode=int(item.get("mode") or 1),
                            pid=int(pid) if isinstance(pid, int) else None,
                            name=str(item.get("name") or item["key"]),
                            unit=str(item["unit"]) if item.get("unit") else None,
                            min=None,
                            max=None,
                        )
                    )
        if not specs:
            keys = {str(row["key"]) for row in self.rows if row.get("type") == "sample"}
            specs = [PidSpec(key, 1, None, key, None, None, None) for key in sorted(keys)]
        return specs

    def info(self) -> ConnectionInfo:
        adapter = self.header.get("adapter")
        port = None
        protocol = None
        protocol_id = None
        elm = None
        voltage = None
        if isinstance(adapter, dict):
            port = str(adapter["port"]) if adapter.get("port") else None
            protocol = str(adapter["protocol_name"]) if adapter.get("protocol_name") else None
            protocol_id = str(adapter["protocol_id"]) if adapter.get("protocol_id") else None
            elm = str(adapter["elm_version"]) if adapter.get("elm_version") else None
            if isinstance(adapter.get("voltage_v"), int | float):
                voltage = float(adapter["voltage_v"])
        return ConnectionInfo(
            state=self.status(),
            port=port,
            protocol_name=protocol,
            protocol_id=protocol_id,
            elm_version=elm,
            voltage_v=voltage,
            supported_count=len(self.supported()),
            mode="replay",
        )

    def _elapsed_now(self) -> float:
        if self._origin is None:
            return self._elapsed
        return (self.clock.monotonic() - self._origin) * self.speed_factor

    def ready(self) -> list[Sample]:
        """Samples whose recorded timestamp has arrived, in file order."""
        if not self._connected:
            return []
        elapsed = self._elapsed_now()
        out: list[Sample] = []
        while self._i < len(self.rows):
            row = self.rows[self._i]
            raw_t = row.get("t")
            t_rel = float(raw_t) if isinstance(raw_t, int | float) else 0.0
            if t_rel > elapsed + 1e-9:
                break
            self._i += 1
            kind = row.get("type")
            if kind == "sample":
                sample = self._sample(row, t_rel)
                self._latest[sample.key] = sample
                out.append(sample)
            elif kind == "event":
                self._apply_event(row)
        if self.loop and self._i >= len(self.rows):
            self._i = 0
            self._origin = self.clock.monotonic()
        self._elapsed = elapsed
        return out

    def _sample(self, row: dict[str, object], t_rel: float) -> Sample:
        value = row.get("v")
        if not isinstance(value, float | int | str | bool) or value is None:
            value = None
        unit = str(row["u"]) if row.get("u") else None
        ok = bool(row.get("ok", value is not None))
        if value is None:
            ok = False
        return Sample(
            t_mono=self.clock.monotonic(),
            t_wall=self.clock.time(),
            key=str(row.get("key")),
            value=float(value) if isinstance(value, int | float) else value,
            unit=unit,
            latency_ms=_as_float(row.get("lat")),
            ok=ok,
        )

    def _apply_event(self, row: dict[str, object]) -> None:
        kind = row.get("kind")
        if kind == "dtc":
            stored = row.get("stored")
            pending = row.get("pending")
            self._dtcs_stored = [str(c) for c in stored] if isinstance(stored, list) else []
            self._dtcs_pending = [str(c) for c in pending] if isinstance(pending, list) else []
        elif kind == "status" and isinstance(row.get("monitors"), dict):
            monitors: dict[str, MonitorBit] = {}
            raw = row["monitors"]
            assert isinstance(raw, dict)
            for name, bit in raw.items():
                if isinstance(bit, dict):
                    monitors[str(name)] = MonitorBit(
                        bool(bit.get("available", False)),
                        bool(bit.get("complete", False)),
                    )
            self._status = StatusSnapshot(
                mil=bool(row.get("mil")),
                dtc_count=int(_as_float(row.get("dtc_count"))),
                ignition_type="spark",
                monitors=monitors,
            )

    def query(self, key: str) -> Sample:
        self.ready()
        found = self._latest.get(key)
        if found:
            return found
        return Sample(
            self.clock.monotonic(), self.clock.time(), key, None, None, 0, False, "no_sample_yet"
        )

    def read_status(self) -> StatusSnapshot:
        self.ready()
        return self._status

    def read_dtcs(self, kind: str) -> list[DtcRaw]:
        self.ready()
        codes = self._dtcs_stored if kind == "stored" else self._dtcs_pending
        return [DtcRaw(code, kind) for code in codes]

    def read_freeze_frame(self) -> dict[str, float]:
        return {}

    def read_vin(self) -> str | None:
        return None

    def clear_dtcs(self) -> None:
        self._dtcs_stored = []
        self._dtcs_pending = []

    def seek(self, t_rel: float) -> None:
        self._i = 0
        self._latest.clear()
        self._origin = self.clock.monotonic() - (
            t_rel / self.speed_factor if self.speed_factor else 0
        )


def _as_float(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0.0
    return float(value)
