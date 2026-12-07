"""OBD source protocol, samples, and connection types (SPEC §4.3, §9.1)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class PidSpec:
    key: str
    mode: int
    pid: int | None
    name: str
    unit: str | None
    min: float | None
    max: float | None
    tier: str = "B"


@dataclass(frozen=True)
class Sample:
    t_mono: float
    t_wall: float
    key: str
    value: float | str | bool | None
    unit: str | None
    latency_ms: float
    ok: bool
    reason: str | None = None


@dataclass(frozen=True)
class MonitorBit:
    available: bool
    complete: bool


@dataclass(frozen=True)
class StatusSnapshot:
    mil: bool
    dtc_count: int
    ignition_type: str
    monitors: dict[str, MonitorBit]
    warmups_since_clear: int | None = None
    km_since_clear: float | None = None
    # Mode 01 PID 41 (this drive cycle), when the ECU supports it.
    drive_cycle: dict[str, MonitorBit] | None = None


@dataclass(frozen=True)
class DtcRaw:
    code: str
    kind: str  # stored | pending


@dataclass(frozen=True)
class ConnectionInfo:
    state: str
    port: str | None = None
    protocol_name: str | None = None
    protocol_id: str | None = None
    elm_version: str | None = None
    voltage_v: float | None = None
    supported_count: int = 0
    mode: str = "sim"
    raw_support: dict[str, str] = field(default_factory=dict)


class SourceError(Exception):
    """Raised when a source cannot complete a read."""


class ObdSource(Protocol):
    def connect(self) -> ConnectionInfo: ...

    def close(self) -> None: ...

    def status(self) -> str: ...

    def supported(self) -> list[PidSpec]: ...

    def query(self, key: str) -> Sample: ...

    def read_status(self) -> StatusSnapshot: ...

    def read_dtcs(self, kind: str) -> list[DtcRaw]: ...

    def read_freeze_frame(self) -> dict[str, float]: ...

    def read_vin(self) -> str | None: ...

    def clear_dtcs(self) -> None: ...

    def info(self) -> ConnectionInfo: ...
