"""PID catalog metadata loaded from ``data/pid_catalog.yaml``."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from obd2app.settings import ROOT

CATALOG_PATH = ROOT / "data" / "pid_catalog.yaml"


@dataclass(frozen=True)
class CatalogEntry:
    key: str
    name: str
    unit: str | None
    mode: int
    pid: int | None
    min: float | None
    max: float | None
    tier: str
    needed_by: tuple[str, ...]


def load_catalog(path: Path | None = None) -> dict[str, CatalogEntry]:
    target = path or CATALOG_PATH
    loaded = yaml.safe_load(target.read_text(encoding="utf-8"))
    if not isinstance(loaded, dict):
        return {}
    out: dict[str, CatalogEntry] = {}
    for key, raw in loaded.items():
        if not isinstance(raw, dict):
            continue
        pid_raw = raw.get("pid")
        pid = int(pid_raw) if isinstance(pid_raw, int) else None
        needed = raw.get("needed_by") or []
        needed_by = tuple(str(item) for item in needed) if isinstance(needed, list) else ()
        out[str(key)] = CatalogEntry(
            key=str(key),
            name=str(raw.get("name") or key),
            unit=str(raw["unit"]) if raw.get("unit") is not None else None,
            mode=int(raw.get("mode") or 1),
            pid=pid,
            min=float(raw["min"]) if isinstance(raw.get("min"), int | float) else None,
            max=float(raw["max"]) if isinstance(raw.get("max"), int | float) else None,
            tier=str(raw.get("tier") or "B"),
            needed_by=needed_by,
        )
    return out
