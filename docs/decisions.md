# Implementation notes

Choices made where SPEC.md left room, or where a stated tolerance does not match another stated rule.

1. **One pull request for M0–M4 and M4b.** The milestones share one process, one database, and one UI. They are separate commits on this branch. M5 (Raspberry Pi) is documented in `docs/pi-setup.md` and is not implemented.
2. **python-OBD stays a pip dependency** (`obd>=0.7.3,<0.8`). Only `src/obd2app/sources/pyobd_source.py` imports it. Project code is MIT.
3. **`socket://` works.** python-OBD 0.7.3 reaches `CAR_CONNECTED` against `fake_elm327`. Evidence is in `docs/socket-connect.md`. No pty fallback was required.
4. **Auto-baud probe.** With `baudrate: null`, python-OBD writes `\x7f\x7f` before `ATZ`. The wire allow-list includes that probe. It is not a vehicle command.
5. **Mode 06 discovery.** python-OBD queries `0600` while loading commands. The wire log allows it. Our own query API still rejects Mode 06, Mode 08, and unguarded Mode 04.
6. **`CLEAR_DTC` looks null.** python-OBD's decoder returns `None`, so `is_null()` is true even when the adapter answered. A non-empty message list is treated as acknowledgement.
7. **PID A6** is a custom read-only Mode 01 command, probed with `force=True` only inside `pyobd_source.py`, because 0.7.3 has no built-in command for it. The simulator does not answer it.
8. **3 s speed samples vs ±3%.** Default `max_hold_s` is 2, so a 3 s period is a short gap and only 2 s are integrated. On `city_loop` that under-reads by about a third. Trapezoid integration stays inside 3% when the hold window covers the period. Recorded in `tests/unit/test_odometer_fuel.py`.
9. **Simulated latency is reported, not slept,** unless `OBD2APP_SIM_SLEEP=1`. Tests stay deterministic. The scheduler still uses the reported RTT when it rebalances.
10. **OBDex data** is the trimmed gzip in `data/dtc_generic.min.json.gz` (CC0), built by `scripts/build_dtc_data.py`. P0420's title is the dataset's English title.
11. **No invented intervals, pressures, or torque values.** Maintenance intervals ship null. The fixture manual's "250 N-m" line is labeled fictional and exists only so search tests have a page to find.
12. **Semantic manual search (S2) is not built.** The flag stays off.
13. **Dashboard charts** are inline SVG sparklines. uPlot was not added; the phone page stays one small bundle with no extra chart runtime.
14. **Default vehicle and simulator** are the 2024 Maverick 2.5L hybrid (`ford_maverick_2024_hybrid`). `obd2_1996_slow` and `modern_can` remain selectable. Playwright uses the hybrid class. The EcoBoost profile is secondary (`OBD2APP_VARIANT=ecoboost`, class `ford_maverick_2024_ecoboost`).
15. **Vgate iCar Pro 2S Bluetooth.** Classic SPP (`Android-Vlink`, PIN 1234) is a serial port after the OS pairs it. On macOS the app prefers `/dev/cu.*` because `/dev/tty.*` waits for carrier. BLE (`IOS-Vlink`) is experimental: optional `bleak`, GATT UUIDs discovered at connect (or pasted from `python -m obd2app.ble_dump`), bridged to `socket://` so python-OBD is unchanged. No vendor UUID is hardcoded. Bluetooth connect uses `start_low_power` and a longer first ATZ timeout because the 2S sleeps when idle, including while a hybrid sits with the engine off. A dropped link closes and opens again with exponential backoff.
