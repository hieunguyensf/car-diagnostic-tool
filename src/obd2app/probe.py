"""`python -m obd2app.probe` prints what the current source can see.

In the simulator this is a dry run. On a live adapter it records protocol, PIDs, and a few latencies.
"""

from __future__ import annotations

import json

from obd2app.core.clock import SystemClock
from obd2app.settings import load_config
from obd2app.sources.base import ObdSource
from obd2app.sources.sim_source import SimSource


def _report(source: ObdSource) -> dict[str, object]:
    info = source.connect()
    supported = [spec.key for spec in source.supported()]
    report: dict[str, object] = {
        "state": info.state,
        "protocol_name": info.protocol_name,
        "protocol_id": info.protocol_id,
        "voltage_v": info.voltage_v,
        "supported": supported,
    }
    if info.state == "CAR_CONNECTED":
        for key in ("RPM", "SPEED", "COOLANT_TEMP"):
            if key in supported:
                sample = source.query(key)
                report[key] = {
                    "value": sample.value,
                    "ok": sample.ok,
                    "latency_ms": sample.latency_ms,
                }
    source.close()
    return report


def main() -> None:
    cfg = load_config()
    if cfg.adapter.mode == "sim":
        source: ObdSource = SimSource(
            scenario=cfg.sim.scenario,
            vehicle_class=cfg.sim.vehicle_class,
            clock=SystemClock(),
            seed=cfg.sim.seed,
        )
    else:
        from obd2app.sources.link import live_link
        from obd2app.sources.pyobd_source import PyObdSource

        link = live_link(cfg.adapter)
        if link.ble:
            print(
                json.dumps(
                    {
                        "error": (
                            "BLE is experimental. Start the app and choose BLE there, "
                            "or run python -m obd2app.ble_dump first."
                        )
                    }
                )
            )
            return
        source = PyObdSource(
            port=link.port,
            baudrate=link.baudrate,
            protocol=link.protocol,
            fast=link.fast,
            timeout_s=link.query_timeout_s,
            connect_timeout_s=link.connect_timeout_s,
            wake_on_connect=link.wake_on_connect,
            check_voltage=link.check_voltage,
        )
    print(json.dumps(_report(source), indent=2))


if __name__ == "__main__":
    main()
