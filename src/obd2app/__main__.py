"""``python -m obd2app`` and the ``obd2app`` console script."""

from __future__ import annotations

import uvicorn

from obd2app.settings import load_config


def main() -> None:
    cfg = load_config()
    uvicorn.run(
        "obd2app.main:app",
        host=cfg.server.host,
        port=cfg.server.port,
        factory=False,
    )


if __name__ == "__main__":
    main()
