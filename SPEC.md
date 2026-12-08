# OBD2 Diagnostics + Dashboard App — Build Spec

| | |
|---|---|
| **Working name** | `obd2-garage` (rename freely; used as the Python package `obd2app` below) |
| **Owner** | Hieu Nguyen |
| **Spec version / date** | 1.0 — 2026-12-07 |
| **Audience** | A Cursor coding agent implementing this end to end, milestone by milestone (see `AGENTS.md`) |
| **Inspiration** | The Everyday Build, *"I asked AI to Modernize My Vintage Land Cruiser"* — https://www.youtube.com/watch?v=NKfzPgoUh2Q (transcript read in full; feature list in §1.3) |
| **Status of facts** | Library APIs, adapter facts, formulas and data licenses in this doc were checked against the sources listed in **Appendix A** on 2026-12-07. Anything *not* verified is tagged **`[UNVERIFIED]`** or **`[HEURISTIC]`** and must be validated on a real vehicle or by the agent before being relied on. Nothing in here should be "filled in from memory" — if a number is not in this spec, make it a config value, not a constant. |

> **How to read this:** §1–§6 are the "what and why". §7–§11 are contracts (config, DB, API) the agent must implement exactly. §12 is the feature list with acceptance criteria (AC). §18 is the order of work. §21 is what we still need from Hieu.

---

## Table of contents
1. Overview, goals, non-goals
2. User stories
3. Decisions and constraints (incl. licensing)
4. Architecture
5. Tech stack and reasons
6. Repository layout
7. Configuration (app config + vehicle profile)
8. Data model (SQLite DDL)
9. PID handling and polling strategy
10. Simulator, replay and capture
11. API (REST + WebSocket)
12. Features with acceptance criteria
13. Formulas (with units and sources)
14. UI screens and wireframes
15. Error handling
16. Safety rules (read-only)
17. Testing plan
18. Milestones
19. CI, licensing, repo hygiene
20. Hardware shopping list and what to verify
21. Open questions for Hieu
22. Risks
- Appendix A: Sources checked
- Appendix B: Standard PID cheat-sheet used by the app
- Appendix C: Copy-paste repo files (`.gitignore`, `LICENSE`, CI, Cursor rules) — also in `repo-templates/`

---

## 1. Overview, goals, non-goals

### 1.1 One-paragraph summary
A local web app that talks to a 1996-or-newer car through an ELM327-compatible OBD2 adapter (OBDLink EX USB recommended), shows live gauges for whatever the car actually supports, **estimates mileage** by integrating vehicle speed from a user-entered starting odometer, **estimates MPG**, tracks **maintenance** against that estimated mileage, reads and explains **trouble codes** and links each code into the user's own **factory service manual PDF** (locally indexed and searchable), checks **emissions readiness monitors**, keeps **off-road/recovery checklists**, flags **live-data anomalies**, and logs **trips**. It must be fully developable and testable with **no car attached** (simulator + replayable captured drives). Laptop first; Raspberry Pi in the car later (phase 2), viewed from a phone browser.

### 1.2 Goals
- G1. Vehicle-agnostic: any 1996+ OBD2 vehicle via a **vehicle profile**; nothing Land-Cruiser-specific in code.
- G2. Works on what the ECU supports, discovered at runtime (supported-PID query); never assumes a PID exists.
- G3. Honest numbers: every estimate (odometer, MPG) shows its method, confidence, and known error sources.
- G4. **Read-only** toward the vehicle, with exactly one guarded exception (Mode 04 clear codes). See §16.
- G5. Zero-car development: simulator, ELM327 protocol fake, replay of recorded sessions; CI runs everything against these.
- G6. Local-first and private: SQLite on disk, no cloud, no telemetry. Service manual stays on the user's machine.
- G7. Repo is clean enough to publish on GitHub (MIT for our code, third-party licenses respected — see §3.2).

### 1.3 Features taken from the video (traceability)
| Video feature | Spec section |
|---|---|
| Dashboard with RPM / coolant temp / vehicle speed gauges | F1 (§12.1) |
| Can't read the odometer → estimate by integrating speed from a user-entered mileage; accuracy depends on sample rate, dropouts, tire size | F3 (§12.3), §13.1–13.2 |
| MPG / driving time / distance like modern cars | F4 (§12.4), F9 trips, §13.3–13.5 |
| Maintenance tab tied to mileage (oil, differentials…), "what's due next" | F5 (§12.5) |
| Factory service manual (1000+ pages) as a local search engine: torque specs, procedures | F7 (§12.7) |
| Off-road dashboard: recovery gear, tools, spare parts, pre-trip inspection; tire-pressure / airing-down tracker | F8 (§12.8) |
| Diagnostics tab: read codes, explain, link to the exact manual section | F6 (§12.6) |
| Emissions readiness check before smog | F6b (§12.6) |
| Live data can reveal problems with no check-engine light → jump to relevant manual info | F10 anomaly hints (§12.10) |
| "Learning mode" before any miles are known; simulation mode before plugging in | F3, §10 |
| 3D Tesla-style vehicle model | **Optional stretch S1 — skip in v1** |
| Adapter/cable confusion, wrong cable | §20 hardware list |

