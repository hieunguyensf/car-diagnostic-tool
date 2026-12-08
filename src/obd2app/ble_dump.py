"""Print GATT services for a BLE OBD adapter. Experimental. No vehicle commands."""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Any


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Experimental: list GATT services on a BLE ELM327 clone such as IOS-Vlink. "
            "This connects to the adapter only. It does not send OBD commands, and it "
            "does not assume any vendor UUID."
        )
    )
    parser.add_argument(
        "--name", default="IOS-Vlink", help="Advertised BLE name (default IOS-Vlink)"
    )
    parser.add_argument("--timeout", type=float, default=15.0, help="Scan timeout in seconds")
    args = parser.parse_args(argv)
    try:
        from obd2app.sources.ble_link import require_bleak

        bleak = require_bleak()
    except RuntimeError as exc:
        print(exc, file=sys.stderr)
        raise SystemExit(2) from exc
    asyncio.run(_dump(bleak, args.name, args.timeout))


async def _dump(bleak: Any, name: str, timeout: float) -> None:
    scanner = bleak.BleakScanner
    print(f"Scanning {timeout:.0f}s for {name!r}. BLE is experimental.", flush=True)
    device = await scanner.find_device_by_name(name, timeout=timeout)
    if device is None:
        print(
            f"No device named {name!r} is advertising. "
            "IOS-Vlink is not paired in System Settings; the adapter has to be awake.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    address = getattr(device, "address", "")
    print(f"Found {getattr(device, 'name', name)} {address}")
    client = bleak.BleakClient(device)
    await client.connect()
    try:
        services = client.services
        if not services:
            print("Connected, but the device returned no GATT services.")
            return
        for service in services:
            print(f"service {service.uuid}")
            for char in service.characteristics:
                props = ",".join(str(item) for item in char.properties)
                print(f"  char {char.uuid}  {props}")
        print(
            "If connect cannot pick a channel, copy one write characteristic and one "
            "notify characteristic into bluetooth.write_uuid and bluetooth.notify_uuid."
        )
    finally:
        await client.disconnect()


if __name__ == "__main__":
    main()
