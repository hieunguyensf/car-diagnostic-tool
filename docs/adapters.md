# Adapters

Two adapters are documented. USB stays the simple path. Hieu's adapter is a **Vgate iCar Pro 2S** (Bluetooth 5.2, ELM327-compatible, Amazon B0CYZRMCK9, [vendor page](https://www.vgatemall.com/products-detail/i-80/)).

The vendor says the 2S advertises two Bluetooth names:

| Name | Radio | How you connect |
|---|---|---|
| `Android-Vlink` | Classic Bluetooth SPP | Pair in the OS. PIN `1234`. Android and Windows use this. On a Mac it becomes a serial port. |
| `IOS-Vlink` | BLE | No OS pairing. The app connects while the adapter is advertising. Experimental here. |

The 2S sleeps when the bus is idle and wakes when something connects. A hybrid does that often, because the gasoline engine stops in traffic. A new connection is the wake, so a dropped link is closed and opened again rather than poked with a command.

The app never sends Mode 08, UDS, or a flash. The only write is Mode 04, and it stays off until you enable it and confirm.

## USB (OBDLink EX)

The EX shows up as an FTDI serial port. python-OBD talks to it. The OBDLink phone app is not used.

1. Install the FTDI VCP driver (the macOS DEXT installer from FTDI).
2. Plug the EX into the car, then into the Mac. USB-C Macs need a USB-A adapter or hub.
3. `ls /dev/cu.*` should show a `usbserial` device.
4. Optional check, outside this app: `screen /dev/cu.usbserial-XXXX 115200`, then `ATZ` and `ATI`. Quit screen with `Ctrl-A` then `Ctrl-\`.
5. Settings → Scan ports, or set `adapter.transport: usb` and `adapter.port` to that device. `auto` lets python-OBD scan.

## Classic Bluetooth on a Mac (Android-Vlink)

This is the path to use first with the Vgate.

1. Ignition on (or the hybrid in READY) so the adapter has power. The first connect also wakes it if it slept.
2. System Settings → Bluetooth. Pair **Android-Vlink**. When macOS asks for a PIN, enter `1234`.
3. Find the serial device:

```bash
ls /dev/cu.* /dev/tty.*
```

You want the new name, often `cu.Android-Vlink` or similar. Two devices appear for one radio:

- **`/dev/cu.*` is the call-out port.** Open this one. It does not wait for another side to raise a carrier signal.
- **`/dev/tty.*` is the dial-in twin.** It waits for carrier. `screen` and python-OBD often hang on it forever. Do not select it.

Settings → Adapter → Bluetooth → Classic SPP → Scan ports lists both and marks the `tty.` one as the one to avoid. `GET /api/connection/ports` returns the same list in `details`.

4. Persist it:

```yaml
adapter:
  mode: live
  transport: bluetooth
  port: /dev/cu.Android-Vlink
  bluetooth:
    kind: spp
    device_name: Android-Vlink
    pin: "1234"
```

The PIN is documentation for the pairing step. The app does not transmit it.

`OBD2APP_TRANSPORT=bluetooth` and `OBD2APP_BT_KIND=spp` override the file for one run.

Bluetooth connect forces `fast: false`, sends the python-OBD low-power wake (a space, then a short pause, then ATZ), and uses at least 8 seconds for that first ATZ and protocol search. Live queries then wait at least 2 seconds instead of 0.1. Set `connect_timeout_s` or `timeout_s` higher if the adapter is still slow. A dropped link backs off from 1 second, doubling up to 30 seconds, and opens the port again so a sleeping 2S wakes.

## BLE (IOS-Vlink) — experimental

`IOS-Vlink` does not show up as `/dev/cu.*`. Nothing in this repo hardcodes a Vgate GATT UUID. On connect, the app walks the services the adapter actually exposes, skips the standard GAP / GATT / Device Information / Battery services, and uses the first remaining service that has both a write characteristic and a notify characteristic. If that guess is wrong, dump the tree and paste the two UUIDs into config.

```bash
uv sync --extra ble
python -m obd2app.ble_dump --name IOS-Vlink
```

The dump only connects to the adapter. It does not send OBD commands. `bleak` is an optional extra because classic SPP does not need it.

```yaml
adapter:
  transport: bluetooth
  bluetooth:
    kind: ble
    device_name: IOS-Vlink
    # leave these null to discover, or paste them from ble_dump
    service_uuid: null
    write_uuid: null
    notify_uuid: null
```

The bridge is a localhost `socket://` port. python-OBD speaks that socket the same way it speaks the simulator's fake ELM. An explicit baud of 9600 is passed only so python-OBD does not run its UART baud hunt against a TCP socket. It is not a claim about the radio.

## If the link drops

The session thread treats a lost adapter, or a live source that falls back to "not connected", as a dropout. It waits `initial_delay_s * multiplier ^ attempt` (default 1s, 2s, 4s, … capped at 30s), then closes and opens again. That new open is what wakes a 2S that slept while the Maverick was sitting in electric drive. A successful ELM or car connection resets the delay.