### 1.4 Non-goals (v1)
- No ECU programming, tuning, flashing, actuator tests, or any manufacturer-specific (Mode 08 / UDS / `22`/`21`) commands. (§16)
- No mobile native app; no cloud sync; no accounts/multi-user.
- No bundled copyrighted manuals or manufacturer code databases.
- No claim of diagnosing faults: the app gives *hints and pointers*, the factory manual is the source of truth (the video's creator says the same).
- No promise that "ready" readiness status means the car will pass an inspection.
- 3D vehicle visualization (stretch S1).
- Direct phone-to-adapter connection (iOS Safari has no Web Bluetooth — see §3.1).

---

## 2. User stories
- US1. *As the owner*, I plug the adapter in, open the app, and see gauges for the PIDs my ECU supports within ~30 s of ignition-on, without configuring anything except the vehicle profile once.
- US2. I type in my current odometer once; later the app tells me my estimated odometer, and flags when that estimate may be off (gaps in data).
- US3. I see MPG for the current trip and lifetime, and can correct it after filling the tank.
- US4. I log "changed front diff oil at 182,340 mi" and the app tells me what is due and overdue as the estimated odometer grows.
- US5. I press "Read codes", see each code in plain English, and one click opens the matching pages of my service manual PDF.
- US6. Before an inspection I open "Readiness" and see which monitors are incomplete, whether the MIL is on, and how many warm-ups/miles since codes were cleared.
- US7. I can search my manual for "torque rear axle shaft" and get page-referenced snippets and open the page.
- US8. Before a trail run I tick through a recovery/tool/spares checklist and record my tire pressures.
- US9. The app warns me, with evidence, if coolant temperature is trending high compared to its normal.
- US10. I can record a real drive to a file, then replay it later (or hand it to the coding agent) to reproduce a bug.
- US11. Later, I leave the Pi in the car and look at the dashboard on my phone over the same Wi-Fi/hotspot.

---

## 3. Decisions and constraints

### 3.1 Baked-in decisions
| # | Decision | Reason |
|---|---|---|
| D1 | Vehicle unknown → **vehicle-agnostic**, all vehicle facts live in `vehicle.yaml` (§7.2) | Hieu hasn't picked/confirmed the vehicle |
| D2 | **1996+ US OBD2 only** | SAE J1962 connector + OBD2 required on light-duty vehicles from 1996 (Wikipedia OBD-II PIDs, Appendix A) |
| D3 | **Python backend owns the adapter connection**; browser is a pure client | iOS Safari has no Web Bluetooth (caniuse, Appendix A: Safari 3.1–27.x and iOS Safari "Not supported"; only a third-party extension polyfill). Also Web Bluetooth is BLE-only while python-OBD uses a serial port |
| D4 | Laptop first (the owner's laptop is a Mac), Pi later | Hieu's stated preference. **Mac implication:** prefer **USB** adapter (OBDLink EX) + FTDI VCP driver; Bluetooth serial on macOS with python-OBD has open, unresolved reports (python-OBD issue #248) — see §20 |
| D5 | `python-OBD` (`pip install obd`, v0.7.3 verified on PyPI 2026-12-07) is the *only* component that talks ELM327 | Mature, supports ELM327-compatible adapters, parses all standard Mode 01/02/03/04/07/09 responses |
| D6 | We run **our own poll scheduler** on top of the synchronous `obd.OBD.query()`, *not* `obd.Async` | `Async` loops over every watched command in a fixed list and sleeps `delay_cmds` after each full loop; there are no per-command rates (verified in `obd/asynchronous.py`). We need priority tiers (§9) |
| D7 | **SQLite** (WAL) for everything incl. FTS5 | Single file, zero-ops, FTS5 built into SQLite (sqlite.org/fts5) |
| D8 | FastAPI + WebSocket streaming; React + Vite + TypeScript SPA served by the backend | One process to run; same stack on Pi |
| D9 | Safety: no writes except Mode 04 (guarded). Enforced by an allow-list in code + tests (§16) | Hieu's rule |
| D10 | Service manual = user-supplied PDF, extracted + indexed locally | No copyrighted content bundled |
| D11 | Generic DTC text from the **OBDex** dataset (data **CC0-1.0**, code MIT) — *not* python-OBD's built-in DTC table | python-OBD is GPL-2.0-only; keep data provenance clean. OBDex states 9,533 generic SAE J2012 codes |
| D12 | Internal units are **SI/metric** (km, km/h, L, g/s, °C, kPa); convert only at the UI edge | Avoid unit bugs; PIDs are metric |

### 3.2 Licensing — read before choosing a repo license
- **python-OBD is `GPL-2.0-only`** (PyPI `license_expression: GPL-2.0-only`; docs say GNU GPL v2). Our code `import obd`s it.
- **Recommendation:** license *our* code **MIT**, list `obd` as a normal pip dependency (we do **not** vendor or copy its source), put the python-OBD usage behind one module (`sources/pyobd_source.py`) so it can be replaced, and add a `NOTICE`/README section stating third-party licenses. This is the common practice but **is not legal advice**; if Hieu ever *distributes bundles that include python-OBD* (Docker image, Pi SD-card image, PyInstaller binary), those artifacts must comply with GPL-2.0 (provide corresponding source). Hieu to decide: **MIT + dependency** (default) vs. publishing under **GPL-2.0-or-later** to remove any doubt. (Do **not** choose GPL-3.0-only for our code: it is not compatible with GPL-2.0-only dependencies.)
- **ELM327-emulator (Ircama)** is `CC-BY-NC-SA-4.0` (PyPI) — non-commercial + share-alike. **Do not make it a required dependency**; it may be used only manually by a developer (optional extra `dev-emulator`, never imported by our package, never in CI). Our own `fake_elm327.py` (§10.4) is the CI path.
- **PyMuPDF** is AGPL-3.0 (or commercial). **Do not use it.** Use `pdfplumber` (MIT) and/or `pypdf` (BSD-3-Clause); `pypdfium2` (BSD-3/Apache-2.0 per PyPI; re-check at install) for page-to-PNG rendering.
- **OBDex DTC data** is CC0-1.0 — free to vendor; still credit it in README. Its raw file is ~31 MB, so we ship a **trimmed** derivative (§12.6) built by a script, not the raw file.
- No code or text is copied from the video, the creator's app, or any service manual.

---

## 4. Architecture

### 4.1 Component diagram
```mermaid
flowchart LR
  subgraph Car
    ECU[ECU / OBD2 port]
  end
  ECU <--> AD[OBDLink adapter<br/>USB or Bluetooth]
  subgraph Host["Host: laptop now, Raspberry Pi later"]
    direction TB
    SER[(serial port<br/>or socket://)]
    subgraph Backend["Python backend (FastAPI process)"]
      direction TB
      SRC["ObdSource interface<br/>PyObdSource | SimSource | ReplaySource"]
      POLL["Poll scheduler thread<br/>(tiered rates, one owner of the port)"]
      BUS[In-process event bus]
      SVC["Services: odometer · fuel/MPG · trips · maintenance ·<br/>DTC/readiness · anomalies · capture · manual index"]
      DB[(SQLite WAL<br/>+ FTS5)]
      API["REST + WebSocket<br/>(FastAPI/uvicorn)"]
      STATIC[Static SPA files]
    end
    PDF[/"User service manual PDF<br/>local file, never uploaded"/]
  end
  AD <--> SER
  SER <--> SRC
  SRC --> POLL --> BUS --> SVC
  SVC <--> DB
  BUS --> API
  SVC --> API
  PDF --> SVC
  API <-->|"HTTP + WS"| UI["Browser SPA (React)<br/>laptop or phone"]
  STATIC --> UI
  subgraph Dev["No-car development"]
    SIM[SimSource: synthetic scenarios]
    REP[ReplaySource: .obdcap files]
    FAKE[fake_elm327 TCP server<br/>speaks ELM327 to python-OBD]
  end
  SIM -.-> SRC
  REP -.-> SRC
  FAKE -.->|"socket://127.0.0.1:35000"| SER
```

### 4.2 Threading and data flow (must be implemented as described)
1. **One OBD thread** owns the adapter. All traffic (periodic polls, "read DTCs", "clear DTCs", readiness reads) goes through a **priority command queue** consumed by this thread, so two requests are never in flight at once (ELM327 is strictly request/response).
2. The OBD thread produces `Sample` objects (§9.1) and pushes them to a thread-safe queue; a small bridge forwards them into the asyncio loop with `loop.call_soon_threadsafe`.
3. The **event bus** (asyncio) fans out to: (a) WebSocket clients, (b) services (odometer, fuel, trips, anomalies), (c) the DB writer.
4. **DB writer**: a single background thread batching inserts (flush every 1 s or 500 rows). API handlers read via short-lived read connections (WAL allows concurrent readers).
5. Time: use `time.monotonic()` for all `dt` math, `time.time()` only for stored timestamps. Never integrate with wall-clock deltas (clock can jump on a Pi without RTC — §15).
6. Backpressure: if the browser is slow, WebSocket sender drops *old* `sample` batches (keep latest per key); never block the OBD thread.

### 4.3 Source abstraction
```python
# src/obd2app/sources/base.py
from typing import Protocol, Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class PidSpec:
    key: str  # stable key, e.g. "RPM" (python-OBD command name)
    mode: int  # 1
    pid: int | None  # 0x0C
    name: str  # "Engine RPM"
    unit: str | None  # "rpm"
    min: float | None
    max: float | None


@dataclass(frozen=True)
class Sample:
    t_mono: float  # monotonic seconds at response receipt
    t_wall: float  # epoch seconds
    key: str
    value: float | str | bool | None  # None => null response
    unit: str | None
    latency_ms: float
    ok: bool  # False => null/timeout/unparsed


class ObdSource(Protocol):
    def connect(self) -> "ConnectionInfo": ...
    def close(self) -> None: ...
    def status(self) -> str: ...  # NOT_CONNECTED|ELM_CONNECTED|OBD_CONNECTED|CAR_CONNECTED
    def supported(self) -> list[PidSpec]: ...  # discovered, not assumed
    def query(self, key: str) -> Sample: ...  # one Mode 01 PID (or adapter value ELM_VOLTAGE)
    def read_status(self) -> "StatusSnapshot": ...  # Mode 01 PID 01 (+41 if supported)
    def read_dtcs(
        self, kind: str
    ) -> list["DtcRaw"]: ...  # kind: "stored" (Mode 03) | "pending" (Mode 07)
    def read_freeze_frame(self) -> dict[str, float]: ...  # Mode 02, optional
    def read_vin(self) -> str | None: ...  # Mode 09, optional
    def clear_dtcs(self) -> None: ...  # Mode 04 — only callable via guarded service (§16)
```
`PyObdSource` wraps `obd.OBD(...)`; `SimSource` and `ReplaySource` implement the same protocol; `fake_elm327` is not a source — it is a TCP server that lets the *real* `PyObdSource` run against a fake adapter in tests.

---

## 5. Tech stack and reasons
Versions are the latest at spec time (PyPI/npm queried 2026-12-07); lock with `uv.lock` / `package-lock.json` and let Dependabot bump.

| Layer | Choice | Version at spec time | Why |
|---|---|---|---|
| Language | Python | 3.11+ (3.12 recommended) | FastAPI 0.165 requires ≥3.11; `obd` 0.7.3 requires ≥3.9 |
| OBD library | `obd` (python-OBD) | 0.7.3 (pins `pyserial==3.*`, `pint==0.24.*`) | Only maintained pure-Python ELM327 lib with Mode 01–09 decoders; GPL-2.0-only (§3.2). **Do not add a separate `pint` pin** — it conflicts with `obd`'s pin |
| Web framework | FastAPI + `uvicorn[standard]` | 0.165.x / 0.56.x | Async, typed, built-in WebSocket support (fastapi.tiangolo.com/advanced/websockets) |
| Models/validation | Pydantic v2 | 2.14.x | Config + API schemas |
| DB | `sqlite3` stdlib, WAL, numbered `.sql` migrations (tiny custom runner) | SQLite ≥3.35 w/ FTS5 | No ORM needed; FTS5 virtual tables for manual search. *Startup check:* `PRAGMA compile_options` must include `ENABLE_FTS5`, else fail with a clear message |
| PDF text | `pdfplumber` (MIT; builds on pdfminer.six) and/or `pypdf` (BSD-3) | 0.11.x / 7.x | Permissive licenses (PyMuPDF is AGPL — banned) |
| PDF page images | `pypdfium2` | 5.x | Render a page (diagram) to PNG for the UI; fallback to browser PDF viewer `#page=N` |
| OCR (optional) | `ocrmypdf` (MPL-2.0) + Tesseract, **external CLI, optional** | 17.x | Many scanned manuals have no text layer; detect and instruct the user |
| Frontend | React + Vite + TypeScript | React 19.x, Vite 8.x, TS (latest stable) | Fast dev loop; static build served by FastAPI |
| Charts | `uPlot` (MIT) for time series; custom SVG for gauges | — | Light enough for a Pi-served phone page |
| State | Zustand | — | Tiny |
| Tests (py) | `pytest`, `pytest-asyncio`, `httpx`, `hypothesis` (for formula/decoder properties) | pytest 9.x | |
| Tests (web) | Vitest + Testing Library; Playwright smoke (M1+) | vitest 5.x | |
| Lint/format | `ruff` (lint+format), `mypy --strict` on `obd2app`; `eslint` + `prettier`, `tsc --noEmit` | ruff 0.17.x, mypy 2.x | |
| Packaging | `uv` + `pyproject.toml` (hatchling backend); `npm` for web | — | Reproducible installs, fast CI |
| Process on Pi | `systemd` unit | — | M5 |

**Not chosen, on purpose:** Electron (heavy, no phone view), Flask (no native async WS), InfluxDB/Postgres (overkill), cloud LLM as a hard dependency (privacy; optional only), `obd.Async` (D6).

---

## 6. Repository layout
```
obd2-garage/
├── README.md
├── AGENTS.md                      # instructions for the Cursor agent (this spec's sibling)
├── SPEC.md                        # this document (kept in repo as docs/SPEC.md if preferred)
├── LICENSE                        # MIT (our code)
├── NOTICE.md                      # third-party licenses & data attribution (python-OBD GPL-2.0, OBDex CC0, ...)
├── .gitignore
├── .editorconfig
├── .cursor/rules/
│   ├── 00-safety-readonly.mdc     # always-apply
│   ├── 10-python-style.mdc
│   ├── 20-testing-simulator.mdc
│   └── 30-frontend.mdc
├── .github/
│   ├── workflows/ci.yml
│   ├── dependabot.yml
│   └── pull_request_template.md
├── pyproject.toml
├── uv.lock
├── config/
│   ├── config.example.yaml        # app config (§7.1)
│   └── vehicle.example.yaml       # vehicle profile (§7.2)
├── data/
│   ├── dtc_generic.min.json       # trimmed OBDex derivative (CC0) — produced by scripts/build_dtc_data.py
│   ├── dtc_generic.NOTICE.txt
│   ├── pid_catalog.yaml           # our metadata for PIDs: label, unit, gauge ranges, tier (Appendix B)
│   ├── maintenance_templates.yaml # item names only; intervals null
│   └── checklists/
│       ├── recovery_gear.yaml
│       ├── tools.yaml
│       ├── spares.yaml
│       └── pretrip_inspection.yaml
├── fixtures/
│   ├── captures/                  # small .obdcap files (synthetic or recorded), CI uses these
│   │   ├── sim_idle_warmup.obdcap
│   │   ├── sim_city_loop.obdcap
│   │   └── sim_coolant_creep.obdcap
│   ├── manuals/                   # ONLY synthetic/public-domain PDFs generated by scripts (no real manuals)
│   │   └── fake_manual.pdf
│   └── elm327_scripts/            # request→response tables for fake_elm327
├── scripts/
│   ├── build_dtc_data.py          # downloads OBDex generic.min.json, trims, writes data/dtc_generic.min.json
│   ├── make_fake_manual.py        # generates fixtures/manuals/fake_manual.pdf (reportlab or fpdf2)
│   ├── capture_to_csv.py
│   └── dev.sh                     # run backend (sim) + vite dev server
├── src/obd2app/
│   ├── __init__.py
│   ├── main.py                    # FastAPI app factory, lifespan, static mount
│   ├── settings.py                # load/validate config.yaml + env (pydantic-settings or manual)
│   ├── units.py                   # conversions (km↔mi, L↔gal, °C↔°F, kPa↔psi)
│   ├── sources/
│   │   ├── base.py                # ObdSource, Sample, PidSpec, errors
│   │   ├── pyobd_source.py        # the ONLY module importing `obd`
│   │   ├── sim_source.py          # synthetic vehicle + scenarios
│   │   ├── replay_source.py       # .obdcap playback
│   │   ├── allowlist.py           # command allow-list (§16)
│   │   └── fake_elm327.py        # TCP ELM327 emulator for tests (§10.4)
│   ├── core/
│   │   ├── scheduler.py           # tiered poll scheduler (§9.3)
│   │   ├── connection.py          # connect/reconnect state machine (§15)
│   │   ├── bus.py                 # event bus
│   │   ├── capture.py             # record to .obdcap
│   │   └── db.py                  # connection mgmt, migrations, writer thread
│   ├── services/
│   │   ├── odometer.py            # §13.1
│   │   ├── fuel.py                # §13.3–13.5
│   │   ├── trips.py
│   │   ├── maintenance.py
│   │   ├── dtc.py                 # decode, describe, clear guard
│   │   ├── readiness.py
│   │   ├── anomalies.py
│   │   ├── checklists.py
│   │   ├── tires.py
│   │   └── manual/
│   │       ├── extract.py         # PDF → pages
│   │       ├── chunk.py
│   │       ├── index.py           # FTS5 writes
│   │       ├── search.py          # queries, snippets, torque finder
│   │       ├── dtc_links.py       # DTC → chunks
│   │       └── semantic.py        # OPTIONAL embeddings (feature flag)
│   ├── api/
│   │   ├── routes_*.py
│   │   ├── ws.py
│   │   └── schemas.py
│   ├── migrations/
│   │   ├── 0001_init.sql
│   │   └── ...
│   └── web/                       # built SPA copied here by `npm run build` (gitignored)
├── web/                           # React + Vite source
│   ├── package.json
│   ├── vite.config.ts
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── api/ (client.ts, ws.ts, types.ts — types generated from OpenAPI)
│       ├── store/
│       ├── components/ (Gauge.tsx, Sparkline.tsx, StatusPill.tsx, ...)
│       └── pages/ (Dashboard, Trips, Maintenance, Diagnostics, Manual, Offroad, Settings, Replay)
├── tests/
│   ├── unit/
│   ├── integration/               # backend against SimSource + fake_elm327 + PyObdSource
│   └── e2e/                       # playwright smoke
└── docs/
    ├── adapters.md  hardware.md  pi-setup.md  manual-indexing.md  capture-format.md
```

---

## 7. Configuration

### 7.1 App config — `config/config.yaml` (copy from `config.example.yaml`)
```yaml
# ---- connection ----
adapter:
  mode: live            # live | sim | replay   (override: OBD2APP_MODE)
  port: auto            # auto | "/dev/cu.usbserial-XXXX" | "COM4" | "/dev/rfcomm0" | "socket://192.168.0.10:35000"
  baudrate: null        # null = let python-OBD auto-select (typical: 9600/38400/115200/...)
  protocol: null        # null = auto; or "3".."A" (python-OBD protocol id, see §9.5)
  fast: true            # python-OBD `fast`; set false for flaky Bluetooth (python-OBD README: fast=False, timeout=30)
  timeout_s: 0.1        # python-OBD `timeout`; raise to 30 for Bluetooth per README
  check_voltage: true   # set false if adapter/port can't report voltage
  reconnect:
    initial_delay_s: 1
    max_delay_s: 30
sim:
  scenario: city_loop   # see §10.2
  vehicle_class: obd2_1996_slow   # obd2_1996_slow | modern_can
  speed_factor: 1.0     # 2.0 = run twice as fast (tests)
replay:
  file: fixtures/captures/sim_city_loop.obdcap
  speed_factor: 1.0
  loop: true

# ---- server ----
server:
  host: 127.0.0.1       # use 0.0.0.0 only with a token (Pi phase)
  port: 8000
  auth_token_env: OBD2APP_TOKEN   # required (non-empty) when host != 127.0.0.1
  cors_origins: ["http://localhost:5173"]   # dev only

storage:
  data_dir: ./var       # sqlite db, uploaded manuals, captures
  keep_raw_samples_days: 30   # samples older than this are downsampled to 1/10 s then deleted after 365 d

# ---- polling (see §9.3) ----
polling:
  max_utilization: 0.85       # fraction of adapter time budget the scheduler may use
  rtt_ewma_alpha: 0.2
  tiers:                      # default periods in seconds; scheduler stretches if budget exceeded
    A: 0.5     # SPEED, RPM  (A is never stretched beyond A_max_period_s)
    B: 2.0     # coolant, MAP/MAF, throttle, load, IAT, fuel trims, O2
    C: 10.0    # fuel level, voltage, ambient, baro, runtime
    D: 60.0    # STATUS (MIL/readiness), DTC count recheck
  A_max_period_s: 1.0         # keep SPEED ≥ 1 Hz so mileage stays accurate (§13.1)
  dashboard_only_visible: true   # poll tier B/C PIDs only if a client displays them or a service needs them

# ---- features ----
units: { distance: mi, speed: mph, volume: gal, temp: F, pressure: psi, economy: mpg }
odometer:
  max_hold_s: 2.0             # hold last speed this long across a missing sample
  gap_threshold_s: 5.0        # longer gaps are not integrated (§13.1)
  min_integrate_kph: 0.5
fuel:
  method: auto                # auto | fuel_rate_pid | maf | speed_density
  apply_fuel_trims: false     # EXPERIMENTAL (§13.3 note)
  volumetric_efficiency_pct: 80   # speed-density only; calibrate by fill-ups [HEURISTIC default]
  below_speed_show_rate_kph: 5    # below this show L/h (gal/h) instead of MPG
trips:
  start_when: { rpm_gt: 300 }     # engine running
  end_when:   { rpm_eq_0_for_s: 120, or_disconnect_for_s: 300 }
anomalies:
  enabled: true
  # thresholds are initial defaults, tune on real data [HEURISTIC]
  coolant: { baseline_window_trips: 10, over_baseline_c: 8, sustained_s: 120, rise_c_per_min: 1.5 }
  fuel_trim: { abs_pct: 10, sustained_s: 120 }
  voltage_running_low_v: 13.0
manual:
  semantic_search: false      # needs API key env var; off by default (§12.7)
safety:
  allow_clear_dtc: false      # must be true (or OBD2APP_ALLOW_CLEAR_DTC=1) to show/enable the Clear Codes button
  refuse_clear_if_moving: true
capture:
  auto_record_trips: false    # if true, every trip is also written to var/captures/*.obdcap
```

### 7.2 Vehicle profile — `config/vehicle.yaml`
All values are **inputs from the owner**; unknown values stay `null` and the UI prompts. The example below uses obviously placeholder data.
```yaml
vehicle:
  name: "My truck"                 # display label
  year: 1996                       # int ≥ 1996 (validation error otherwise)
  make: "EXAMPLE"
  model: "EXAMPLE"
  trim: null
  vin: null                        # auto-filled from Mode 09 PID 02 if the ECU supports it
  engine:
    description: "4.0L I6 example"
    displacement_l: 4.0            # needed for speed-density MAF estimate
    cylinders: 6
    cycle: four_stroke
    aspiration: naturally_aspirated   # naturally_aspirated | turbo | supercharged (speed-density is NOT valid for boosted engines without extra work)
  fuel:
    type: gasoline                 # gasoline | diesel | custom
    # gasoline preset (verified values): stoich AFR 14.7, density 6.17 lb/gal.
    # diesel/E85/custom: owner MUST supply both values; app shows a warning banner.
    afr_stoich: 14.7
    density_lb_per_gal: 6.17
    tank_gal: 23.0                   # example
  tires:
    stock:   { size: "265/70R16" }   # example; used for speed-correction ratio (§13.2)
    current: { size: "265/70R16" }
    pressure_unit: psi
  speed_correction:
    manual_factor: 1.0               # extra user calibration multiplier (§13.2)
  odometer:
    anchor_miles: null               # REQUIRED before mileage features activate
    anchor_date: null                # ISO date-time; defaults to "now" when first set
  thermal:
    coolant_warn_c: null             # optional hard limits from the manual; else learned baseline is used
    coolant_crit_c: null
  emissions:
    rule_set: ca_bar_2015            # ca_bar_2015 | custom | none  (§12.6b)
  service_manual:
    path: null                       # e.g. "~/Documents/manuals/fsm.pdf" (never committed)
    title: null
  maintenance:                       # intervals: null until copied from the owner's manual
    - { name: "Engine oil & filter",     interval_miles: null, interval_months: null, category: engine }
    - { name: "Front differential oil",  interval_miles: null, interval_months: null, category: driveline }
    - { name: "Rear differential oil",   interval_miles: null, interval_months: null, category: driveline }
    - { name: "Transfer case oil",       interval_miles: null, interval_months: null, category: driveline }
    - { name: "Transmission fluid",      interval_miles: null, interval_months: null, category: driveline }
    - { name: "Coolant",                 interval_miles: null, interval_months: null, category: cooling }
    - { name: "Brake fluid",             interval_miles: null, interval_months: null, category: brakes }
    - { name: "Air filter",              interval_miles: null, interval_months: null, category: engine }
    - { name: "Fuel filter",             interval_miles: null, interval_months: null, category: fuel }
    - { name: "Spark plugs / ignition",  interval_miles: null, interval_months: null, category: engine }
    - { name: "Drive belt(s) & hoses",   interval_miles: null, interval_months: null, category: engine }
    - { name: "Tire rotation",           interval_miles: null, interval_months: null, category: tires }
    - { name: "Chassis / driveline grease", interval_miles: null, interval_months: null, category: driveline }
```
**Validation rules:** `year >= 1996`; `tires.*.size` must parse as `W/AR[R|ZR]D` (e.g. `265/70R16`) or `LT265/75R16` (strip leading `LT`/`P`); a maintenance item with both intervals `null` is "manual-only" (shown, never "due"); if `fuel.type != gasoline` and `afr_stoich`/`density_lb_per_gal` are not both set → config error.

> **No invented intervals.** Do not hard-code service intervals anywhere. The video's creator stresses intervals come from the factory manual. The Maintenance screen offers "Find in manual" (§12.5) to help the owner fill them in.

---

## 8. Data model (SQLite)
`PRAGMA journal_mode=WAL; PRAGMA foreign_keys=ON;` Migrations are numbered SQL files in `src/obd2app/migrations/`, applied in order and recorded in `schema_migrations`. All timestamps are **UTC epoch milliseconds (INTEGER)**; all physical values **SI/metric**.

```sql
-- 0001_init.sql
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_at INTEGER NOT NULL);

CREATE TABLE settings (key TEXT PRIMARY KEY, value_json TEXT NOT NULL);   -- UI-editable runtime settings

CREATE TABLE vehicles (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  profile_json TEXT NOT NULL,         -- validated copy of vehicle.yaml at last import
  vin TEXT,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);

-- Odometer: estimated = latest anchor + corrected distance since anchor (§13.1)
CREATE TABLE odometer_anchors (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  anchor_km REAL NOT NULL,            -- user-entered true odometer, stored in km
  anchor_ts INTEGER NOT NULL,         -- when that reading was true
  source TEXT NOT NULL CHECK (source IN ('initial','user_correction','calibration')),
  est_km_at_anchor REAL,              -- what the app had estimated at that moment (for error tracking)
  correction_factor REAL,             -- factor computed when this anchor was a calibration (NULL otherwise)
  note TEXT
);

CREATE TABLE trips (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  started_at INTEGER NOT NULL,
  ended_at INTEGER,
  status TEXT NOT NULL CHECK (status IN ('active','ended','aborted')),
  data_source TEXT NOT NULL CHECK (data_source IN ('live','sim','replay')),
  distance_km_raw REAL NOT NULL DEFAULT 0,        -- before correction factors
  distance_km REAL NOT NULL DEFAULT 0,            -- after tire/manual/calibration correction
  gap_s REAL NOT NULL DEFAULT 0,                  -- total non-integrated time
  gap_unaccounted_km REAL NOT NULL DEFAULT 0,     -- upper bound of distance possibly missed (§13.1)
  gap_count INTEGER NOT NULL DEFAULT 0,
  duration_s REAL NOT NULL DEFAULT 0,
  moving_s REAL NOT NULL DEFAULT 0,
  idle_s REAL NOT NULL DEFAULT 0,
  fuel_l REAL,                                    -- integrated estimate (NULL if no method available)
  fuel_method TEXT,                               -- fuel_rate_pid | maf | speed_density | none
  avg_speed_kph REAL, max_speed_kph REAL, max_rpm REAL, max_coolant_c REAL,
  capture_file TEXT,
  notes TEXT
);
CREATE INDEX idx_trips_vehicle_start ON trips(vehicle_id, started_at);

-- narrow 1-sample-per-row store (downsampled copy of live stream; ~1 Hz per key)
CREATE TABLE samples (
  trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  ts INTEGER NOT NULL,
  key TEXT NOT NULL,                  -- python-OBD command name e.g. 'COOLANT_TEMP'
  value REAL NOT NULL,
  PRIMARY KEY (trip_id, ts, key)
) WITHOUT ROWID;

CREATE TABLE fillups (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  ts INTEGER NOT NULL,
  volume_l REAL NOT NULL,
  full_tank INTEGER NOT NULL DEFAULT 1,
  odometer_km_est REAL, odometer_km_user REAL,
  price_total REAL, note TEXT
);

CREATE TABLE maintenance_items (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  name TEXT NOT NULL, category TEXT,
  interval_km REAL, interval_months INTEGER,   -- NULL = manual-only
  notes TEXT, manual_query TEXT,               -- saved FTS query for "Find in manual"
  manual_pinned_chunk_id INTEGER,
  active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE maintenance_events (
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL REFERENCES maintenance_items(id) ON DELETE CASCADE,
  performed_at INTEGER NOT NULL,
  odometer_km REAL,                  -- est. or user-typed at that time
  odometer_is_estimate INTEGER NOT NULL DEFAULT 1,
  cost REAL, parts TEXT, notes TEXT
);

CREATE TABLE dtc_events (
  id INTEGER PRIMARY KEY,
  vehicle_id INTEGER NOT NULL REFERENCES vehicles(id),
  ts INTEGER NOT NULL,
  code TEXT NOT NULL,                -- 'P0420'
  kind TEXT NOT NULL CHECK (kind IN ('stored','pending')),
  trip_id INTEGER REFERENCES trips(id),
  freeze_frame_json TEXT,
  first_seen INTEGER NOT NULL, last_seen INTEGER NOT NULL,
  cleared_at INTEGER                 -- set when a Mode 04 clear succeeded
);
CREATE TABLE clear_audit (            -- every Mode 04 attempt, success or not
  id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, vehicle_id INTEGER,
  dtcs_json TEXT NOT NULL, freeze_frame_json TEXT, readiness_json TEXT,
  confirmed_text TEXT NOT NULL, result TEXT NOT NULL, error TEXT
);

CREATE TABLE readiness_snapshots (
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL, ts INTEGER NOT NULL,
  mil INTEGER, dtc_count INTEGER, ignition_type TEXT,
  monitors_json TEXT NOT NULL,       -- {"CATALYST_MONITORING":{"available":true,"complete":false}, ...}
  warmups_since_clear INTEGER, km_since_clear REAL,
  verdict_json TEXT                  -- rule-set evaluation (§12.6b)
);

CREATE TABLE anomaly_events (
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL, trip_id INTEGER, ts INTEGER NOT NULL,
  rule_id TEXT NOT NULL, severity TEXT NOT NULL CHECK (severity IN ('info','watch','warn')),
  message TEXT NOT NULL, evidence_json TEXT NOT NULL, manual_query TEXT,
  acknowledged_at INTEGER
);

-- Service manual
CREATE TABLE manuals (
  id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL, title TEXT, file_path TEXT NOT NULL,
  sha256 TEXT NOT NULL, page_count INTEGER, text_pages INTEGER,   -- text_pages<page_count*0.5 => likely scanned
  status TEXT NOT NULL CHECK (status IN ('new','indexing','ready','needs_ocr','error')),
  error TEXT, indexed_at INTEGER
);
CREATE TABLE manual_pages (manual_id INTEGER NOT NULL REFERENCES manuals(id) ON DELETE CASCADE,
  page_no INTEGER NOT NULL, text TEXT NOT NULL, PRIMARY KEY (manual_id, page_no));
CREATE TABLE manual_chunks (
  id INTEGER PRIMARY KEY, manual_id INTEGER NOT NULL REFERENCES manuals(id) ON DELETE CASCADE,
  page_start INTEGER NOT NULL, page_end INTEGER NOT NULL,
  heading TEXT, text TEXT NOT NULL,
  has_torque INTEGER NOT NULL DEFAULT 0,            -- regex-tagged at index time (§12.7)
  dtc_codes TEXT                                    -- space-separated DTC strings found in the chunk, e.g. 'P0420 P0171'
);
CREATE VIRTUAL TABLE manual_fts USING fts5(
  heading, text, dtc_codes,
  content='manual_chunks', content_rowid='id',
  tokenize='porter unicode61 remove_diacritics 2'
);
-- keep FTS in sync with triggers (insert/update/delete) per sqlite.org/fts5 "external content tables"
CREATE TABLE dtc_manual_links (
  code TEXT NOT NULL, manual_id INTEGER NOT NULL, chunk_id INTEGER NOT NULL REFERENCES manual_chunks(id) ON DELETE CASCADE,
  score REAL NOT NULL, pinned INTEGER NOT NULL DEFAULT 0, source TEXT NOT NULL CHECK (source IN ('auto','user')),
  PRIMARY KEY (code, chunk_id)
);
CREATE TABLE manual_embeddings (chunk_id INTEGER PRIMARY KEY REFERENCES manual_chunks(id) ON DELETE CASCADE,
  model TEXT NOT NULL, dim INTEGER NOT NULL, vec BLOB NOT NULL);       -- OPTIONAL feature

-- Off-road
CREATE TABLE checklists (id INTEGER PRIMARY KEY, vehicle_id INTEGER, name TEXT NOT NULL, kind TEXT NOT NULL,  -- recovery|tools|spares|inspection|custom
  template_id TEXT, sort INTEGER DEFAULT 0);
CREATE TABLE checklist_items (id INTEGER PRIMARY KEY, checklist_id INTEGER NOT NULL REFERENCES checklists(id) ON DELETE CASCADE,
  label TEXT NOT NULL, detail TEXT, qty INTEGER, sort INTEGER DEFAULT 0, archived INTEGER DEFAULT 0);
CREATE TABLE checklist_runs (id INTEGER PRIMARY KEY, checklist_id INTEGER NOT NULL REFERENCES checklists(id), started_at INTEGER NOT NULL,
  completed_at INTEGER, note TEXT);
CREATE TABLE checklist_run_items (run_id INTEGER NOT NULL REFERENCES checklist_runs(id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL REFERENCES checklist_items(id), checked INTEGER NOT NULL DEFAULT 0, note TEXT, PRIMARY KEY (run_id,item_id));
CREATE TABLE tire_setups (id INTEGER PRIMARY KEY, vehicle_id INTEGER NOT NULL, label TEXT NOT NULL,   -- e.g. "Gravel", "Sand", "Highway"
  front_kpa REAL, rear_kpa REAL, tire_size TEXT, notes TEXT, updated_at INTEGER NOT NULL);
```
**Retention job** (daily, and at startup): downsample `samples` older than `keep_raw_samples_days` to 1 per 10 s per key, delete after 365 days; never delete `trips`, `fillups`, `maintenance_*`, `odometer_anchors`, `dtc_events`, `clear_audit`.

---

## 9. PID handling and polling strategy

### 9.1 Sample and key conventions
- **Key = python-OBD command name** (`RPM`, `SPEED`, `COOLANT_TEMP`, `MAF`, `INTAKE_PRESSURE`, `INTAKE_TEMP`, `THROTTLE_POS`, `ENGINE_LOAD`, `SHORT_FUEL_TRIM_1`, `LONG_FUEL_TRIM_1`, `O2_B1S1`, `FUEL_LEVEL`, `CONTROL_MODULE_VOLTAGE`, `ELM_VOLTAGE`, `FUEL_RATE`, ...). Names verified against the python-OBD command tables; note python-OBD spells ambient temp `AMBIANT_AIR_TEMP` (sic) and the Mode 01 PID 41 command `STATUS_DRIVE_CYCLE`.
- Values converted to canonical units at the edge in `pyobd_source.py` using Pint (`response.value.to("kph")` etc. — Pint quantities are what `obd` returns, per its docs): speed→km/h, temp→°C, pressure→kPa, MAF→g/s, fuel rate→L/h, time→s, distance→km, voltage→V, percent→%.
- A response with `response.is_null()` is a **null sample** (`ok=False`), never zero. Null-vs-zero matters for distance integration and anomalies.
- **MAF == 0 while RPM > 400 is treated as invalid** (HEM Data's 111-vehicle fleet study observed some MAF sensors intermittently reporting 0 g/s) — mark `ok=False`, `reason="maf_zero_glitch"`.

### 9.2 Supported-PID discovery
1. On connect, `PyObdSource` constructs `obd.OBD(...)`; python-OBD itself queries PID 00/20/40/60/80/A0/C0 support bitmaps (`PIDS_A`, `PIDS_B`, …) and fills `connection.supported_commands` (verified in `obd/obd.py: __load_commands`). Expose that set as `supported()` filtered to Mode 01 + our catalog. Keep a `raw_support` snapshot (the bitmaps) in the connection info for debugging/bug reports.
2. Merge with `data/pid_catalog.yaml` (label, canonical unit, gauge min/max/zones, default tier, "needed by" services). PIDs the ECU supports but our catalog doesn't know are listed in an "Other PIDs" drawer with python-OBD's description; their units are shown as returned.
3. Always attempt (they're not in the bitmap): `ELM_VOLTAGE` (AT command `AT RV`, adapter side), VIN (Mode 09 PID 02) once, Mode 01 PID 01 status.
4. **Do not trust support bitmaps blindly**: if a "supported" PID returns null 5 times in a row after a good one earlier, flag `degraded` and back off to tier D for that PID (some ECUs advertise but don't answer).
5. If the vehicle supports **neither** `SPEED` **nor** speed from any source → mileage features show "not available on this vehicle" (don't fake).

### 9.3 Scheduler (the core algorithm)
Inputs: set of *wanted* PIDs, each with `tier`, `period_s` (default from config), `required_by` (service ids). Wanted = (PIDs visible in any connected client's dashboard) ∪ (PIDs required by active services: SPEED→odometer/trips; RPM→trips; MAF|INTAKE_PRESSURE+INTAKE_TEMP+RPM→fuel; COOLANT_TEMP→anomalies; …).

State per PID: `next_due`, `period_s`, EWMA of `latency_ms`.

Loop (OBD thread):
```
while running:
    cmd = command_queue.get_nowait() or None          # DTC read / clear / on-demand ops: highest priority, run between polls
    if cmd: execute(cmd); continue
    pid = argmin(next_due) among wanted
    sleep until next_due(pid) if in future (but wake early on command_queue)
    s = source.query(pid); emit(s)
    update rtt EWMA (alpha=polling.rtt_ewma_alpha)
    pid.next_due = max(now, pid.next_due + pid.period_s)        # avoid burst catch-up
    every 2 s: rebalance()
```
`rebalance()`:
- `demand = Σ (rtt_ms[pid]/1000) / period_s[pid]` over wanted PIDs (fraction of adapter time needed).
- If `demand > max_utilization`: stretch periods of **tier D, then C, then B** (multiply by `demand/max_utilization`, up to 8×); tier A stretches only up to `A_max_period_s` (1.0 s default). If still over budget, drop PIDs from the bottom of a priority list and publish a `poll_degraded` event ("showing 6 of 9 gauges: adapter too slow") — the UI shows which PIDs are throttled. Never silently drop SPEED.
- If `demand < 0.6 × max_utilization` and periods are stretched, shrink them back toward defaults (hysteresis).
- Time budget awareness: `1 / mean_rtt` is the PID/s ceiling. **Design assumption `[UNVERIFIED]`: older ECUs on J1850/ISO 9141/KWP answer only a few PIDs per second (Hieu's estimate: ~3 PIDs/s); modern CAN is far faster.** The scheduler must therefore *measure*, never hard-code.

Example allocations (illustrative, produced by the algorithm, not hard-coded):
| Budget | Wanted | Result |
|---|---|---|
| ~3 PIDs/s (slow 90s ECU) | SPEED, RPM, ECT, MAP, IAT, TPS, FUEL_LEVEL, voltage | SPEED 1.0 s, RPM 1.0 s, ECT 4 s, MAP 2 s, TPS 4 s, IAT 8 s, FUEL_LEVEL 30 s, voltage 30 s |
| ~8 PIDs/s | + LOAD, STFT/LTFT, O2_B1S1 | SPEED 0.5 s, RPM 0.5 s, MAP 1 s, others 2–10 s |
| ≥20 PIDs/s (modern CAN) | everything wanted | tier defaults |
- **Multi-PID requests** (several PIDs in one Mode 01 request) are a CAN-only optimization; python-OBD does not expose them per its docs → out of scope v1; mention in docs/backlog.

### 9.4 Dashboard-only-visible optimization
Clients send `{"type":"subscribe","keys":[...]}`; the scheduler polls tier B/C PIDs only if subscribed or `required_by` a service. With no clients connected (e.g., Pi logging only) only service-required PIDs are polled → faster, more accurate odometer.

### 9.5 Connection and protocol detection
- Defaults: python-OBD auto-selects port (scans Bluetooth and USB serial), baudrate and protocol (`ATSP0` then `ATDPN`, verified in `obd/elm327.py`). Expose in UI: port list (`obd.scan_serial()`), manual port override, and (advanced) protocol override using python-OBD ids: `1` J1850 PWM, `2` J1850 VPW, `3` ISO 9141-2, `4` ISO 14230-4 KWP 5-baud, `5` KWP fast, `6`–`9` CAN 11/29-bit 500/250k, `A` J1939.
- `status()` semantics (python-OBD docs): `ELM_CONNECTED` = adapter responds but no OBD port power/vehicle; `OBD_CONNECTED` = port powered, ignition off (needs `check_voltage=True`); `CAR_CONNECTED` = talking to ECU. The UI shows these as a 4-step "connection ladder" with plain-English hints (§15).
- Init sequence python-OBD uses (for `fake_elm327` to implement): `ATZ`, `ATE0`, `ATH1`, `ATL0`, `AT RV` (if `check_voltage`), `ATSP0`/`ATTP<n>`, `ATDPN`, then Mode 01 PID `00`. Agent: re-read `obd/elm327.py` at the pinned version before coding the fake; do not rely on this list.
- Slow protocols: ISO 9141-2 / KWP 5-baud initialization is slow on some vehicles `[UNVERIFIED — measure]`. Connection attempt timeout must be configurable (default 30 s for first connect), with a UI progress state "Initializing ECU link… this can take a while on older cars".

---

## 10. Simulator, replay and capture

### 10.1 Layers (all implement `ObdSource` unless noted)
| Layer | Purpose | Used by |
|---|---|---|
| `SimSource` | Pure-Python synthetic vehicle with scenarios and fault injection; instant, deterministic with seed | unit/integration tests, `OBD2APP_MODE=sim` dev |
| `ReplaySource` | Plays back `.obdcap` files with original timing, dropouts, nulls | regression tests, bug repros, demos |
| `fake_elm327` (TCP server, not a source) | Emulates the ELM327 wire protocol so the **real** `PyObdSource`/python-OBD code path runs end-to-end via `socket://127.0.0.1:PORT` | CI integration test of connect/discovery/decode/DTC/clear |
| Ircama `ELM327-emulator` | Optional manual testing only (license CC-BY-NC-SA-4.0; **not** a dependency) | developer's laptop |

`obd.OBD(portstr="socket://host:port")` works because python-OBD opens the port with `serial.serial_for_url(...)` (verified in `obd/elm327.py`), and pyserial's URL handlers include `socket://`. **Agent must verify with a smoke test in M0** that python-OBD 0.7.3 connects to `fake_elm327` this way; if it does not, fall back to a pty-based fake (Linux/macOS) and document.

### 10.2 `SimSource` model
- **Vehicle classes** (`sim.vehicle_class`):
  - `obd2_1996_slow`: PIDs {00,01,03?,04,05,06,07,0B,0C,0D,0E?,0F,11,13/1D?,1C,1F?,20…} **without MAF (0x10)** → exercises speed-density fallback; per-query latency ~120–300 ms with jitter; status monitors: some unsupported; protocol name "ISO 9141-2".
  - `modern_can`: wide PID set incl. MAF, fuel rate (5E), oil temp (5C), control module voltage (42), baro (33), ambient (46); latency ~15–40 ms; protocol "ISO 15765-4 (CAN 11/500)".
  Exact PID sets live in `fixtures/sim_vehicles/*.yaml` so tests can assert discovery.
- **Scenarios** (`sim.scenario`): `idle_warmup` (cold start→thermostat open), `city_loop` (stop-and-go, 15 min compressed), `highway` (steady 100 km/h), `trail` (low speed, high load), `coolant_creep` (temp slowly rises 0.2 °C/min → anomaly test), `dtc_p0420`, `dtc_pending_p0171`, `readiness_incomplete`, `mil_on`, `adapter_dropout` (30 s no data then recover), `ecu_off` (ignition off), `maf_glitch` (intermittent 0 g/s).
- **Physics-lite:** speed profile from scenario → RPM = f(speed, gear schedule) → MAP/load/throttle from speed derivative → MAF from the same speed-density formula (so formulas can be round-trip tested within tolerance) → coolant first-order warm-up toward thermostat setpoint → fuel level decreasing by the *true* simulated fuel burn → fuel trims noise around 0.
- **Ground truth outputs** from the sim (`sim.truth()`): true distance, true fuel burned, so tests can assert estimator error bounds (§17).
- **Fault injection API** (`sim.inject(...)`): `drop(duration_s)`, `null_pid(key, count)`, `latency(ms)`, `disconnect()`, `set_dtcs([...])`, `set_monitors({...})`.
- Deterministic: seeded RNG (`seed=1234`); `speed_factor` lets tests run 15 simulated minutes in <2 s (use a **virtual clock** injected into scheduler/services; no real `sleep` in tests).

### 10.3 Capture format — `.obdcap` (JSON Lines, UTF-8, gzip optional `.obdcap.gz`)
Line 1 header:
```json
{"type":"header","format":"obdcap/1","created":"2026-12-07T15:04:05Z","app_version":"0.1.0",
 "source":"live|sim","adapter":{"port":"/dev/cu.usbserial-XXXX","elm_version":"STN2120 v5.x","protocol_name":"ISO 15765-4 (CAN 11/500)","protocol_id":"6","voltage_v":12.4},
 "vehicle":{"year":1996,"make":"EXAMPLE","model":"EXAMPLE","vin":null},
 "supported":[{"key":"RPM","mode":1,"pid":12,"unit":"rpm"}],"pii_scrubbed":true}
```
Subsequent lines (one JSON object each, `t` = seconds since capture start, monotonic):
```json
{"type":"sample","t":12.345,"key":"RPM","v":851.25,"u":"rpm","lat":41.2,"ok":true}
{"type":"sample","t":12.512,"key":"MAF","v":null,"u":"g/s","lat":300.0,"ok":false}
{"type":"event","t":30.0,"kind":"connection","state":"CAR_CONNECTED"}
{"type":"event","t":61.2,"kind":"dtc","stored":["P0420"],"pending":[]}
{"type":"event","t":61.9,"kind":"status","mil":true,"dtc_count":1,"monitors":{"CATALYST_MONITORING":{"available":true,"complete":false}}}
{"type":"event","t":120.0,"kind":"gap","dur":7.4}
```
- **PII/privacy:** VIN is stripped by default when exporting (`pii_scrubbed`); GPS is never recorded in v1.
- **Capture feature (F11):** UI button "Record session" / `POST /api/capture/start`; writes `var/captures/<ISO>-<vehicle>.obdcap.gz` streaming (flush ≥ every 2 s so a crash loses little). Trips can auto-record (`capture.auto_record_trips`). Download and "Replay" from UI (`mode: replay` is selectable at runtime without restart).
- **Replay semantics:** emit samples at recorded `t / speed_factor`, honoring `ok=false` rows and `gap` events; supports pause/seek; `supported` is taken from the header; services run exactly as in live mode but trips get `data_source='replay'` and are excluded from lifetime stats unless the user opts in.

### 10.4 `fake_elm327` (minimal ELM327 TCP emulator for CI)
- asyncio TCP server on `127.0.0.1:<port>`, ELM327 line protocol (`\r` terminated, `>` prompt, echo off after `ATE0`, headers on after `ATH1`).
- Implements: AT commands used by python-OBD init (above) + `ATI` (version string), `AT RV` (voltage), `ATDPN`; Mode 01 requests (`0100` support bitmaps, `0101`, `010C`, `010D`, `0105`, …) returning correctly encoded frames **for the CAN 11-bit format** (`7E8 04 41 0C xx xx`); Mode 03 / 07 DTC lists; Mode 04 (clear → empties lists, resets monitors); Mode 09 PID 02 (VIN, multi-frame is nice-to-have).
- Driven by the same `SimVehicle` model as `SimSource`, so values are consistent. Provide a `legacy_iso9141` response mode (no CAN framing) as stretch.
- Not a goal: full ELM327 fidelity. Goal: let CI exercise `PyObdSource` against a wire-level fake. Encode responses using the **inverse of the formulas in Appendix B** and assert round-trip.

---

## 11. API

Base path `/api`, JSON, UTC epoch ms timestamps, SI units in the API (UI converts). OpenAPI at `/api/openapi.json`; TypeScript types generated from it (`openapi-typescript`). Auth: if `server.host != 127.0.0.1`, require header `Authorization: Bearer <OBD2APP_TOKEN>` (WS: `?token=`). Error shape: `{"error":{"code":"string","message":"human text","detail":{}}}`.

### 11.1 REST
| Method & path | Purpose | Notes |
|---|---|---|
| `GET /api/health` | liveness + `{version, mode, db_ok, fts5_ok}` | no auth |
| `GET /api/connection` | current `{state, port, protocol_name, protocol_id, elm_version, voltage_v, supported_count, mode}` | |
| `POST /api/connection/connect` `{port?, protocol?}` / `POST /api/connection/disconnect` | | |
| `GET /api/connection/ports` | `obd.scan_serial()` results | |
| `PUT /api/mode` `{mode:"live|sim|replay", scenario?, file?}` | switch source at runtime | |
| `GET /api/pids` | supported PID list + catalog metadata + current tier/period/health | |
| `GET /api/live/latest` | latest value per key (for non-WS clients) | |
| `GET/PUT /api/vehicle` | vehicle profile (validated); PUT re-imports | |
| `GET /api/odometer` | `{est_km, anchor_km, anchor_ts, since_anchor_km, uncertainty_km, factor_total, factors:{tire,manual,calibration}, confidence:"high|medium|low", reasons:[...]}` | |
| `POST /api/odometer/anchor` `{km, ts?, source:"initial|user_correction|calibration"}` | calibration computes and stores factor (§13.2) | |
| `GET /api/trips?from&to&limit` / `GET /api/trips/{id}` / `GET /api/trips/{id}/series?keys=&step_s=` / `PATCH /api/trips/{id}` (notes) / `DELETE` | | CSV: `GET /api/trips/{id}/export.csv` |
| `GET /api/fuel/summary?range=` | MPG lifetime / last-N / trip, method, confidence, calibration factor | |
| `POST /api/fuel/fillups` `{ts, volume_l, full_tank, odometer_km_user?, price_total?}`, `GET`, `DELETE /{id}` | | |
| `GET /api/maintenance` | items with status `ok|due_soon|due|overdue|manual_only`, `next_due_km`, `next_due_date` | |
| `POST/PUT/DELETE /api/maintenance/items[/{id}]`, `POST /api/maintenance/items/{id}/events` | log service | |
| `GET /api/dtc` | cached last read + decoded descriptions + manual links | |
| `POST /api/dtc/read` | forces Mode 03 + 07 (+ Mode 02 freeze frame if supported) via command queue | |
| `POST /api/dtc/clear` | **guarded** — body in §16.2 | 403 unless `safety.allow_clear_dtc` |
| `GET /api/dtc/lookup/{code}` | description from dataset or "manufacturer-specific/unknown" + manual search results | |
| `GET /api/readiness` / `POST /api/readiness/refresh` | monitors, MIL, DTC count, warm-ups & distance since clear, rule-set verdict | |
| `GET /api/anomalies?active=true` / `POST /api/anomalies/{id}/ack` | | |
| `POST /api/manual` (multipart PDF upload, or `{path}` of a local file) | starts indexing job | |
| `GET /api/manual` / `GET /api/manual/{id}/status` | `{status, pages_done, page_count}` | |
| `GET /api/manual/{id}/search?q=&limit=&torque_only=` | ranked chunks `{chunk_id, page_start, page_end, heading, snippet_html, score}` | snippets via FTS5 `snippet()` |
| `GET /api/manual/{id}/page/{n}.png?scale=` | rendered page image (pypdfium2) | |
| `GET /api/manual/{id}/file` | the PDF (Range requests); UI opens with `#page=n` | |
| `PUT /api/dtc/{code}/manual-links` | pin/unpin chunks (user override) | |
| `POST /api/manual/{id}/ask` | OPTIONAL semantic Q&A (feature flag) | |
| `GET/POST/PUT/DELETE /api/checklists...`, `POST /api/checklists/{id}/runs`, `PUT /api/checklists/runs/{run}/items/{item}` | off-road | |
| `GET/PUT /api/tires/setups` | tire pressure presets | |
| `POST /api/capture/start` `{label?}` / `POST /api/capture/stop` / `GET /api/capture` / `GET /api/capture/{name}` (download) / `POST /api/replay/start` `{name|file, speed}` | | |
| `GET /api/settings` / `PUT /api/settings` | units etc. | |
| `GET /api/export/all.zip` | full DB backup (sqlite `.backup` snapshot + captures) | |

### 11.2 WebSocket — `GET /ws/live`
Server → client messages (all JSON with `"type"`):
```jsonc
{"type":"hello","protocol":1,"server_time":1765126800000,"mode":"live","vehicle_id":1}
{"type":"connection","state":"CAR_CONNECTED","port":"/dev/cu.usbserial-XXXX","protocol_name":"ISO 15765-4 (CAN 11/500)","voltage_v":12.6}
{"type":"pids","supported":[{"key":"RPM","name":"Engine RPM","unit":"rpm","min":0,"max":8000,"tier":"A","period_s":0.5,"health":"ok"}]}
{"type":"samples","t":1765126800123,"items":[{"k":"RPM","v":851.2},{"k":"SPEED","v":0.0},{"k":"COOLANT_TEMP","v":71.0}]}   // coalesced, ≤10 msgs/s; units canonical
{"type":"derived","t":1765126801000,"odometer_km_est":293102.4,"trip_km":3.21,"fuel_lph":1.9,"mpg_inst":null,"mpg_trip":19.8,"mpg_method":"speed_density","confidence":"medium"}  // 1 Hz
{"type":"event","kind":"dtc_new","codes":["P0420"]}
{"type":"event","kind":"anomaly","id":17,"rule":"coolant_trend_high","severity":"warn","message":"..."}
{"type":"event","kind":"maintenance_due","item_id":3,"status":"due"}
{"type":"event","kind":"trip_started","trip_id":55} / {"kind":"trip_ended","trip_id":55,"summary":{...}}
{"type":"event","kind":"poll_degraded","throttled":["IAT","TPS"],"reason":"adapter_rtt_high"}
{"type":"event","kind":"gap","dur_s":7.4}
{"type":"error","code":"adapter_lost","message":"..."}
```
Client → server: `{"type":"subscribe","keys":["RPM","SPEED"]}`, `{"type":"ping"}` (server replies `pong`), `{"type":"hello","protocol":1}`. Unknown messages are ignored with an `error` reply. **No command that writes to the vehicle exists on the WebSocket.**

---

## 12. Features with acceptance criteria
Notation: **AC** = acceptance criteria. All AC must be provable **without a car** using `SimSource`/`ReplaySource`/`fake_elm327` unless marked **[CAR]** (verified later on the real vehicle; see §17.4).

### 12.1 F1 — Live dashboard (RPM, coolant, speed, … whatever is supported)
**Behavior.** After connection, the UI builds gauges from `GET /api/pids` ∩ `data/pid_catalog.yaml`. Default layout: big RPM + SPEED dials, coolant temp, then a grid of the rest (load, throttle, MAP/MAF, IAT, fuel trims, O2, battery voltage, fuel level). Each tile: value+unit (user units), min/max since connect, tiny sparkline (last 60 s), and a staleness indicator (greys out and shows age if no fresh sample within 3× its period). Users can hide/reorder tiles (saved in `settings`).
**AC**
1. With `vehicle_class=obd2_1996_slow` (no MAF PID) the dashboard shows only supported gauges; no tile shows `0` for an unsupported PID; "Other PIDs" drawer lists extras.
2. With `modern_can`, ≥15 gauges render and update; WS `samples` coalesced ≤10 msg/s; UI main thread stays < 50% CPU in Playwright trace (smoke).
3. A null sample greys the tile ("no data") rather than showing 0; value returns when data resumes.
4. Unit switch (°C/°F, km/h/mph, kPa/psi) takes effect immediately without reconnect.
5. Staleness: stop the sim for 5 s → affected tiles show "stale 5 s" within 1 s of crossing 3× period.
6. Colour zones come from `pid_catalog.yaml` (e.g., coolant zones are *relative to profile `thermal.*` if set*, else neutral — **no hard-coded "overheat" red line**).
7. **[CAR]** Values for RPM/speed/coolant match the vehicle's own gauges within normal tolerance (user visually confirms; note tire-correction effect on speed).

### 12.2 F2 — Connection manager
**AC**
1. States `NOT_CONNECTED → ELM_CONNECTED → OBD_CONNECTED → CAR_CONNECTED` are shown as a 4-step ladder with the plain-English hint for the current failure step (§15).
2. Port picker lists `scan_serial()` results; manual entry accepts `socket://host:port` (Wi-Fi adapters, tests).
3. Unplugging the adapter (sim `disconnect()`, or killing `fake_elm327`) shows "Adapter lost" within 3 s, retries with exponential backoff (1 s → 30 s cap), and resumes streaming automatically when it returns; no app restart; an active trip is **kept open** for `or_disconnect_for_s` then closed (§12.9).
4. Ignition off with adapter powered (`OBD_CONNECTED`) shows "Ignition off / ECU asleep" and keeps retrying quietly.
5. Settings screen exposes `fast`, `timeout`, `check_voltage`, protocol override with the Bluetooth tip from the python-OBD README (`fast=False`, `timeout=30`).

### 12.3 F3 — Estimated mileage (odometer)
**Behavior.** User enters a **starting odometer** (anchor). The app integrates corrected vehicle speed over time (§13.1–13.2) and shows `estimated odometer = anchor + Σ corrected trip distance since anchor`. Until an anchor exists the UI shows **"Learning mode"**: trip distance only, with a prompt to enter the odometer (mirrors the video's "zero drive, still in learning mode").
It also shows: confidence badge, uncertainty (±), time/distance in gaps, correction factors in effect, and a **"Calibrate"** flow: enter true odometer now → app computes a calibration factor (§13.2) and shows predicted vs actual error.
**AC**
1. Sim "city_loop" with truth distance D: estimated distance within **±1.0%** of D with perfect data at ≥1 Hz speed sampling; within **±3%** at 0.33 Hz (3 s period) — test asserts these using sim ground truth. *(Tolerances are initial targets `[HEURISTIC]`; the agent records actual measured error in `tests/` and tightens/loosens with justification in the PR.)*
2. Dropout handling: injected 30 s dropout (speed ≠ 0 around it) → distance **not** integrated across the gap (beyond `max_hold_s`), `gap_s ≈ 30`, `gap_unaccounted_km` ≈ gap × mean neighbor speed, confidence downgraded, UI shows "~X mi unaccounted".
3. Restart persistence: kill & restart the backend mid-trip → at most the last 10 s of distance is lost (distance is flushed to DB every 10 s).
4. Changing `tires.current.size` changes the correction factor immediately for **future** distance only; history is not rewritten; a banner explains.
5. Calibration: with a sim speed bias of +5% (ECU over-reads) and true distance known, entering the true odometer after ≥50 km produces `factor ≈ 0.952` (±0.5%) and subsequent distance error < 1%. Calibration refuses with a message if < `min_calibration_km` (default 50 `[HEURISTIC]`) since the anchor or if the new factor falls outside **0.8–1.2** without an extra confirmation.
6. Engine-off / unpowered movement is **not** counted; the UI states this under "How accurate is this?" (towing, key-off coasting, adapter unplugged).
7. If PID `SPEED` is unsupported → card says "Mileage estimate unavailable (no vehicle speed PID)".
8. **If the ECU exposes odometer PID A6** (Wikipedia OBD-II PIDs lists Mode 01 PID `A6` as odometer, 0.1 km resolution) — python-OBD 0.7.3's tables don't include it, so implement it as a **read-only custom `OBDCommand`** `[UNVERIFIED on real cars; most 1996-era ECUs won't]`: if answered, prefer it and show "ECU odometer" with an accuracy note; keep the integrator as fallback.
9. **[CAR]** After a 20+ mile drive, compare against the dash odometer; record the error in `docs/validation.md`.

### 12.4 F4 — Estimated MPG / fuel economy
**Behavior.** Instant (L/h or gal/h when slow, MPG/L per 100 km when moving), trip, last-N-trips, lifetime. Method auto-selected by supported PIDs: **(1)** `FUEL_RATE` PID `5E` if present → **(2)** `MAF` → **(3)** speed-density from `RPM`+`INTAKE_PRESSURE`+`INTAKE_TEMP` (+ displacement, VE). Shows method + confidence, never a bare number. Fill-up entry calibrates (§13.5).
**AC**
1. Formulas implemented exactly as in §13.3–13.4; unit tests with the worked examples there pass to 4 significant digits.
2. Method selection table-driven test: sim vehicles with {5E}, {MAF}, {MAP+IAT+RPM only}, {none} choose the expected method; `none` → "Fuel economy unavailable; use fill-ups" and fill-up-based MPG still works.
3. `MPG_trip = trip_distance / trip_fuel` (**not** the average of instantaneous MPGs).
4. Below `below_speed_show_rate_kph` the UI shows fuel rate instead of MPG (avoids divide-by-zero / infinite MPG).
5. Diesel/non-gasoline without user-set AFR+density: MAF/speed-density methods **disabled**; banner explains (only `FUEL_RATE` PID or fill-up MPG available).
6. Sim "city_loop": MAF-method trip fuel within **±3%** of sim truth; speed-density within **±8%** after VE calibrated from one simulated fill-up (initial targets `[HEURISTIC]`).
7. MAF zero-glitch samples (`maf_glitch` scenario) are excluded from integration and counted in "data quality"; trip MPG is computed over **covered** segments only (distance and fuel from the same segments) and shows coverage %.
8. Fill-up flow: two full-tank fill-ups with sim truth → calibration factor within **±2%** of the true ratio; applied to subsequent estimates; shown as "calibrated ×0.97 from 2 fill-ups".
9. Refuel detection: fuel level (PID 2F) rising ≥ 10 points while stationary triggers a "Log this fill-up?" prompt (if the PID exists).
10. **[CAR]** After 2–3 tanks, app MPG vs hand-calculated MPG within ~5–10% before calibration is *expected* (HEM Data found MAF-based results averaged +2.8% vs injector data, σ 5.1%, and ~10% error on a single vehicle can go unnoticed); document actual results.

### 12.5 F5 — Maintenance tracking tied to estimated mileage
**Behavior.** Items from the vehicle profile (names only; intervals user-supplied). For each item: last done (date+odometer), interval (miles and/or months), next due, remaining miles, status. Dashboard badge when anything is `due_soon`/`due`/`overdue`. "Log service" modal (date, odometer prefilled from estimate, cost, parts, notes). "Find in manual" button runs the item's saved FTS query (default `<item name> interval OR schedule OR replace`) to help the owner locate the manufacturer's interval — **the app never suggests intervals itself**.
**Status rules:** `remaining_km = (last.odometer_km + interval_km) − est_odo_km`; date rule `last.date + interval_months`; `overdue` if either < 0; `due_soon` if remaining ≤ `maintenance.due_soon_pct`% of interval (default 10 `[HEURISTIC]`) or date within 30 days; items with no last-service record → `unknown_last_service`; items with no intervals → `manual_only`. Whichever limit (miles/months) hits first governs.
**AC**
1. With anchor 100,000 mi, oil interval 5,000 mi, last done at 98,000 → remaining 3,000 mi → `ok`; after sim adds 2,600 mi → `due_soon` (≤10%) fires **one** `maintenance_due` event; after 3,000 mi → `overdue`. No duplicate events on restart (persist `last_alert_status`).
2. Logging a service resets the clock from that event's odometer (not "now" unless the same).
3. Editing the anchor/calibration does **not** retroactively change stored `maintenance_events.odometer_km`.
4. CRUD for items; deactivation hides without deleting history.
5. Items with `interval_*` both null show "Add interval from your manual" + the Find-in-manual button.
6. iCal/ICS export of due dates is **stretch** (S3).

### 12.6 F6 — Trouble codes (DTC) with explanation and manual links
**Behavior.** "Read codes" runs Mode 03 (stored) and Mode 07 (pending) via the command queue; optionally Mode 02 freeze frame. Each code card shows: code, family, **plain-English title/description/symptoms/common causes** from the OBDex-derived dataset, "generic vs manufacturer-specific" note, first-seen/last-seen, freeze-frame values, and **Manual pages** (§12.7 linking). Manufacturer-specific / unlisted codes display "Manufacturer-specific or unlisted — search your manual" with a prefilled manual search for the exact code.
**Data.** `scripts/build_dtc_data.py` downloads `https://foerbsnavi.github.io/OBDex/generic.min.json` (a ~31 MB list of 9,533 entries; per-entry fields `code, category, title{en,de}, description{en,de}, affected_components, common_causes[{id,likelihood,label}], symptoms, repair, flags, references, related_codes, sources, reviewed`), keeps only `code, category, title.en, description.en, symptoms(en), common_causes(id,likelihood,label.en), flags, related_codes`, drops cost/estimate, `de`, `sources`, and writes `data/dtc_generic.min.json.gz`. **Agent: inspect the real JSON shape before coding the trimmer** (the symptoms/flags structure was not fully inspected in this spec). Credit OBDex (CC0-1.0; repo `foerbsnavi/OBDex`) in `data/dtc_generic.NOTICE.txt` and README. If the file is absent, the app still works (code + generic structure only) and prints how to build it.
**AC**
1. Sim `dtc_p0420`: `POST /api/dtc/read` → card for P0420 with title "Catalyst System Efficiency Below Threshold Bank 1" (as in the dataset), description, causes sorted by likelihood.
2. Code decoding is checked against python-OBD's `parse_dtc` logic: top 2 bits of byte 1 → `P/C/B/U`; next 2 bits → digit; remaining nibbles hex (test vector: bytes `0x01 0x43` → `P0143`; `0x41 0x23` → `C0123`, as in python-OBD's own comment).
3. A code not in the dataset (e.g., `P1349`) renders the "manufacturer-specific" card and a working manual search link; no crash, no invented text.
4. New code appearing between polls emits a WS `dtc_new` event and a persistent banner; `dtc_events.first_seen/last_seen` updated; same code twice doesn't duplicate.
5. MIL on/off + DTC count come from Mode 01 PID 01 (`STATUS`) and are shown even if Mode 03 returns nothing.
6. The UI never presents these as repair instructions; footer: "Hints only — your factory manual is the source of truth."
7. Reading codes while polling: the read interleaves with polls (command-queue priority) and doesn't break the stream.

### 12.6b F6b — Emissions readiness monitors
**Behavior.** Table of monitors from `STATUS` (and `STATUS_DRIVE_CYCLE` if supported): each `n/a`, `ready`, or `not ready`; plus MIL, DTC count, ignition type (spark/compression), **warm-ups since codes cleared** (`WARMUPS_SINCE_DTC_CLEAR`, PID 30) and **distance since codes cleared** (PID 31), if supported — useful to see that codes/monitors were recently reset. Monitor names exactly as python-OBD reports (e.g., `MISFIRE_MONITORING`, `FUEL_SYSTEM_MONITORING`, `COMPONENT_MONITORING`, `CATALYST_MONITORING`, `HEATED_CATALYST_MONITORING`, `EVAPORATIVE_SYSTEM_MONITORING`, `SECONDARY_AIR_SYSTEM_MONITORING`, `OXYGEN_SENSOR_MONITORING`, `OXYGEN_SENSOR_HEATER_MONITORING`, `EGR_VVT_SYSTEM_MONITORING`, and the compression-ignition set), mapped to friendly labels.
**Rule set `ca_bar_2015` (default for the profile's `emissions.rule_set`).** From the California BAR On-Board Diagnostic Test Reference (https://bar.ca.gov/obd-test-reference, "Readiness monitor standards"): number of incomplete monitors allowed to pass the OBD test — **1996–1999 gas: any one**; **2000 and newer gas: evaporative system**; **1998–2006 diesel: zero**; **2007 and newer diesel: particulate filter and NMHC**. The same page lists vehicle-specific exceptions (e.g., Toyota 1996–1999 "Monitors can be difficult to complete"); the UI links to that page. The owner is not in California and rules differ by state/county — the rule is **user-selectable** (`ca_bar_2015 | custom | none`); the app must not assert any other state's rules. Verdict wording: "Based on the selected rule set this *would likely satisfy* / *would likely not satisfy* the readiness part. This does not guarantee passing an inspection."
**AC**
1. Sim `readiness_incomplete` with catalyst incomplete on a 1996 gas vehicle → verdict "likely OK (one incomplete allowed)"; with two incomplete → "likely not OK"; with MIL on → "not OK" regardless.
2. Monitor unavailable on the vehicle shows `n/a`, never "not ready".
3. Snapshots saved to `readiness_snapshots` on each refresh; history chart of monitors completing over time (stretch).
4. After a sim Mode 04 clear, all available monitors show `not ready`, warm-ups since clear = 0 (if supported), and the page shows "codes were cleared <time> ago".
5. Mode 0A (permanent DTCs) is **out of scope v1** (python-OBD 0.7.3 has no built-in command; a read-only custom command is stretch S4).

### 12.7 F7 — Service manual: index, search, torque specs, DTC mapping
**Pipeline (user-supplied PDF only).**
1. **Add manual:** upload or point to a local PDF. Compute SHA-256; reuse the index if unchanged.
2. **Extract** page text with `pdfplumber` (fallback `pypdf`). Count pages with ≥50 non-space chars; if `text_pages < 0.5 × page_count` set `status='needs_ocr'` and show instructions: run `ocrmypdf --skip-text input.pdf output.pdf` (OCRmyPDF is MPL-2.0; needs Tesseract installed) then re-add `[verify flags against current ocrmypdf docs]`.
3. **Chunk:** headings = short lines that are ALL-CAPS, or in a font larger than the page median (use pdfplumber char sizes), or match `^\d+(\.\d+)*\s+[A-Z]`; chunk = heading + body up to ~1,200 chars with ~150 overlap; record `page_start/page_end`; tag `has_torque` via regex (configurable list of unit patterns, e.g. `N·m`, `N-m`, `kgf·m`, `kgf·cm`, `ft·lbf`, `lbf·ft`, `in·lbf` with `.`/`-`/`*`/`·` variants); extract DTC-looking tokens `\b[PCBU][0-3][0-9A-F]{3}\b` into `dtc_codes`.
4. **Index** into FTS5 (`manual_fts`, §8) with `bm25` weights favoring `heading` (3–5×) and `dtc_codes` (10×).
5. **Progress:** background job; `GET /api/manual/{id}/status` returns pages done; resumable; UI shows progress; indexing never blocks OBD polling (run in a subprocess/thread with low priority).
**Search.** `GET /api/manual/{id}/search?q=` → sanitize input into an FTS5 query (quote tokens, prefix-match last token, AND first then fall back to OR), return `snippet()` highlights, page range, heading, `has_torque`. **Torque finder** mode filters `has_torque=1` and shows the extracted value+unit spans (regex) next to the snippet, with **"Open page N"** → PDF `#page=N` or rendered PNG (`pypdfium2`) so diagrams are visible. Always show "Verify against the original manual page."
**DTC → manual mapping (`dtc_links.py`).**
1. Exact: chunks whose `dtc_codes` contains the code (weight ×10).
2. Else: FTS query from the dataset title keywords (e.g., "Catalyst System Efficiency Below Threshold" → quoted phrase and keyword AND) with heading boost.
3. Store top 3 in `dtc_manual_links` (`source='auto'`); the user can **pin** a different chunk (`source='user'`, `pinned=1`) which always wins and survives re-index (re-map by page number + heading when possible).
4. Same mechanism links **anomaly hints** (`manual_query`) and **maintenance items**.
**Optional semantic search (stretch S2, off by default).** `manual.semantic_search: true` plus env vars `OBD2APP_EMBED_API_KEY`, `OBD2APP_EMBED_BASE_URL`, `OBD2APP_EMBED_MODEL` (an OpenAI-compatible `/v1/embeddings` style endpoint `[UNVERIFIED — agent must check the provider's current API at implementation time]`). Embeds chunks into `manual_embeddings`; hybrid rank (RRF of FTS + cosine). Q&A endpoint must answer **only from retrieved chunks and cite page numbers**, prefix answers "AI summary — verify in the manual". UI shows a one-time warning that chunk text is sent to the provider. Keys come from env only; never stored in DB or git.
**AC**
1. `fixtures/manuals/fake_manual.pdf` (generated by `scripts/make_fake_manual.py`: ~60 pages incl. headings, a torque table like "Front axle hub nut — 250 N·m (2550 kgf·cm, 184 ft·lbf)" **fictional**, DTC sections "P0420" and "P0171", a scanned-image page) indexes in < 30 s on CI; `status=ready`.
2. Search "hub nut torque" returns the torque chunk first with the page number; `torque_only=true` filters; snippet highlights match.
3. `P0420` maps to the chunk(s) with the code; the link opens the correct page (PNG endpoint returns 200 and a non-empty image).
4. A fully image-only PDF yields `needs_ocr` and the exact instruction text; the app does not hang.
5. Re-adding the same file is a no-op (hash match); a changed file re-indexes and keeps user-pinned links where the page+heading still match.
6. 1,000+ page indexing doesn't block `/api/health` (< 200 ms) or OBD polling cadence (scheduler jitter test in sim).
7. No manual text is ever written outside `var/` and none is committed (`.gitignore` + CI check that fails if a PDF >1 MB is staged).
8. **[CAR/real manual]** On Hieu's actual manual: search for 3 known torque specs and 3 known DTCs and record hit/miss in `docs/manual-indexing.md`.

### 12.8 F8 — Off-road / recovery checklists and tire pressures
**Behavior.** Starter templates in `data/checklists/*.yaml`: *Recovery gear* (e.g., recovery strap/rope, rated shackles, traction boards, shovel, tire repair kit, air compressor/deflator and gauge, jack with base plate, gloves, first-aid kit, fire extinguisher, water), *Tools*, *Spares* (belts, hoses, fluids, fuses, bulbs…), *Pre-trip inspection* (fluids, tire condition/pressures, belts, leaks, lights, brakes, recovery points, straps/securing cargo). These are **generic starting points — the owner edits them for their rig**; no safety certification implied. Runs ("Trip prep 2026-12-20") record what was checked. **Tire pressure presets** (label, front/rear pressure in psi/kPa, notes) with a "currently airing down for ___" quick set. The app ships **no recommended pressures** (vehicle/tire/terrain specific); it only stores the owner's.
**AC**
1. Templates import once per vehicle; user can add/edit/archive/reorder items; checked state persists per run.
2. A run can be completed, and the previous run's unchecked items are surfaced on the next run.
3. Works fully offline and without an OBD connection.
4. Pre-trip inspection can optionally pull context: open DTCs, MIL, anomalies, maintenance `due/overdue`, estimated odometer (read-only summary card).

### 12.9 F9 — Trip logging
**Behavior.** Auto-start when `RPM > start_when.rpm_gt` after being 0/unavailable; auto-end after `rpm_eq_0_for_s` (default 120 s) or disconnect > `or_disconnect_for_s`. Manual start/end buttons. Stores distance (raw/corrected/gap), duration, moving vs idle time (idle = speed < `min_integrate_kph` and RPM > 0), fuel, avg/max speed, max RPM, max coolant. 1 Hz downsampled series in `samples` for charts. Trip list with filters, detail view with charts, CSV export, edit notes, delete.
**AC**
1. Sim `city_loop` produces exactly one trip with correct moving/idle split (±1 s tolerance) and summary matching sim truth within F3/F4 tolerances.
2. Disconnect for 60 s then reconnect → same trip continues, `gap_*` recorded; disconnect for 400 s → trip ends, a new one starts on reconnect.
3. Backend crash mid-trip → on restart the trip is marked `aborted` with the last flushed totals (not lost, not double-counted into the odometer twice).
4. Replay/sim trips are labeled and excluded from lifetime stats unless toggled.
5. CSV export has a header and SI units with unit columns.

### 12.10 F10 — Live-data anomaly hints
**Principles.** Deterministic, explainable, rule-based; **no ML in v1**. Each rule is a pure function over a rolling window and yields `{rule_id, severity: info|watch|warn, message, evidence, manual_query}`. A hint is a prompt to check the manual, not a diagnosis. Initial thresholds below are `[HEURISTIC]` defaults to be tuned on Hieu's vehicle; all configurable (§7.1).
| Rule | Logic (initial) | Needs PIDs |
|---|---|---|
| `coolant_trend_high` | Baseline = median steady-state warm coolant temp over last `baseline_window_trips` trips (steady = |slope| < 0.2 °C/min and speed > 20 km/h for ≥ 5 min). Fire `watch` if current 60-s median > baseline + `over_baseline_c` for `sustained_s`; fire `warn` if also rising ≥ `rise_c_per_min` over 3 min, or if profile `coolant_warn_c/crit_c` set and exceeded. No baseline yet → only absolute limits from profile; if none → "learning baseline (N/10 trips)". | `COOLANT_TEMP` |
| `fuel_trim_high` | `|STFT1 + LTFT1| > abs_pct` sustained `sustained_s` at steady state → `watch` "mixture correction is large" | `SHORT/LONG_FUEL_TRIM_1` |
| `system_voltage_low` | `CONTROL_MODULE_VOLTAGE` (else `ELM_VOLTAGE`) < `voltage_running_low_v` while RPM > 1000 for 60 s → `watch` | voltage PID, `RPM` |
| `open_loop_too_long` | `FUEL_STATUS` still reports "Open loop due to insufficient engine temperature" ≥ 5 min after coolant is warm → `info` | `FUEL_STATUS`, `COOLANT_TEMP` |
| `mil_on` | MIL transitions off→on → `warn` + prompt to read codes | `STATUS` |
| `data_quality` | A PID's null/invalid rate > 20 % over 2 min → `info` (also surfaces MAF zero glitches, adapter flakiness) | any |
**AC**
1. Sim `coolant_creep` triggers `coolant_trend_high` `watch` within the expected window after crossing baseline+8 °C for 120 s, and no hint on the normal `city_loop`/`highway` scenarios (zero false positives across 3 seeded runs).
2. Hints dedupe: a persisting condition produces one open event (updated `last_seen`), re-fires only after being cleared ≥ 10 min.
3. Each hint shows the evidence mini-chart (the PID window) and a "Search manual" button with the prefilled query.
4. Rules disabled by `anomalies.enabled=false` or per-rule toggles.
5. Wording audit: no hint says a part "is failing"; wording is "worth checking".

### 12.11 F11 — Capture & replay
**AC**
1. `POST /api/capture/start` while in `sim` produces an `.obdcap.gz`; replaying it reproduces the same trip distance within **0.1%** and the same DTC events.
2. Capture survives an abrupt backend kill (file readable up to last 2 s).
3. Header contains adapter/protocol/supported PID info and `pii_scrubbed`; VIN omitted unless `include_vin=true`.
4. Replay UI: select file, speed ×0.5–×20, pause/seek; clearly bannered "REPLAY — not live data"; trips from replay are flagged.
5. **[CAR]** First real drive is captured and committed as a *scrubbed* fixture (`fixtures/captures/real_<vehicle>_<date>.obdcap.gz`) so tests reflect the real ECU's PID set and latency.

### 12.12 F12 — Settings, units, backup
Units (distance/speed/volume/temp/pressure/economy), theme (dark default), config view (read-only effective config), DB backup download (`/api/export/all.zip`), "Delete all data" with typed confirmation, About (versions, third-party licenses).

### 12.S Optional stretch (not in v1 scope)
- **S1** 3D/2.5D vehicle visual (the video's Tesla-style model): *skip unless everything else is done*; if built, an SVG top-down vehicle with 4 wheel sprites rotating by speed and a brake/turn indicator is enough — no 3D engine dependency.
- **S2** Semantic manual search (above).
- **S3** ICS export of maintenance due dates.
- **S4** Mode 0A permanent DTC read (custom read-only command).
- **S5** Phone GPS calibration: browser Geolocation to measure true distance. Note: needs a secure context (HTTPS) except `localhost` — on a Pi over plain HTTP on the LAN it will not work without TLS `[UNVERIFIED — check MDN]`.
- **S6** PWA install on phone.

---

## 13. Formulas (units explicit)

### 13.1 Distance integration (estimated odometer)
Notation: samples `i = 0..n` of corrected speed `v_i` (km/h) at monotonic times `t_i` (s); `Δt_i = t_i − t_{i−1}`; `T_hold = odometer.max_hold_s` (2 s); `T_gap = odometer.gap_threshold_s` (5 s).
- Corrected speed: `v_i = v_raw_i × k_total` (§13.2).
- **Trapezoid (normal case, `Δt_i ≤ T_hold`, both samples valid):**
  `Δd_i [km] = ( (v_{i−1} + v_i) / 2 ) × Δt_i / 3600`
- **Short gap (`T_hold < Δt_i ≤ T_gap`):** hold last speed for `T_hold`: `Δd_i = v_{i−1} × T_hold / 3600`; remaining time `Δt_i − T_hold` counted as gap.
- **Long gap (`Δt_i > T_gap`) or a null sample:** `Δd_i = 0`; `gap_s += Δt_i`; `gap_count += 1`.
- **Unaccounted-distance bound (shown to the user):** for each gap, `unacc_i [km] = gap_time × ((v_{i−1} + v_i)/2) / 3600` (assumes the vehicle kept moving at neighbor speeds; 0 if both neighbors are 0).
- **Quantization bound:** PID `0D` reports whole km/h (Wikipedia OBD-II PIDs: `A`, range 0–255 km/h), so each reading is within ±0.5 km/h of the ECU's value → worst-case `±0.5 × moving_hours` km. `uncertainty_km = Σ unacc + 0.5 × moving_hours + 0` (calibration error not included until calibrated).
- **Estimated odometer:** `Odo_est = anchor_km + Σ_{trips since anchor} distance_km (corrected) + active_trip_km`.
- **Confidence (initial rule `[HEURISTIC]`):** `high` if calibrated (a calibration anchor exists) and gap fraction < 1 % of moving time; `medium` if uncalibrated but tire sizes known and gap fraction < 5 %; `low` otherwise or any sim/replay source. Always show the reasons list.
- Display rounding: tenths of a mile; never show more precision than `uncertainty` supports (round to whole miles when `uncertainty > 5 mi`).
- Why this works and what limits it: the video states the same: accuracy depends on how often data arrives, connection drops and tire size. Sample rate matters most in stop-and-go; trapezoid beats rectangle when speed changes within `Δt`.

### 13.2 Tire-size / speed correction factors
- Nominal tire diameter from size `W/ARrD` (width mm `W`, aspect ratio % `AR`, rim diameter inches `D`): `Dia_mm = 2 × W × AR/100 + D × 25.4`.
  Example (verified numerically): 265/70R16 → 777.4 mm; 285/75R16 → 833.9 mm; ratio 1.0727.
- Speed from the ECU is computed assuming the **stock** rolling circumference. If the fitted tire is larger, true speed is *higher* than reported: `k_tire = Dia_current / Dia_stock`.
- `k_manual` = user multiplier (default 1.0). `k_cal` = calibration factor from §anchor flow (default 1.0).
- `k_total = k_tire × k_manual × k_cal`.
- **Calibration:** at a new anchor with true odometer `O_true` at a time when the app's uncalibrated-factor estimate since the previous anchor is `E` (km, computed with `k_tire × k_manual` but **without** `k_cal`) and `d_true = O_true − anchor_prev_km`:
  `k_cal_new = d_true / E`  (require `d_true ≥ min_calibration_km`; clamp-check 0.8–1.2).
  Apply going forward only; keep prior anchors untouched.
- Caveat: nominal diameter ≠ rolling radius (tire wear, pressure, load), so `k_tire` is a first guess; `k_cal` is the real fix. Also the speed PID may be derived from a sensor and gearing the tire change doesn't affect in the same way on some vehicles `[UNVERIFIED — validate on the vehicle]`.

### 13.3 Fuel flow and MPG from MAF (gasoline)
Source: Bruce Lightner's formula (as preserved in `oesmith/obdgpslogger: doc/mpg-calculation`, originally from his Circuit Cellar article/mp3car thread), restated:
> `MPG = (14.7 × 6.17 × 454 × VSS × 0.621371) / (3600 × MAF / 100) = 710.7 × VSS / MAF`
> where **VSS is in km/h** and **MAF is in "grams/sec × 100"** (i.e. the raw PID `10` value `256A+B`, units of 0.01 g/s). Constants: `14.7` stoichiometric air:fuel mass ratio; `6.17` lb/gal gasoline density; `454` g/lb; `0.621371` mi/km; `3600` s/h.

**What the app implements (python-OBD already returns MAF in g/s, so no ×100):**
```
m_fuel [g/s]      = MAF[g/s] / AFR_stoich                         # AFR_stoich = 14.7 (gasoline)
ρ_fuel [g/gal]    = density_lb_per_gal × 453.59237                # 6.17 × 453.59237 = 2798.7 g/gal
fuel_gph [gal/h]  = m_fuel × 3600 / ρ_fuel
MPG_inst          = (SPEED_kph × 0.621371) / fuel_gph             # = 7.1009 × SPEED_kph / MAF[g/s]  (with 453.59237 g/lb)
                                                                  #   Lightner: 710.7 × VSS / (MAF×100) = 7.107 × VSS / MAF  (uses 454 g/lb; 0.09 % difference)
L_per_100km       = 100 × fuel_lph / SPEED_kph ;  fuel_lph = fuel_gph × 3.785411784
```
**Worked example (verified by running the arithmetic):** `SPEED = 96.56 km/h (60 mph)`, `MAF = 14.0 g/s` → `fuel_gph = 1.224 gal/h` → `MPG = 49.02`. Lightner's form: `710.7 × 96.56 / 1400 = 49.02`. Test vectors must include this.
**Validity / error sources (show in UI "How accurate is this?"):**
- Assumes the ECU holds the mixture at stoichiometric (14.7:1) via closed-loop O2 feedback — true for most gasoline cruise/idle, **not** during open loop (cold start, wide-open throttle enrichment) or deceleration fuel cut `[Lightner; fuel-cut case HEURISTIC]`.
- Typical accuracy "within a few percent, often limited by the accuracy of the vehicle speed reading" (Lightner); independent fleet data (HEM Data, 111 light-duty vehicles): MAF-based vs injector-based mean difference 2.8 %, σ 5.1 %, MAF method "generally shows lower fuel consumption/higher economy", per-vehicle error "could be 10% without noticing"; some MAF sensors intermittently report 0 g/s (we filter). Hence the fill-up calibration (§13.5).
- Pump gasoline is up to 10 % ethanol (AFDC "Gasoline/E10"), so true stoich AFR is slightly below 14.7 `[effect small; absorbed by calibration]`.
- **Diesel / lean-burn engines do not run at a fixed stoichiometric ratio** (Wikipedia "Air–fuel ratio": lean-burn designs exist; diesels run lean) → MAF method disabled unless the owner sets an effective AFR; prefer PID `5E` or fill-ups.
- *Optional experimental* `fuel.apply_fuel_trims`: `air_actual ≈ MAF × (1 + (STFT+LTFT)/100)` `[HEURISTIC, not from a cited source — validate against fill-ups; default off]`.

### 13.4 Speed-density fallback (no MAF PID): MAP + IAT + RPM
Source: Lightner (same document + https://www.lightner.net/obd2guru/IMAP_AFcalc.html). Ideal-gas synthetic MAF for a **four-stroke** engine:
```
IMAP        = RPM × MAP[kPa] / IAT[K]
MAF_est g/s = ( IMAP / 120 ) × ( VE_pct / 100 ) × ED_L × MM_air / R
              with R = 8.314 J/(mol·K), MM_air = 28.97 g/mol, ED_L = engine displacement in liters, IAT[K] = IAT[°C] + 273.15
```
(`/120` = ÷60 s/min ÷2 intake strokes per engine cycle per revolution pair.) Then feed `MAF_est` into §13.3. `VE` (volumetric efficiency) is the unknown; Lightner reports ~65 % for a 7.4 L Suburban and "85 % or higher" for smaller high-performance engines; **default 80 % `[HEURISTIC]`**, calibrated via fill-ups (§13.5). Not valid as-is for turbo/supercharged engines (flag low confidence).
**Worked example (verified arithmetic):** `RPM=2500, MAP=60 kPa, IAT=30 °C (303.15 K), ED=4.0 L, VE=80 %` → `MAF_est = 45.98 g/s`.

### 13.5 Trip fuel, trip MPG, calibration
- Fuel per sample interval: `ΔV_i [L] = ((q_{i−1} + q_i)/2) × Δt_i / 3600` with `q` in L/h; skip invalid intervals (and skip the **same** intervals' distance for MPG: use *covered* distance).
- `MPG_trip = covered_distance_mi / covered_fuel_gal`. `MPG_lifetime = Σ distance / Σ fuel` (never an average of per-trip MPGs).
- **Fill-up calibration:** for consecutive *full-tank* fill-ups `n−1 → n`, `L_actual_n` = volume added at fill-up `n`; `L_est_n` = Σ estimated fuel over trips between the two fill-ups. `k_fuel = Σ L_actual / Σ L_est` (≥ 2 intervals recommended; clamp-check 0.6–1.6). `fuel_est_corrected = fuel_est × k_fuel`. Also compute plain fill-up MPG `= Δodometer / L_actual` as an independent check shown beside the estimate. Partial fills are stored but excluded from calibration.
- **Fuel level (PID 2F)** is only for refuel detection and rough range: `range = level% × tank_gal × recent_mpg` (display "~").

### 13.6 Unit conversions
`1 mi = 1.609344 km`, `1 gal(US) = 3.785411784 L`, `1 lb = 453.59237 g`, `°F = °C×9/5+32`, `1 psi = 6.894757 kPa`. All in `units.py` with property tests (round-trip).

---

## 14. UI screens and wireframes
Responsive (phone-first for the in-car phase 2), dark theme default, large touch targets (≥48 px), no hover-only actions. Top bar: connection pill (colour + ladder step), mode badge (LIVE / SIM / REPLAY), est. odometer, alerts bell. **Safety banner on first run: "Don't operate the app while driving; mount the device and let a passenger use it."**

**1. Dashboard**
```
┌ ● CAR CONNECTED · ISO 15765 · 12.6 V ─ LIVE ─ Odo ≈ 293,102 mi ±3 ─ 🔔2 ┐
│  ┌─────RPM────┐ ┌────SPEED───┐  ┌ Coolant ┐ ┌ Load ┐ ┌ Throttle ┐         │
│  │   ◜ 2,150 ◝│ │  ◜ 62 mph ◝│  │ 192 °F  │ │ 34 % │ │  12 %    │         │
│  └────────────┘ └────────────┘  │ ▁▂▃▃▃▃▄ │ │ ▃▃▄▄ │ │ ▂▂▃▃     │         │
│  Trip: 14.2 mi · 0:31 · 21.3 mpg (MAF, medium) · idle 2:10               │
│  [IAT][MAP][STFT][LTFT][O2 B1S1][Fuel lvl][Batt]… (tiles, drag to reorder)│
│  ⚠ Coolant trending above your normal (+9 °C, 3 min)  [Evidence][Manual]  │
└──────────────────────────────────────────────────────────────────────────┘
```
**2. Trips** — list (date, distance, duration, mpg, flags: sim/replay/gaps) → detail with charts (speed, rpm, coolant, fuel rate) via uPlot, summary cards, notes, export CSV, "Replay this capture".

**3. Maintenance**
```
 Due / Overdue ───────────────────────────────────────────
 ● Front differential oil   OVERDUE   by 410 mi    [Log service] [Find in manual]
 ◐ Engine oil & filter      due in 280 mi (≈3 wk)  [Log service] [Find in manual]
 Upcoming ────────────────────────────────────────────────
 ○ Coolant                  in 11,200 mi / 14 mo
 Manual-only (no interval set) ───────────────────────────
 ○ Chassis grease           [Add interval from your manual]
 [+ Add item]   Odometer ≈ 293,102 mi (±3)  [Calibrate…]
```
**4. Diagnostics** — tabs: **Codes** | **Readiness** | **Freeze frame**
```
 [Read codes]  Last read 2 min ago · MIL: ON · 1 stored, 0 pending
 ┌ P0420  Catalyst System Efficiency Below Threshold Bank 1 ───────┐
 │ What it means · Symptoms · Common causes (high → low)            │
 │ Manual: p.482 "Catalyst system…" [Open page] · p.130 [Open] [Pin other]│
 │ First seen 12/03 · Freeze frame ▸                                 │
 └──────────────────────────────────────────────────────────────────┘
 [Clear codes…]   (only if enabled; opens the guarded dialog §16.2)
 Readiness: table of monitors (ready / not ready / n/a), MIL, warm-ups since clear, miles since clear,
            verdict under rule set "CA BAR 2015" + link to BAR reference. [Refresh]
```
**5. Manual** — upload/select PDF, index progress, search box with tabs *All* / *Torque specs* / *DTC*, results list (heading, page range, highlighted snippet, `has_torque` chip), right pane = page image with "Open in PDF viewer".

**6. Off-road** — tabs *Checklists* (runs, progress ring) | *Tire pressures* (presets list, quick-set, notes) | *Pre-trip summary* (MIL/DTC/maintenance/anomalies).

**7. Settings / Connect** — port picker, protocol, advanced (`fast`, `timeout`, `check_voltage`), mode switcher (Live/Sim/Replay + scenario/vehicle class), units, vehicle profile editor, odometer anchor + calibration, fuel & fill-ups, capture/record + file list, backup/export, about/licenses.

**8. Replay/Capture** — list of `.obdcap` files, play/pause/seek/speed, "Record session" button, replay banner.

Accessibility: respect `prefers-reduced-motion`; colour never the only signal; all gauges have numeric text.

---

## 15. Error handling
| Condition | Detection | Behavior |
|---|---|---|
| No adapter / no serial port | `scan_serial()` empty or open fails | `NOT_CONNECTED`; hint: "Plug in the adapter / install FTDI driver (Mac) / pair Bluetooth"; list OS-specific steps; keep retrying every 5 s while on Connect screen |
| Adapter found, no ELM response | status `NOT_CONNECTED` after connect; or `ELM_CONNECTED` | "Adapter not answering. Try another baud/`fast=False`/different USB port or cable"; offer Sim mode |
| `ELM_CONNECTED` only | python-OBD status | "Adapter OK but not seeing the car: is it fully seated in the OBD port?" |
| `OBD_CONNECTED` (port powered, ignition off) | status | "Turn the ignition ON (engine off is fine for readiness/DTC; running for live data)" |
| ECU doesn't answer / protocol not detected | CAR_CONNECTED never reached | Show tried protocols; allow forcing a protocol id; capture raw adapter log (`obd.logger` DEBUG) to a downloadable debug bundle |
| Adapter disconnect mid-session | exceptions/null storm / `is_connected()` false | WS `error: adapter_lost`; exponential backoff reconnect (1→30 s); active trip kept open until `or_disconnect_for_s`; gap recorded (§13.1) |
| Null responses for a PID | `is_null()` | Tile shows "no data"; counted for `data_quality`; after 5 consecutive nulls → PID `degraded` (slower tier); never treated as 0 |
| ECU "supports" PID but never answers | see §9.2(4) | mark degraded, hide gauge behind "Other" drawer, log in debug bundle |
| Slow adapter/ECU | scheduler utilization > budget | stretch periods; `poll_degraded` event; UI badge "~N values/s" |
| Replaying while live adapter present | mode mismatch | Replay never opens the serial port; mode switch closes the port first |
| Clock jumps (Pi without RTC) | wall-clock ≠ monotonic delta | All math uses monotonic; stamp trips with wall-clock but flag `clock_unsynced` if year < 2024 or NTP unavailable `[HEURISTIC]`; Pi UI offers "Use this device's time" (browser pushes `Date.now()` to `/api/time`) |
| SQLite locked / disk full | exceptions | Writer retries with backoff; on disk-full banner + stop sample persistence but keep live view; never crash the OBD thread |
| FTS5 unavailable | startup `PRAGMA compile_options` | Health = degraded; manual features disabled with instructions (use python.org/Homebrew Python or `uv`'s Python) |
| Bad manual PDF | exceptions per page | Skip page, record count, continue; status `ready` with warnings |
| Corrupt capture file | JSON error | Replay stops at last good line with message |
| Config invalid | pydantic errors | Fail fast with a human-readable list; UI Settings shows the same |
| Unauthorized (non-local host without token) | server start check | Refuse to start with `host != 127.0.0.1` and empty token |
All errors surface as structured events and in a "Diagnostics → Debug bundle" zip (config minus secrets, last 500 log lines, supported-PID bitmaps, adapter info, sample of recent raw lines).

---

## 16. Safety rules (read-only toward the vehicle)

### 16.1 Hard rules
1. **No writes to the vehicle except Mode 04 "clear DTCs"** (python-OBD `CLEAR_DTC`, `b"04"`). No Mode 08, no UDS/Mode 10/22/27/2E/31, no manufacturer-specific services, no flashing/coding/tuning/actuator tests, no `ATSH` header injection to non-standard addresses beyond what python-OBD does for standard Mode 01–09 reads.
2. **Allow-list in code** (`sources/allowlist.py`), enforced at two layers:
   - *Our layer (before python-OBD):* only these command byte patterns may be sent via the vehicle path: Mode `01` + any PID, `02` + PID, `03`, `07`, `09` + PID, and (guarded) `04`. `PyObdSource.query` rejects any key whose command is not on the list **before** calling python-OBD, including custom commands (e.g., the A6 odometer, which is Mode 01). We never expose raw/custom hex or AT passthrough in the API or UI.
   - *Wire layer (tests):* python-OBD itself also sends housekeeping: at connect it runs adapter init (`ATZ`, `ATE0`, `ATH1`, `ATL0`, `AT RV`, `ATSP0`/`ATTP<n>`, `ATDPN`), sets the ECU header with `AT SH <header>` (default engine header `7E0`, set automatically by python-OBD per command — verified in `obd/obd.py`), runs the supported-PID discovery queries (PID-listing commands, which are reads, including Mode 06 MID lists and Mode 09 PID lists in its `pid_getters()`), appends a frame-count digit to "fast" commands, and re-sends a bare CR to repeat the last command. `fake_elm327` **records every line it receives**, and the integration test asserts each line matches the wire allow-list regex (agent: derive it from the pinned python-OBD version; starting point: `^(AT ?[A-Z0-9 ]*|0[12][0-9A-F]{2}[0-9]?|03|04|06[0-9A-F]{2}[0-9]?|07|09[0-9A-F]{2}[0-9]?|)$`, with `04` allowed **only** inside the guarded clear test).
   > **Why the guard is essential:** python-OBD's `base_commands()` (verified in `obd/commands.py`) marks `CLEAR_DTC` as *always supported*, so `connection.query(obd.commands.CLEAR_DTC)` would send Mode 04 with no protection from the library. Only our guarded service may ever call it.
3. **Mode 04 is behind four independent gates:** (a) `safety.allow_clear_dtc` true (default **false**); (b) `POST /api/dtc/clear` requires a fresh codes read in the same session (≤ 10 min old) so the user has *seen* the codes; (c) explicit confirmation payload (§16.2); (d) refuse if last speed > 0 within 5 s when `refuse_clear_if_moving` (default true). 
4. Clearing is **audited** (`clear_audit`): codes, freeze frame, readiness snapshot taken *before* clearing, typed confirmation, result.
5. No scheduled/automatic clearing, ever. No endpoint accepts raw OBD hex.
6. CI tests: `test_allowlist` enumerates every `obd.commands` entry and asserts anything outside the allow-list raises `ForbiddenCommand` from our layer; `test_wire_only_reads` (above) asserts the wire log; `test_no_force_query` fails if `.query(..., force=True)` appears outside `pyobd_source.py`.

### 16.2 Clear-codes dialog and payload
UI text (verbatim intent): *"Clearing codes also **resets all emissions readiness monitors** and erases freeze-frame data. Your vehicle will not pass a readiness/smog check until it has been driven enough for the monitors to complete again. It does **not** fix the underlying problem and the code may return. Only clear codes after writing them down or after the app has saved them (it will)."* Checkbox "I understand readiness monitors will reset" + typed word `CLEAR`.
```json
POST /api/dtc/clear
{"confirm_text":"CLEAR","acknowledge_readiness_reset":true,"acknowledge_freeze_frame_loss":true}
```
Responses: `200 {cleared:true, audit_id}`; `403 clear_disabled`; `409 codes_not_read_recently`; `409 vehicle_moving`; `422 confirmation_missing`.

### 16.3 Other safety
- Backend binds `127.0.0.1` by default; non-local requires bearer token; CORS restricted; no CSRF-able GETs that change state; uploads limited (size cap configurable, default 2 GB) and PDF-only; path traversal checks on file endpoints.
- Don't leave the adapter powered unnecessarily: OBDLink adapters have a low-power ("BatterySaver") mode (EX < 1 mA, MX+ 2 mA per OBDLink specs) — still advise unplugging for long storage; `low_power()` use is stretch.
- UI shows a driving-distraction warning and offers a minimal "Drive mode" (huge speed/RPM/coolant, no scrolling).
- All safety statements are tested in CI against the simulator (§17).

---

## 17. Testing plan

### 17.1 Principles
- Everything below runs **without a car**, headless, in CI, deterministically (seeded sim, virtual clock). Real-vehicle checks are listed separately (§17.4) and are *recorded as fixtures* so they become regression tests.
- Test the **real** `PyObdSource` path against `fake_elm327` at least for: connect + discovery, Mode 01 decode, Mode 03/07 DTC decode, Mode 04 clear, voltage, disconnect/reconnect.
- Never use real manuals, real VINs or personal data in the repo.

### 17.2 Test matrix
| Layer | What | Tools |
|---|---|---|
| Unit | `units.py`; distance integrator (trapezoid/hold/gap); tire factor; calibration factor; fuel formulas (§13 worked examples); VE/speed-density; maintenance status; readiness rule sets; DTC decode; FTS query sanitizer; chunker; torque regex; scheduler (virtual clock) | pytest, hypothesis |
| Property | integrator: distance ≥ 0, monotonic non-decreasing, constant-speed exactness (`v·t`), invariant to sample splitting for constant speed; unit round-trips; decoder inverse of encoder for all supported PIDs (via `fake_elm327` encoder) | hypothesis |
| Sim-truth | Estimated distance/fuel vs `sim.truth()` under scenarios & fault injection (tolerances in §12) | pytest |
| Integration | FastAPI app + SimSource: REST contracts (schemas), WS stream (hello→connection→pids→samples→derived), trip lifecycle, DTC read/clear gates, capture→replay equality | httpx `AsyncClient`, Starlette `TestClient.websocket_connect` |
| Wire | `PyObdSource` ↔ `fake_elm327` incl. allow-list wire log (§16.1) | pytest-asyncio |
| Manual | `fake_manual.pdf` indexing, search ranking, torque finder, DTC mapping, OCR-needed detection, re-index idempotence, pin persistence | pytest |
| Safety | allow-list; clear gates (disabled / not read / moving / missing confirm); audit row written; no endpoint accepts raw hex; token required off-localhost | pytest |
| Frontend unit | gauge rendering from props, unit conversion, WS reducer, stale logic | Vitest + Testing Library |
| E2E smoke | start backend `OBD2APP_MODE=sim`, open dashboard, assert gauges update; open Diagnostics, read codes; open Manual, search | Playwright (chromium) |
| Static | `ruff check`, `ruff format --check`, `mypy --strict src/obd2app`, `tsc --noEmit`, `eslint` | CI |
| Performance | scheduler jitter with 1,000-page indexing in parallel; WS fan-out with 5 clients; DB writer throughput 200 samples/s | pytest-benchmark or timers |
Coverage target ≥ 85 % lines on `core/` and `services/` `[HEURISTIC]`; fail CI under 80 %.

### 17.3 Required test vectors (from this spec)
- MPG: `(96.56 km/h, 14.0 g/s) → 49.02 mpg`; Lightner form `710.7×96.56/1400 = 49.02`; relative difference between our constant and Lightner's < 0.1 %.
- Speed-density: `(2500 rpm, 60 kPa, 30 °C, 4.0 L, VE 80 %) → 45.98 g/s`.
- Tire ratio: `265/70R16 → 777.4 mm`, `285/75R16 → 833.9 mm`, ratio `1.0727`.
- DTC decode: `(0x01,0x43)→P0143`, `(0x41,0x23)→C0123`, `(0x00,0x00)→None`.
- PID decoders (Wikipedia OBD-II PIDs): RPM `(256A+B)/4`; SPEED `A`; ECT `A−40`; IAT `A−40`; MAP `A`; MAF `(256A+B)/100`; load `100A/255`; throttle `100A/255`; fuel level `100A/255`; fuel rate (5E) `(256A+B)/20` L/h; control module voltage (42) `(256A+B)/1000` V; run time (1F) `256A+B` s; distance since clear (31) `256A+B` km; warm-ups (30) `A`.

### 17.4 Real-vehicle validation checklist (**[CAR]**, performed by Hieu with the agent's help)
1. Probe run (`python -m obd2app probe`): record adapter version, protocol, supported-PID bitmaps, per-PID latency, achieved PIDs/s (**first measurement of the "few PIDs/sec" assumption**).
2. Capture a 10-minute drive (idle → city → steady). Commit scrubbed capture as fixture.
3. Compare RPM/speed/coolant against the dash; compare speed vs a phone GPS app over a known route.
4. Mileage: 20+ mi drive, compare Δodometer to dash; calibrate; record before/after error.
5. MPG: log 3 tanks; compare against hand MPG; calibrate; record errors.
6. DTC read with no codes (expect empty) and, if a code exists, compare to another scanner; do **not** clear codes unless intended.
7. Readiness: compare monitor states with another tool if available.
8. Manual: index the real manual; test 3 torque searches + 3 DTC links.
9. Reconnect behavior: unplug/replug adapter mid-drive (passenger does it) → recovery time.
Results go in `docs/validation.md` and update the `[UNVERIFIED]` tags in this spec.

---

## 18. Milestones (build in order; each ends with green CI and a short demo script in the PR)
Each milestone lists **tasks**, **deliverables**, and **exit criteria**. Do not start the next milestone with a red test suite.

### M0 — Scaffolding + simulator (foundation)
Tasks: create repo skeleton (§6), `pyproject.toml` (uv), ruff/mypy/pytest config, FastAPI app factory + `/api/health`, settings loader (+ pydantic validation of both YAMLs), SQLite migrations runner + `0001_init.sql`, event bus, `ObdSource` protocol, **`SimSource`** with 2 vehicle classes and scenarios `idle_warmup`, `city_loop`, `highway`, **`.obdcap` writer/reader + `ReplaySource`**, **`fake_elm327`** + proof that python-OBD connects via `socket://` (§10.1), allow-list module + tests, web skeleton (Vite+React+TS) showing connection + a raw list of live values over WS, GitHub Actions CI, README/AGENTS/LICENSE/NOTICE/.gitignore/.cursor rules, `scripts/dev.sh`.
Exit: `OBD2APP_MODE=sim` runs; WS streams; wire test passes; CI green on ubuntu + macOS; `ruff`, `mypy`, `pytest`, `vitest`, `tsc` pass.

### M1 — Live dashboard (+ real adapter path)
Tasks: `PyObdSource` (connect, status ladder, discovery, query, unit normalization), connection manager w/ reconnect, **scheduler** (§9.3) with virtual-clock tests and degraded-mode events, `pid_catalog.yaml` + gauges UI (RPM/speed dials, tiles, sparklines, staleness), units settings, Connect/Settings screen incl. port picker and Mode switcher, capture record button, `probe` CLI, Replay UI (basic).
Exit: F1, F2, F11 (capture/replay) AC pass in sim; **[CAR]** first probe + capture can be done as soon as hardware is available (not blocking exit, but schedule it).

### M2 — DTC + readiness
Tasks: DTC read (Mode 03/07/02), decode, `dtc_generic.min.json.gz` build script + loader, DTC cards UI, MIL/count from STATUS, readiness table + rule sets (§12.6b) + BAR reference link, `dtc_events` persistence + WS events, **guarded Mode 04 clear** + audit + all safety tests, Diagnostics UI.
Exit: F6, F6b AC pass; safety tests green; clear flow works against `fake_elm327` and `SimSource`.

### M3 — Mileage, MPG, trips, maintenance
Tasks: odometer service (anchor, integrator, factors, gaps, persistence flush, calibration), trips service (auto start/end, summaries, series storage, CSV), fuel service (methods, trip fuel/MPG, fill-ups, calibration), maintenance service + UI, anomalies engine + rules + UI hints (F10), trips UI, retention job.
Exit: F3, F4, F5, F9, F10 AC pass against sim truth; kill/restart persistence test passes.

### M4 — Service manual
Tasks: upload/path add, extractor, OCR-needed detection, chunker, FTS5 index + triggers, search + snippets, torque finder, page PNG endpoint, DTC→manual linking + pinning, "Find in manual" for maintenance/anomalies, Manual UI, `fake_manual.pdf` generator, docs (`manual-indexing.md`). Optional: S2 semantic search.
Exit: F7 AC pass; indexing a generated 1,200-page fake PDF doesn't disturb scheduler jitter test.

### M4b — Off-road (small; can run parallel with M4)
Checklists/templates/runs/tire presets UI (F8). Exit: F8 AC.

### M5 — Raspberry Pi deployment (phase 2)
Tasks: `docs/pi-setup.md`; systemd unit (`obd2app.service`, `Restart=on-failure`, `User=obd2`, env file with `OBD2APP_TOKEN`), `--host 0.0.0.0` + token enforcement, mDNS name (e.g. `obd2.local` via avahi `[verify]`), Wi-Fi options (phone hotspot or Pi access point), Bluetooth pairing doc for OBDLink MX+ (`bluetoothctl` pair/trust + `rfcomm bind 0 <MAC>` → `/dev/rfcomm0`; python-OBD docs also mention BlueZ packages) and USB path, time handling (browser-pushed time, RTC option), power/shutdown guidance, SQLite resilience (WAL, `synchronous=NORMAL`, periodic checkpoint, `.backup`), arm64 CI build check (GitHub arm runners or QEMU `[verify]`), PWA manifest, "Drive mode" UI, offline asset check (no CDN calls), moving the indexed manual DB from laptop to Pi (export/import) so the Pi never needs to index.
Exit: backend runs on a Pi against `fake_elm327`/sim and serves the UI to a phone browser; documented real-car test script executed once.

### Backlog / stretch
S1 vehicle visual, S2 semantic search, S3 ICS export, S4 Mode 0A, S5 phone-GPS calibration, S6 PWA polish, Wi-Fi ELM adapter docs, multiple vehicles.

---

## 19. CI, licensing, repo hygiene

### 19.1 GitHub Actions (`.github/workflows/ci.yml`)
Jobs: **backend** (ubuntu-latest + macos-latest; Python 3.11 & 3.12): `uv sync --all-extras --dev`, `ruff check`, `ruff format --check`, `mypy`, `pytest -q --cov`; **frontend** (Node 22): `npm ci`, `npm run lint`, `npm run typecheck`, `npm test`, `npm run build`; **e2e** (ubuntu): build web, run backend in sim, `npx playwright install --with-deps chromium`, `npx playwright test`; **hygiene**: fail if any `*.pdf` > 1 MB or `var/`, `.env`, `*.obdcap*` > 5 MB is tracked, fail if `pymupdf`/`fitz`/`ELM327-emulator` appear in `uv.lock` (license policy §3.2), run `scripts/check_licenses.py` (dump `pip-licenses`-style table to the job summary). Action major versions at spec time: `actions/checkout@v7`, `actions/setup-node@v7`, `actions/setup-python@v7`, `astral-sh/setup-uv@v10`, `actions/upload-artifact@v7` — **verify tags still exist when writing the file**. Full file in Appendix C / `repo-templates/ci.yml`.

### 19.2 Licensing and notices
- `LICENSE`: MIT (text in `repo-templates/LICENSE`, fill in year/name).
- `NOTICE.md` lists: python-OBD (GPL-2.0-only; installed from PyPI; not vendored), pyserial (BSD), Pint (BSD-3), FastAPI (MIT), Starlette/Uvicorn (BSD), Pydantic (MIT), pdfplumber/pdfminer.six (MIT), pypdf (BSD-3), pypdfium2 (BSD-3/Apache-2.0 + dependency licenses), React/Vite (MIT), uPlot (MIT), **OBDex data (CC0-1.0)** with repo URL, and the statement "Not affiliated with OBDLink/ScanTool.net, Toyota, or The Everyday Build."
- Third-party trademark use only nominative (OBDLink, ELM327).

### 19.3 Repo hygiene
- Conventional commits; PR template with checklist (tests, safety rule, docs, spec tags updated).
- `.gitignore` per Appendix C (notably `var/`, `config/config.yaml`, `config/vehicle.yaml`, `*.pdf` outside fixtures, `*.obdcap*` outside fixtures, `.env*`, `web/node_modules`, `src/obd2app/web/`, `.venv`, `__pycache__`).
- Dependabot for pip + npm + actions.
- Releases: tag `v0.x`; attach nothing GPL-bundled (no Docker images/Pi images containing python-OBD without GPL compliance review).
- Security: `SECURITY.md` short note (local-first app; report issues via GitHub private advisory).

---

## 20. Hardware shopping list and what to verify
Prices from OBDLink product pages checked 2026-12-07 — re-check before buying.

| Item | Recommendation | Facts (source) | Verify before/after buying |
|---|---|---|---|
| **Primary adapter (laptop-first, Mac): OBDLink EX (USB)** | **Recommended** | $69.95; USB 2.0; works with 1996+ US cars/light trucks; protocols incl. ISO 15765-4, ISO 14230-4, ISO 9141-2, J1850 VPW/PWM; operating 8–30 V; low-power mode < 1 mA; 180-day money-back + 3-yr warranty; presents as an FTDI virtual COM port; FTDI VCP driver for macOS (v1.6.0 DEXT installer, dated 2026-03-06, for macOS 11/12/15/26, run from /Applications). **Page warns: "the latest production batch doesn't work correctly with some computers/laptops."** OBDLink's product page lists supported platforms as Android and Windows; OBDLink states hardware works on Mac/Linux but provides no Mac software. | (1) Ask OBDLink support/check the page that the *current batch* works on Hieu's Mac model/macOS version. (2) After install: `ls /dev/cu.*` shows a `usbserial` device. (3) `screen <port> 115200` then `ATZ`/`ATI` returns an adapter version string. (4) Buy from a seller with a returns window. (5) Modern Macs need a USB-A→USB-C adapter/hub (OBDLink's own macOS article says to use an adapter/hub on USB-C-only Macs). |
| **Bluetooth alternative / phase 2: OBDLink MX+** | Good for Pi/Linux; **riskier on macOS** | $139.95; Bluetooth v3.0 Class 2 with 128-bit encryption and a physical "Connect" button needed for pairing; iOS/Android/Windows apps; supports SW-CAN & MS-CAN; 62 mA operating, 2 mA low power. CANExplorer docs show macOS exposing it as `/dev/cu.OBDLinkMXP-STN-SPP` and Linux via `rfcomm`; python-OBD issue #248 (open) reports Bluetooth serial failing on macOS (works on Linux). | Try on the Mac only as an experiment; for the Pi follow `pi-setup.md`; set `adapter.fast=false`, `timeout_s=30` if flaky (python-OBD README). |
| **Avoid** | OBDLink **CX** (Bluetooth *Low Energy*, no serial port → not usable by python-OBD; CANExplorer lists it unsupported for serial ELM327 access); OBDLink **SX** (USB, discontinued, still works as a serial adapter if found used); OBDLink **LX** (Bluetooth; "not iOS compatible" — fine for us, but MX+/EX preferred); no-name ELM327 clones (community advice they drop out/misreport — *not verified here*; the video's creator bought an OBDLink after a wrong cable) | pages above | — |
| Wi-Fi ELM327 adapters | Optional later | python-OBD accepts `socket://host:port` strings (pyserial URL), so these can work in principle | Verify on hardware before recommending |
| Raspberry Pi (phase 2) | Pi 4/5 or Pi Zero 2 W class `[UNVERIFIED sizing]` | Pi needs: microSD (high-endurance) or SSD, case, **12 V→5 V automotive USB power** (switched with ignition or low-drain), optional **RTC module** (Pi has no battery clock), optional supercap/UPS HAT for clean shutdown | Measure idle current; test cold-boot time; test power-loss recovery of SQLite DB |
| USB cable / OBD extension | optional | extension cable helps placement | ensure all pins pass; keep clear of pedals |
| Mounts | phone mount; laptop stand/passenger seat use | — | Safety: never operate while driving |

**Probe procedure on first car session (agent builds `probe` CLI in M1):** print adapter ID, protocol id/name, voltage, supported PIDs with python-OBD names, 20 queries per core PID with latency stats, achieved PIDs/s, VIN support, STATUS decode. Save as `.obdcap` + JSON report.

---

## 21. Open questions for Hieu (answers unblock M1–M5; M0 does not depend on them)
1. **Vehicle:** year / make / model / engine / transmission / fuel type (gas or diesel) / tank size. (Must be 1996+.) Do you know whether it has a MAF sensor? (We'll discover it, but it affects the expected fuel method.)
2. **Adapter:** do you already own one? If not, OK with **OBDLink EX (USB)** for the Mac, and later **MX+** or EX again for the Pi? Which Mac (Apple Silicon/Intel; USB-C only?) and macOS version?
3. **Where it runs:** laptop first (confirm: Mac), later Raspberry Pi in the car — which Pi model if you already have one, and how will the phone connect (phone hotspot vs Pi Wi-Fi AP)?
4. **Service manual:** do you have a PDF? Is it text-searchable or scanned images (needs OCR)? Roughly how many pages? (We never bundle it.)
5. **Tires and odometer:** stock tire size, current tire size, current odometer reading and when you want the anchor date.
6. **Emissions readiness rule:** which jurisdiction/inspection applies to you (California BAR rules are the only ones verified in this spec; others become a custom rule set)?
7. **Clear codes:** do you want the Mode 04 clear-codes feature enabled at all (default off)?
8. **Repo:** GitHub account/org and repo name, public or private? **License choice:** MIT with python-OBD as a dependency (default) or GPL-2.0-or-later (§3.2)?
9. **Units:** miles/gallons/°F/psi default OK?
10. **Optional features:** want semantic manual search with an LLM/embedding provider (needs an API key; manual text would be sent to that provider)? Want the 3D visual stretch (S1)?
11. **Phone:** iPhone or Android (affects PWA/test plan)? 
12. **Intervals:** are you OK entering maintenance intervals manually from the manual (the app will not suggest them)?

---

## 22. Risks and mitigations
| Risk | Mitigation |
|---|---|
| ECU is slow / supports few PIDs (90s car) | Measure, don't assume; tiered scheduler; "dashboard-only-visible" polling; SPEED always ≥ 1 Hz |
| macOS + Bluetooth serial flaky with python-OBD | Prefer USB EX on the Mac; Bluetooth on Pi/Linux; Wi-Fi `socket://` fallback; document |
| python-OBD pre-1.0 API changes, GPL-2.0-only | Pin `obd>=0.7.3,<0.8`; isolate in one module; licensing plan §3.2 |
| Odometer drift (tire, gaps, key-off movement) | Show uncertainty, factors, calibrate often; ECU odometer PID if available |
| MAF-based MPG error / no MAF | Method + confidence shown; speed-density fallback; fill-up calibration; PID 5E |
| Scanned manual with no text | OCR-needed detection + instructions; optional ocrmypdf step |
| Large manual indexing time | Background, resumable; index on laptop and copy to Pi |
| Pi power loss corrupts DB | WAL + `synchronous=NORMAL`, frequent flushes, backups, optional supercap |
| Phone browser tab sleeps in background | Reconnect WS + re-sync snapshot on visibility change; Pi keeps logging regardless |
| Wrongly implying diagnosis / pass-fail | Copy review (hints, "verify in manual", "does not guarantee") — tested in UI snapshot tests |
| Accidental writes to the car | §16 allow-list, wire-log test, gated clear |
| Copyright of manuals / data | User-supplied, local-only, gitignored; OBDex CC0 data credited |

---

## Appendix A — Sources checked (2026-12-07)
| Topic | Source | Used for |
|---|---|---|
| python-OBD docs | https://python-obd.readthedocs.io/en/latest/ (Connections, Async Connections, Command Tables, Responses, Custom Commands) and source files `obd/obd.py`, `obd/elm327.py`, `obd/asynchronous.py`, `obd/commands.py`, `obd/decoders.py` (github.com/brendan-w/python-OBD, master) | API (`OBD(...)` args, `query`, `status` states, `supported_commands`, `protocol_id` table, `Async` semantics, `STATUS` test names, DTC decode, command names incl. `AMBIANT_AIR_TEMP`, `STATUS_DRIVE_CYCLE`, `GET_DTC`, `GET_CURRENT_DTC`, `CLEAR_DTC`, `FUEL_RATE`, `ELM_VOLTAGE`; no A6 odometer, no Mode 0A), init AT sequence, `AT SH` header, `serial_for_url` |
| python-OBD package | https://pypi.org/pypi/obd/json (v0.7.3, 2025-04-07; license GPL-2.0-only; requires pyserial 3.*, pint 0.24.*; Python ≥3.9; README: Bluetooth issues → `fast=False, timeout=30`) | version, license, BT tip |
| OBD-II PIDs & formulas | https://en.wikipedia.org/wiki/OBD-II_PIDs | Services/modes, PID scaling formulas, A6 odometer, 1996 mandate / J1962 connector |
| MPG from MAF / speed-density | https://github.com/oesmith/obdgpslogger/blob/master/doc/mpg-calculation (quoting Bruce Lightner, mp3car thread); https://www.lightner.net/obd2guru/IMAP_AFcalc.html; Fuelly forum thread quoting the same | 710.7 formula, constants, IMAP/VE formula |
| MAF-based accuracy | https://hemdata.com/products/dawn/enews/fuel-economy-using-obd/ | 2.8 % mean / 5.1 % σ difference, 10 % single-vehicle error note, intermittent 0 g/s MAF |
| Air–fuel ratio | https://en.wikipedia.org/wiki/Air%E2%80%93fuel_ratio ; https://afdc.energy.gov/fuels/fuel_properties.php | Stoich gasoline 14.7:1; lean-burn engines exist; E10 pump gasoline |
| OBDLink adapters | https://www.obdlink.com/products/obdlink-ex/ , /obdlink-mxp/ , /obdlink-sx/ ; https://support.obdlink.com/support/solutions/articles/43000754740-can-i-use-obdwiz-on-a-macos-device- ; https://support.obdlink.com/support/solutions/articles/43000795654-resolve-obdlink-ex-adapter-driver-issues ; https://www.scantool.net/faqs/ | Specs, prices, protocols, platforms, FTDI driver, Mac notes |
| FTDI drivers | https://ftdichip.com/drivers/vcp-drivers/ | macOS VCP driver 1.6.0 (2026-03-06), Linux in-kernel |
| Mac/Bluetooth reports | https://github.com/brendan-w/python-OBD/issues/248 , /issues/182 ; CANExplorer interfaces doc (https://akj7.github.io/CANExplorer/reference/interfaces/) | macOS BT problems; `/dev/cu.OBDLinkMXP-STN-SPP`; `rfcomm` on Linux; CX (BLE) unsupported for serial |
| Web Bluetooth | https://caniuse.com/web-bluetooth | Safari/iOS unsupported |
| Emulators | https://github.com/Ircama/ELM327-emulator ; https://pypi.org/project/ELM327-emulator/ (CC-BY-NC-SA-4.0) | optional dev tool, license limit |
| DTC data | https://github.com/foerbsnavi/OBDex (data CC0-1.0, code MIT; 9,533 generic codes) and its `generic.min.json` (fetched; inspected `P0420` entry shape) ; alternatives: mytrile/obd-trouble-codes (MIT), Wal33D/dtc-database (MIT) | Generic DTC descriptions |
| Readiness rules | https://bar.ca.gov/obd-test-reference ("Readiness monitor standards") | Allowed incomplete monitors by MY/fuel |
| PyPI license/version checks | fastapi 0.165.2 (MIT), uvicorn 0.56.0, pydantic 2.14.4, pdfplumber 0.11.11 (MIT), pypdf 7.3.0 (BSD-3), **pymupdf 2.2 (AGPL-3.0/commercial)**, pytest 9.2.0, ruff 0.17.6, mypy 2.4.1, ocrmypdf 17.15.1 (MPL-2.0), pypdfium2 5.15.2 | stack |
| FTS5 | https://sqlite.org/fts5.html | virtual tables, external-content tables, `bm25()`/`snippet()` |
| FastAPI WebSockets | https://fastapi.tiangolo.com/advanced/websockets/ | WS pattern, `websockets` dependency |
| GitHub Actions | releases API for checkout v7.0.1, setup-node v7.2.0, setup-python v7.1.0, setup-uv v10.4.2, upload-artifact v7.0.2 | CI pins |
| Video transcript | https://www.youtube.com/watch?v=NKfzPgoUh2Q (transcript read in full) | Feature list |

**Not verified (tagged in text):** exact PIDs/s on 90s ECUs; ISO 9141 init time; Toyota-specific behaviors; Geolocation secure-context note; OpenAI-compatible embeddings API shape; ocrmypdf flag names; avahi/mDNS and Pi sizing; fuel-trim-adjusted MAF; all `[HEURISTIC]` thresholds.

## Appendix B — Standard PID cheat-sheet (Mode 01; formulas from Wikipedia OBD-II PIDs; python-OBD name; default tier)
| PID | python-OBD key | Meaning | Formula → canonical unit | Tier |
|---|---|---|---|---|
| 01 | `STATUS` | MIL, DTC count, monitor readiness | bit-encoded (python-OBD `Status`) | D (+ on demand) |
| 03 | `FUEL_STATUS` | open/closed loop | enum strings | C |
| 04 | `ENGINE_LOAD` | calculated load | 100A/255 → % | B |
| 05 | `COOLANT_TEMP` | ECT | A−40 → °C | B |
| 06/07 | `SHORT_FUEL_TRIM_1` / `LONG_FUEL_TRIM_1` | trims bank 1 | (python-OBD decodes) → % | B |
| 0B | `INTAKE_PRESSURE` | MAP | A → kPa | B |
| 0C | `RPM` | engine speed | (256A+B)/4 → rpm | A |
| 0D | `SPEED` | vehicle speed | A → km/h | A |
| 0F | `INTAKE_TEMP` | IAT | A−40 → °C | B/C |
| 10 | `MAF` | air flow | (256A+B)/100 → g/s | B |
| 11 | `THROTTLE_POS` | throttle | 100A/255 → % | B |
| 14–1B | `O2_B1S1`… | O2 voltages | → V | B/C |
| 1F | `RUN_TIME` | time since start | 256A+B → s | C |
| 2F | `FUEL_LEVEL` | tank level | 100A/255 → % | C |
| 30 | `WARMUPS_SINCE_DTC_CLEAR` | warm-ups since clear | A → count | D |
| 31 | `DISTANCE_SINCE_DTC_CLEAR` | distance since clear | 256A+B → km | D |
| 33 | `BAROMETRIC_PRESSURE` | baro | A → kPa | C |
| 41 | `STATUS_DRIVE_CYCLE` | monitors this drive cycle | bit-encoded | D |
| 42 | `CONTROL_MODULE_VOLTAGE` | ECU voltage | (256A+B)/1000 → V | C |
| 46 | `AMBIANT_AIR_TEMP` (sic) | ambient | A−40 → °C | C |
| 5C | `OIL_TEMP` | oil temp | A−40 → °C | B |
| 5E | `FUEL_RATE` | engine fuel rate | (256A+B)/20 → L/h | B |
| A6 | *(custom)* | odometer | (A·2²⁴+B·2¹⁶+C·2⁸+D)/10 → km | D |
| — | `ELM_VOLTAGE` | adapter-measured voltage (`AT RV`) | → V | C |
| Mode 03 / 07 | `GET_DTC` / `GET_CURRENT_DTC` | stored / pending DTCs | 2-byte DTC decode | on demand |
| Mode 04 | `CLEAR_DTC` | **guarded** | — | on demand |
| Mode 09 PID 02 | `VIN` | VIN | ASCII | once |

## Appendix C — Copy-paste repo files
The following are also provided as real files under `repo-templates/` next to this spec: `.gitignore`, `LICENSE` (MIT), `.github/workflows/ci.yml`, `.github/dependabot.yml`, `.cursor/rules/*.mdc`. The agent should copy them into the new repo in M0 and adjust.
