# AGENTS.md — instructions for the Cursor coding agent

You are building **obd2-garage**: a local OBD2 diagnostics + dashboard web app (Python/FastAPI backend, React/Vite frontend, SQLite). The complete requirements are in **`SPEC.md`** (treat it as the source of truth; when this file and SPEC.md disagree, SPEC.md wins, and open a PR note about the conflict). Build **milestone by milestone** (SPEC §18): M0 → M1 → M2 → M3 → M4 (+M4b) → M5.

## Ground rules
1. **Read-only toward the car.** The only write is OBD Mode 04 (clear DTCs), only via the guarded service (SPEC §16). Never add Mode 08, UDS, manufacturer-specific services, tuning/flashing/actuator tests, or raw hex/AT passthrough. Only `src/obd2app/sources/pyobd_source.py` may `import obd`. python-OBD marks `CLEAR_DTC` as always supported — our allow-list is the only guard; keep its tests green.
2. **No car needed.** Develop and test against `SimSource`, `ReplaySource` and `fake_elm327` (SPEC §10). Every feature ships with tests that run in CI against these. Run `OBD2APP_MODE=sim` for manual checks.
3. **Don't invent facts.** No made-up maintenance intervals, torque values, tire pressures, DTC text, or thresholds. Unknown → config value or `null` + UI prompt. Heuristic numbers must be tagged `[HEURISTIC]` in docs and configurable. Verify library APIs against the pinned version's docs/source before using them (python-OBD is pre-1.0; pin `obd>=0.7.3,<0.8`).
4. **Licenses:** our code is MIT. python-OBD is GPL-2.0-only → pip dependency only, never vendored. Do **not** use PyMuPDF/`fitz` (AGPL). Do **not** make ELM327-emulator (CC-BY-NC-SA) a dependency. DTC text comes from OBDex (CC0) via `scripts/build_dtc_data.py`. Never commit a service manual, VIN, or personal data.
5. **Units & time:** internal SI/metric; convert only at the UI edge (`units.py`). `time.monotonic()` for dt; inject a `Clock` into services so tests use a virtual clock (no real `sleep` in tests).
6. **Honest numbers:** every estimate shows method, confidence and error sources (SPEC §13). Null OBD responses are `ok=False`, never `0`.

## Workflow per milestone
1. Re-read the milestone in SPEC §18 and the feature AC in SPEC §12 that it covers. List tasks; implement in small commits.
2. Write tests first for formulas/decoders using the worked examples in SPEC §13 and §17.3 (verbatim vectors).
3. Implement. Keep modules as laid out in SPEC §6; don't create parallel structures.
4. Run, in this order, and fix before moving on:
   ```bash
   uv run ruff check . && uv run ruff format --check .
   uv run mypy --strict src/obd2app
   uv run pytest -q                      # unit + integration + wire + safety, all against the simulator
   (cd web && npm run lint && npm run typecheck && npm test -- --run && npm run build)
   (cd web && npx playwright test)       # from M1 on
   ```
5. Update docs touched by the change (`README.md`, `docs/*`, `SPEC.md` tags such as `[UNVERIFIED]` → verified, with evidence).
6. Open a PR per milestone (or per feature) using the PR template; include a 5-line demo script and the exit-criteria checklist from SPEC §18.

## Definition of done (every PR)
- CI green (backend ubuntu+macOS, frontend, e2e, hygiene).
- Acceptance criteria for the touched features pass (cite the AC numbers in the PR).
- No new `Any`/`type: ignore` without a comment explaining why.
- Safety tests untouched or strengthened (`tests/safety/`).
- No secrets, PDFs, `var/`, or real captures with VINs committed.

## Quick map
| Need | Where |
|---|---|
| Adapter/vehicle abstraction | `src/obd2app/sources/base.py`, `pyobd_source.py`, `sim_source.py`, `replay_source.py`, `fake_elm327.py` |
| Allow-list / safety | `src/obd2app/sources/allowlist.py`, `services/dtc.py`, `tests/safety/` |
| Polling | `src/obd2app/core/scheduler.py` (SPEC §9.3) |
| Odometer / fuel formulas | `services/odometer.py`, `services/fuel.py` (SPEC §13) |
| Manual search | `services/manual/*` (SPEC §12.7) |
| API contracts | `src/obd2app/api/*`, OpenAPI at `/api/openapi.json` (SPEC §11) |
| Config examples | `config/config.example.yaml`, `config/vehicle.example.yaml` (SPEC §7) |
| Capture format | SPEC §10.3, `docs/capture-format.md` |

## When blocked
- Missing info about the user's vehicle, adapter, manual or jurisdiction: use the placeholders in `vehicle.example.yaml`, build against the simulator, and add the question to `docs/open-questions.md` (seeded from SPEC §21). Do not guess.
- A SPEC item turns out to be wrong or infeasible (e.g., python-OBD can't connect to `socket://` as assumed): implement the documented fallback if one exists, otherwise stop and write the finding at the top of the PR with evidence.
- Anything that would send a new kind of command to the car: **stop**; that requires an explicit SPEC change approved by the owner.

## First 10 steps for M0 (concrete)
1. `uv init` package `obd2app` (src layout), add deps: `obd>=0.7.3,<0.8`, `fastapi`, `uvicorn[standard]`, `pydantic>=2`, `pyyaml`, `pdfplumber`, `pypdf`, `pypdfium2`; dev: `pytest`, `pytest-asyncio`, `pytest-cov`, `httpx`, `hypothesis`, `ruff`, `mypy`, `types-PyYAML`.
2. Copy `repo-templates/*` (`.gitignore`, `LICENSE`, `.github/`, `.cursor/rules/`) into the repo root; create `NOTICE.md` (SPEC §19.2).
3. `settings.py` + pydantic models for `config.yaml` and `vehicle.yaml` (SPEC §7) with the validation rules.
4. `core/db.py`: migrations runner, `0001_init.sql` (SPEC §8), FTS5 availability check.
5. `sources/base.py` (protocol, `Sample`, `PidSpec`), `core/bus.py`, `units.py` (+ property tests).
6. `sources/sim_source.py` with vehicle classes + `idle_warmup`/`city_loop`/`highway` scenarios and `truth()`.
7. `core/capture.py` + `.obdcap` reader + `ReplaySource`; generate the first fixtures from the sim.
8. `sources/fake_elm327.py` + a smoke test proving `obd.OBD("socket://127.0.0.1:<port>")` reaches `CAR_CONNECTED` (record result in `docs/`).
9. `main.py` FastAPI app with `/api/health`, `/ws/live` streaming sim samples; `web/` Vite skeleton that lists live values.
10. CI workflow green; README quick-start works from a clean clone.
