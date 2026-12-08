"""``.obdcap`` JSON-Lines capture (SPEC §10.3). VIN is omitted unless requested."""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO, cast

from obd2app import __version__
from obd2app.sources.base import Sample


@dataclass
class CaptureHeader:
    created: str
    source: str
    adapter: dict[str, object]
    vehicle: dict[str, object]
    supported: list[dict[str, object]]
    pii_scrubbed: bool = True

    def to_json(self) -> dict[str, object]:
        return {
            "type": "header",
            "format": "obdcap/1",
            "created": self.created,
            "app_version": __version__,
            "source": self.source,
            "adapter": self.adapter,
            "vehicle": self.vehicle,
            "supported": self.supported,
            "pii_scrubbed": self.pii_scrubbed,
        }


class CaptureWriter:
    def __init__(self, path: Path, header: CaptureHeader) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._fh: TextIO
        if path.suffix == ".gz" or path.name.endswith(".obdcap.gz"):
            # Held open until close(); a context manager would close before samples are written.
            self._fh = cast(TextIO, gzip.open(path, "wt", encoding="utf-8"))  # noqa: SIM115
        else:
            self._fh = path.open("w", encoding="utf-8")
        self._write(header.to_json())
        self._since_flush = 0.0

    def _write(self, obj: dict[str, object]) -> None:
        line = json.dumps(obj, separators=(",", ":"))
        self._fh.write(line + "\n")

    def sample(self, t_rel: float, sample: Sample) -> None:
        self._write(
            {
                "type": "sample",
                "t": round(t_rel, 3),
                "key": sample.key,
                "v": sample.value,
                "u": sample.unit,
                "lat": round(sample.latency_ms, 1),
                "ok": sample.ok,
            }
        )
        self._since_flush += 1
        if self._since_flush >= 20:
            self._fh.flush()
            self._since_flush = 0

    def event(self, t_rel: float, kind: str, **fields: object) -> None:
        payload: dict[str, object] = {"type": "event", "t": round(t_rel, 3), "kind": kind}
        payload.update(fields)
        self._write(payload)
        self._fh.flush()

    def close(self) -> None:
        self._fh.flush()
        self._fh.close()


def read_capture(path: Path) -> tuple[dict[str, object], list[dict[str, object]]]:
    header: dict[str, object] | None = None
    rows: list[dict[str, object]] = []
    fh_ctx: TextIO
    if path.name.endswith(".gz"):
        fh_ctx = cast(TextIO, gzip.open(path, "rt", encoding="utf-8"))  # noqa: SIM115
    else:
        fh_ctx = path.open("r", encoding="utf-8")
    with fh_ctx as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"corrupt capture at byte offset near {exc.pos}") from exc
            if not isinstance(obj, dict):
                continue
            if obj.get("type") == "header" and header is None:
                header = {str(k): v for k, v in obj.items()}
            else:
                rows.append({str(k): v for k, v in obj.items()})
    if header is None:
        raise ValueError("capture is missing a header")
    return header, rows


def iter_samples(rows: list[dict[str, object]]) -> Iterator[dict[str, object]]:
    for row in rows:
        if row.get("type") == "sample":
            yield row
