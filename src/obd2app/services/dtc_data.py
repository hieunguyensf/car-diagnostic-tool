"""OBDex-derived generic DTC text. Missing file degrades to structure-only."""

from __future__ import annotations

import gzip
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from obd2app.settings import ROOT

DATA_PATH = ROOT / "data" / "dtc_generic.min.json.gz"


@dataclass(frozen=True)
class DtcText:
    code: str
    category: str | None
    title: str | None
    description: str | None
    symptoms: tuple[str, ...]
    causes: tuple[tuple[str | None, str | None, str], ...]  # id, likelihood, label
    flags: dict[str, object]
    related: tuple[str, ...]
    in_dataset: bool


@lru_cache(maxsize=1)
def load_dtc_table(path: Path | None = None) -> dict[str, DtcText]:
    target = path or DATA_PATH
    if not target.is_file():
        return {}
    raw = gzip.decompress(target.read_bytes())
    payload = json.loads(raw.decode("utf-8"))
    table: dict[str, DtcText] = {}
    if not isinstance(payload, list):
        return table
    for item in payload:
        if not isinstance(item, dict) or "code" not in item:
            continue
        causes_raw = item.get("common_causes") or []
        causes: list[tuple[str | None, str | None, str]] = []
        if isinstance(causes_raw, list):
            for cause in causes_raw:
                if isinstance(cause, dict) and isinstance(cause.get("label"), str):
                    cid = cause.get("id")
                    like = cause.get("likelihood")
                    causes.append(
                        (
                            str(cid) if cid is not None else None,
                            str(like) if like is not None else None,
                            str(cause["label"]),
                        )
                    )
        symptoms_raw = item.get("symptoms") or []
        symptoms = tuple(str(s) for s in symptoms_raw) if isinstance(symptoms_raw, list) else ()
        raw_flags = item.get("flags")
        flags: dict[object, object] = raw_flags if isinstance(raw_flags, dict) else {}
        related_raw = item.get("related_codes") or []
        related = tuple(str(c) for c in related_raw) if isinstance(related_raw, list) else ()
        order = {"high": 0, "medium": 1, "low": 2}
        causes.sort(key=lambda c: order.get(c[1] or "", 9))
        code = str(item["code"])
        table[code] = DtcText(
            code=code,
            category=str(item["category"]) if item.get("category") else None,
            title=str(item["title"]) if item.get("title") else None,
            description=str(item["description"]) if item.get("description") else None,
            symptoms=symptoms,
            causes=tuple(causes),
            flags={str(k): v for k, v in flags.items()},
            related=related,
            in_dataset=True,
        )
    return table


def describe(code: str) -> DtcText:
    table = load_dtc_table()
    found = table.get(code.upper())
    if found:
        return found
    return DtcText(
        code=code.upper(),
        category=None,
        title=None,
        description=None,
        symptoms=(),
        causes=(),
        flags={},
        related=(),
        in_dataset=False,
    )
