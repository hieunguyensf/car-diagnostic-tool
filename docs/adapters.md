# Adapter

Recommended laptop adapter: **OBDLink EX (USB)**. It shows up as an FTDI serial port. The app talks to it through python-OBD. It does not use the OBDLink phone app.

## macOS and the FTDI driver

1. Install the FTDI VCP driver (the macOS DEXT installer from FTDI). OBDLink's own note for the EX is that macOS needs this driver; their software list is Android and Windows, but the hardware is a serial port.
2. Plug the EX into the car, then into the Mac. USB-C Macs need a USB-A adapter or hub.
3. `ls /dev/cu.*` should show a `usbserial` device.
4. Optional check, outside this app: `screen /dev/cu.usbserial-XXXX 115200`, then `ATZ` and `ATI`. You should see an adapter version string. Quit screen with `Ctrl-A` then `Ctrl-\`.
5. Point `adapter.port` at that device, or leave `auto` and let python-OBD scan. Run `OBD2APP_MODE=live uv run uvicorn obd2app.main:app`.

Bluetooth serial on macOS has open python-OBD reports and is not the path to use on a Mac. Prefer the EX. An MX+ is a later option for a Raspberry Pi. Do not buy an OBDLink CX for this app: it is Bluetooth Low Energy and has no serial port.

`adapter.fast: false` and `timeout_s: 30` are the python-OBD README settings for a flaky Bluetooth link.

The app never sends Mode 08, UDS, or a flash. The only write is Mode 04, and it stays off until you enable it and confirm.
