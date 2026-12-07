"""Download OBDex generic.min.json and write the trimmed gzip the app ships.

The raw file is about 31 MB. We keep English title, description, symptoms, causes,
flags, and related codes. Run from the repo root:

    uv run python scripts/build_dtc_data.py
"""

from __future__ import annotations

import gzip
import json
import urllib.request
from pathlib import Path

SOURCE = "https://foerbsnavi.github.io/OBDex/generic.min.json"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "dtc_generic.min.json.gz"


def trim(payload: list[object]) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for item in payload:
        if not isinstance(item, dict) or "code" not in item:
            continue
        title = item.get("title")
        description = item.get("description")
        symptoms = []
        for symptom in item.get("symptoms") or []:
            if isinstance(symptom, dict) and symptom.get("en"):
                symptoms.append(symptom["en"])
        causes = []
        for cause in item.get("common_causes") or []:
            if not isinstance(cause, dict):
                continue
            label = cause.get("label")
            if isinstance(label, dict) and label.get("en"):
                causes.append(
                    {
                        "id": cause.get("id"),
                        "likelihood": cause.get("likelihood"),
                        "label": label["en"],
                    }
                )
        rows.append(
            {
                "code": item["code"],
                "category": item.get("category"),
                "title": title.get("en") if isinstance(title, dict) else title,
                "description": description.get("en")
                if isinstance(description, dict)
                else description,
                "symptoms": symptoms,
                "common_causes": causes,
                "flags": item.get("flags") or {},
                "related_codes": item.get("related_codes") or [],
            }
        )
    return rows


def main() -> None:
    with urllib.request.urlopen(SOURCE, timeout=120) as response:
        payload = json.load(response)
    if not isinstance(payload, list):
        raise SystemExit("OBDex payload was not a list")
    raw = json.dumps(trim(payload), separators=(",", ":")).encode()
    OUT.write_bytes(gzip.compress(raw, mtime=0))
    print(f"wrote {OUT} ({OUT.stat().st_size} bytes, {len(payload)} codes)")


if __name__ == "__main__":
    main()
