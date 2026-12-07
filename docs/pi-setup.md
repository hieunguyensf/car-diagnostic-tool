# Raspberry Pi (M5) — not built yet

The laptop app is the current target. A Pi in the car is the next phase. Do this when hardware is on the bench:

1. Run the same backend with `OBD2APP_MODE=sim` first, then `live` against an OBDLink MX+ or the EX on USB.
2. Bind `0.0.0.0` only with a non-empty `OBD2APP_TOKEN`. The process refuses to start otherwise.
3. Add a systemd unit (`Restart=on-failure`, user `obd2`, env file for the token).
4. Pair a Bluetooth adapter with `bluetoothctl` (pair, trust) and `rfcomm bind`, or stay on USB. Set `adapter.fast: false` and `timeout_s: 30` if the link is flaky.
5. Serve the already-built UI from this process. Do not call a CDN. Index the manual on the laptop and copy `var/` if the Pi should not re-index a 1,000-page PDF.
6. Keep SQLite in WAL mode (already set) and take a `.backup` before power loss. A supercap or ignition-switched supply is a hardware choice, not an app default.
7. Time: the Pi has no battery clock. Trip timestamps use the host clock. A browser "set time" endpoint is still to build.

Nothing here flashes an ECU. The read-only rule does not change on the Pi.
