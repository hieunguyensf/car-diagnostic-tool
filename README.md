# obd2-garage

Local OBD-II diagnostics and dashboard for 1996-and-newer vehicles: live gauges, estimated mileage and fuel economy, maintenance tracking, trouble codes with plain-English explanations, emissions readiness, and search over **your own** factory service manual. It runs with no car attached (built-in simulator and replayable captures).

**Safety:** the app is **read-only** toward the vehicle. The only write is clear trouble codes (OBD Mode 04). That action is off by default and asks you to confirm, because clearing codes also resets emissions readiness monitors. Do not use the app while driving. Hints are not diagnoses. Your factory manual is the source of truth.

## Quick start (simulator, no car)

```bash
git clone <repo-url> obd2-garage && cd obd2-garage
uv sync --all-extras --dev
cp config/config.example.yaml config/config.yaml
# Leave config/vehicle.yaml absent. The app then loads the 2024 Maverick hybrid.
# config/vehicle.example.yaml is the old generic 1996 placeholder.
(cd web && npm ci && npm run build)
OBD2APP_MODE=sim uv run uvicorn obd2app.main:app
```

Open http://127.0.0.1:8000 . The default vehicle is the 2024 Maverick 2.5L hybrid (`config/vehicles/ford-maverick-2024.yaml`) and the default simulator class is `ford_maverick_2024_hybrid`. `OBD2APP_VARIANT=ecoboost` selects the secondary 2.0L profile. Sourced specs and the engine-off economy behavior are in `docs/maverick-2024.md`. `OBD2APP_SIM_SCENARIO` can be `city_loop`, `highway`, `idle_warmup`, `dtc_p0420`, `readiness_incomplete`, `coolant_creep`, and the other names in `src/obd2app/sources/sim_source.py`.

Frontend dev server (API proxied to port 8000):

```bash
chmod +x scripts/dev.sh
./scripts/dev.sh
```

## With an OBDLink EX on a Mac

1. Install the [FTDI VCP driver](https://ftdichip.com/drivers/vcp-drivers/) for macOS. The EX is a USB serial port. OBDLink's own software list is Android and Windows; the hardware still appears as a COM port once the driver is in place. USB-C Macs need a USB-A adapter or hub.
2. Plug the adapter into the car, then the Mac. `ls /dev/cu.*` should show a `usbserial` device.
3. Optional check outside the app: `screen /dev/cu.usbserial-XXXX 115200`, type `ATZ`, expect an adapter banner. Quit with Ctrl-A then Ctrl-\\.
4. Set `adapter.port` in `config/config.yaml` to that device (or leave `auto`) and run:

```bash
OBD2APP_MODE=live uv run uvicorn obd2app.main:app
```

Hieu's adapter is a Vgate iCar Pro 2S. On a Mac, pair **Android-Vlink** (classic Bluetooth, PIN `1234`), then use the `/dev/cu.*` port it creates. `/dev/cu.*` is the call-out device and does not wait for carrier. `/dev/tty.*` is the dial-in twin and often hangs, so the port scan marks it as the one to avoid. Settings → Scan ports lists them, and so does `GET /api/connection/ports`. The **IOS-Vlink** BLE identity is experimental (`uv sync --extra ble`, then `python -m obd2app.ble_dump`). USB OBDLink EX setup is unchanged. Details, the sleep/wake behavior, and the Raspberry Pi `bluetoothctl` steps are in `docs/adapters.md` and `docs/pi-setup.md`.

## Tests

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy --strict src/obd2app
uv run pytest -q
(cd web && npm run lint && npm run typecheck && npm test -- --run && npm run build)
(cd web && npx playwright test)
```

CI runs the same checks on Ubuntu and macOS for the backend, plus the frontend and a Playwright smoke against the simulator.

## What is implemented

| Milestone | What you can do |
|---|---|
| M0 | Package, config, SQLite, simulator, capture/replay, fake ELM327, health and live WebSocket |
| M1 | Gauges, connection ladder, tiered polling, units, mode switch, session capture |
| M2 | Stored and pending codes (OBDex text), readiness vs the California BAR 2015 rule set, guarded clear |
| M3 | Odometer integration, MPG (fuel-rate, MAF, or speed-density), trips, maintenance, anomaly hints |
| M4 | PDF index, FTS search, torque tag, DTC-to-page links, page PNG |
| M4b | Off-road checklists and tire-pressure presets you type yourself |
| M5 | Not built. Next steps are in `docs/pi-setup.md` |

## Docs

- `SPEC.md` — full requirements
- `AGENTS.md` — how the implementation was sequenced
- `docs/decisions.md` — choices where the spec left room
- `docs/adapters.md`, `docs/capture-format.md`, `docs/manual-indexing.md`, `docs/socket-connect.md`, `docs/open-questions.md`

## Privacy

SQLite lives in `var/`. The service manual is never committed. Semantic search is off; turning it on would send manual text to whatever provider you configure, and that path is not built.

## Licensing

Project code: MIT (`LICENSE`). Third-party notices: `NOTICE.md`. python-OBD is GPL-2.0-only and is a pip dependency, not vendored. DTC text is from OBDex (CC0). Not affiliated with OBDLink, ScanTool.net, Toyota, or The Everyday Build.
