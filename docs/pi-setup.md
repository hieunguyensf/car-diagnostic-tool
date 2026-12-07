# Raspberry Pi (M5) — not built yet

The laptop app is the current target. A Pi in the car is the next phase. Do this when hardware is on the bench:

1. Run the same backend with `OBD2APP_MODE=sim` first, then `live` against an OBDLink MX+ or the EX on USB.
2. Bind `0.0.0.0` only with a non-empty `OBD2APP_TOKEN`. The process refuses to start otherwise.
3. Add a systemd unit (`Restart=on-failure`, user `obd2`, env file for the token).
4. Bluetooth on the Pi uses the same Vgate identities as the Mac. Classic SPP is `Android-Vlink` (PIN `1234`). BLE (`IOS-Vlink`) stays the experimental `bleak` path and does not use `rfcomm`.

   Classic SPP, after BlueZ is installed:

   ```text
   bluetoothctl
   power on
   agent on
   default-agent
   scan on
   pair <MAC of Android-Vlink>
   # enter PIN 1234 when asked
   trust <MAC>
   exit
   sudo rfcomm bind 0 <MAC> 1
   ls -l /dev/rfcomm0
   ```

   Then `adapter.transport: bluetooth`, `adapter.bluetooth.kind: spp`, `adapter.port: /dev/rfcomm0`. The app already turns `fast` off and lengthens the first ATZ when the transport is bluetooth. `rfcomm` releases with `sudo rfcomm release 0`. A systemd unit can run the bind before the app if the MAC is known. USB still works: skip `rfcomm` and use the ttyUSB device.
5. Serve the already-built UI from this process. Do not call a CDN. Index the manual on the laptop and copy `var/` if the Pi should not re-index a 1,000-page PDF.
6. Keep SQLite in WAL mode (already set) and take a `.backup` before power loss. A supercap or ignition-switched supply is a hardware choice, not an app default.
7. Time: the Pi has no battery clock. Trip timestamps use the host clock. A browser "set time" endpoint is still to build.

Nothing here flashes an ECU. The read-only rule does not change on the Pi.
