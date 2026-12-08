"""Print installed distribution licenses and fail on banned packages."""

from __future__ import annotations

import importlib.metadata as metadata
import sys

BANNED = {"pymupdf", "fitz", "elm327-emulator"}


def main() -> None:
    bad: list[str] = []
    for dist in sorted(
        metadata.distributions(), key=lambda item: (item.metadata["Name"] or "").lower()
    ):
        name = dist.metadata["Name"] or ""
        license_name = dist.metadata.get("License-Expression") or dist.metadata.get("License") or ""
        print(f"{name}\t{dist.version}\t{license_name}")
        if name.lower() in BANNED:
            bad.append(name)
    if bad:
        print("banned packages:", ", ".join(bad), file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
