import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, connectLive } from "./api";
import { Gauge } from "./Gauge";
import { activeHotspots } from "./hotspots";
import { useGarage } from "./store";
import { VehicleCard, type VehicleImage } from "./VehicleCard";
import { confidenceLabel, connectionLabel, formatDistance, formatMpg, modeLabel, type UnitPrefs } from "./units";

function openDialog(id: string) {
  const dialog = document.getElementById(id);
  if (dialog instanceof HTMLDialogElement) dialog.showModal();
}

function closeDialog(id: string) {
  const dialog = document.getElementById(id);
  if (dialog instanceof HTMLDialogElement) dialog.close();
}

const NAV = [
  ["dashboard", "Dashboard"],
  ["trips", "Trips"],
  ["maintenance", "Maintenance"],
  ["diagnostics", "Diagnostics"],
  ["manual", "Manual"],
  ["offroad", "Off-road"],
  ["settings", "Settings"],
] as const;

type Page = (typeof NAV)[number][0];

export function App() {
  const apply = useGarage((s) => s.apply);
  const page = useHashPage();
  useEffect(() => connectLive(apply), [apply]);
  useEffect(() => {
    const title = NAV.find(([id]) => id === page)?.[1] ?? "Dashboard";
    document.title = `${title} | obd2-garage`;
  }, [page]);

  return (
    <div className="shell">
      <a className="skip-link" href="#content">
        Skip to content
      </a>
      <Topbar />
      <PrimaryNav page={page} />
      <main id="content" className="page" tabIndex={-1}>
        <DrivingNotice />
        {page === "dashboard" && <Dashboard />}
        {page === "trips" && <Trips />}
        {page === "maintenance" && <Maintenance />}
        {page === "diagnostics" && <Diagnostics />}
        {page === "manual" && <Manual />}
        {page === "offroad" && <Offroad />}
        {page === "settings" && <Settings />}
      </main>
    </div>
  );
}

function PrimaryNav({ page }: { page: Page }) {
  const ref = useRef<HTMLElement>(null);
  const [edges, setEdges] = useState({ left: false, right: false });
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const update = () => {
      const nav = el.getBoundingClientRect();
      let clipLeft = 0;
      let clipRight = 0;
      for (const link of el.querySelectorAll("a")) {
        const box = link.getBoundingClientRect();
        if (box.left < nav.left - 0.5 && box.right > nav.left) {
          clipLeft = Math.max(clipLeft, box.right - nav.left);
        }
        if (box.right > nav.right + 0.5 && box.left < nav.right) {
          clipRight = Math.max(clipRight, nav.right - box.left);
        }
      }
      el.style.setProperty("--clip-left", `${clipLeft}px`);
      el.style.setProperty("--clip-right", `${clipRight}px`);
      const fade =
        clipLeft > 0 && clipRight > 0 ? "both" : clipLeft > 0 ? "left" : clipRight > 0 ? "right" : "none";
      el.dataset.fade = fade;
      setEdges({ left: clipLeft > 0, right: clipRight > 0 });
    };
    const current = el.querySelector('[aria-current="page"]');
    if (current instanceof HTMLElement) {
      const max = el.scrollWidth - el.clientWidth;
      const center = current.offsetLeft + current.offsetWidth / 2 - el.clientWidth / 2;
      el.scrollLeft = Math.max(0, Math.min(max, center));
    }
    update();
    el.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    return () => {
      el.removeEventListener("scroll", update);
      window.removeEventListener("resize", update);
    };
  }, [page]);
  return (
    <div className="nav-wrap">
      <button
        type="button"
        className="nav-nudge"
        aria-label="Earlier tabs"
        hidden={!edges.left}
        onClick={() => ref.current?.scrollBy({ left: -180, behavior: "smooth" })}
      >
        ‹
      </button>
      <nav ref={ref} className="nav" aria-label="Primary">
        {NAV.map(([id, label]) => (
          <a key={id} href={`#${id}`} aria-current={page === id ? "page" : undefined}>
            {label}
          </a>
        ))}
      </nav>
      <button
        type="button"
        className="nav-nudge next"
        aria-label="Later tabs"
        hidden={!edges.right}
        onClick={() => ref.current?.scrollBy({ left: 180, behavior: "smooth" })}
      >
        ›
      </button>
    </div>
  );
}

function useHashPage(): Page {
  const [page, setPage] = useState<Page>(readHash());
  useEffect(() => {
    const onHash = () => setPage(readHash());
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  return page;
}

function readHash(): Page {
  const hash = location.hash.replace("#", "");
  return NAV.some(([id]) => id === hash) ? (hash as Page) : "dashboard";
}

function Topbar() {
  const connection = useGarage((s) => s.connection);
  const mode = useGarage((s) => s.mode);
  const hint = useGarage((s) => s.hint);
  const derived = useGarage((s) => s.derived);
  const units = useGarage((s) => s.units);
  const truck = useTruck();
  const ok = connection === "CAR_CONNECTED";
  return (
    <header className="topbar">
      <div className="brand">
        <div className="brand-copy">
          <strong>{truck.title}</strong>
          <span>{truck.subtitle}</span>
          {hint ? <span>{hint}</span> : null}
        </div>
      </div>
      <div className="pills">
        <span className={ok ? "pill ok" : connection === "RECONNECTING" ? "pill live" : "pill warn"}>
          <span className="dot" aria-hidden="true" />
          {connectionLabel(connection)}
        </span>
        {mode === "live" && !ok && (
          <button type="button" onClick={() => void api("/api/connection/retry", { method: "POST" })}>
            Try again
          </button>
        )}
        <span className="pill live">{modeLabel(mode)}</span>
        <span className="pill odo">
          {derived.learning
            ? "Odometer not set"
            : `Odo ${formatDistance(derived.odometer_km_est, units, derived.uncertainty_km)}`}
        </span>
      </div>
    </header>
  );
}

type Truck = {
  color: string;
  title: string;
  subtitle: string;
  image: VehicleImage | null;
  lit: string[];
};

function useTruck(): Truck {
  const [truck, setTruck] = useState<Truck>({
    color: "#1B4E8C",
    title: "2024 Maverick hybrid",
    subtitle: "Atlas Blue Metallic · 2.5L hybrid",
    image: null,
    lit: [],
  });
  const notice = useGarage((s) => s.notice);
  useEffect(() => {
    void Promise.all([
      api<{
        vehicle: {
          name?: string;
          appearance?: { paint_hex?: string; paint_name?: string };
          powertrain?: { hybrid?: boolean };
          image?: VehicleImage | null;
        };
      }>("/api/vehicle"),
      api<{ items: { category?: string; status?: string }[] }>("/api/maintenance"),
      api<{ codes: { code?: string }[] }>("/api/dtc"),
    ]).then(([vehicleBody, maintenanceBody, dtcBody]) => {
      const vehicle = vehicleBody.vehicle;
      const paint = vehicle.appearance?.paint_hex ?? "#1B4E8C";
      const hybrid = vehicle.powertrain?.hybrid !== false;
      const paintName = vehicle.appearance?.paint_name ?? "Atlas Blue Metallic";
      const categories = maintenanceBody.items
        .filter((item) => item.status === "due" || item.status === "due_soon" || item.status === "overdue")
        .map((item) => item.category ?? "")
        .filter(Boolean);
      const codes = dtcBody.codes.map((row) => row.code ?? "").filter(Boolean);
      const hotspots = vehicle.image?.hotspots ?? [];
      setTruck({
        color: paint,
        title: vehicle.name ?? "2024 Maverick hybrid",
        subtitle: hybrid ? `${paintName} · 2.5L hybrid` : paintName,
        image: vehicle.image ?? null,
        lit: activeHotspots(hotspots, { categories, text: "", codes }),
      });
    });
  }, []);
  const lit = activeHotspots(truck.image?.hotspots ?? [], {
    categories: [],
    text: notice ?? "",
    codes: [],
  });
  const merged = [...new Set([...truck.lit, ...lit])];
  return { ...truck, lit: merged };
}

function DrivingNotice() {
  useEffect(() => {
    const dialog = document.getElementById("drive-warning");
    if (!(dialog instanceof HTMLDialogElement) || sessionStorage.getItem("obd2-drive-ok")) return;
    dialog.showModal();
    const onClose = () => sessionStorage.setItem("obd2-drive-ok", "1");
    dialog.addEventListener("close", onClose);
    return () => dialog.removeEventListener("close", onClose);
  }, []);
  return (
    <dialog id="drive-warning" aria-labelledby="drive-title">
      <h1 id="drive-title">Don't use this while driving</h1>
      <p>
        Mount the screen and let a passenger operate it. Hints are not diagnoses. Your factory
        manual is the source of truth. The app is read-only toward the vehicle except for an
        explicit clear-codes action.
      </p>
      <form method="dialog">
        <button className="primary" value="ok">
          I understand
        </button>
      </form>
    </dialog>
  );
}

const HERO = [
  ["RPM", "Engine RPM"],
  ["SPEED", "Vehicle speed"],
  ["COOLANT_TEMP", "Coolant"],
] as const;

const GAUGE_SKIP = new Set(["STATUS", "STATUS_DRIVE_CYCLE"]);

function useNow(): number {
  const [now, setNow] = useState(0);
  useEffect(() => {
    const tick = () => setNow(Date.now());
    tick();
    const id = window.setInterval(tick, 1000);
    return () => window.clearInterval(id);
  }, []);
  return now;
}

function economyLine(
  derived: { engine_off: boolean; mpg_trip: number | null; mpg_method: string | null; confidence: string | null },
  units: UnitPrefs,
): string {
  const trip =
    derived.mpg_trip == null
      ? null
      : `${formatMpg(derived.mpg_trip, units)} this trip (${confidenceLabel(derived.confidence)})`;
  if (derived.engine_off) {
    const electric = "Engine off — electric. Instant economy stays hidden so it does not read 0 mpg";
    return trip ? `${trip} · ${electric}` : electric;
  }
  return trip ?? "fuel economy unavailable";
}

function Dashboard() {
  const now = useNow();
  const truck = useTruck();
  const connection = useGarage((s) => s.connection);
  const pids = useGarage((s) => s.pids);
  const live = useGarage((s) => s.live);
  const history = useGarage((s) => s.history);
  const units = useGarage((s) => s.units);
  const derived = useGarage((s) => s.derived);
  const notice = useGarage((s) => s.notice);
  const known = new Set(pids.map((pid) => pid.key));
  const offline = connection !== "CAR_CONNECTED";
  const rest = pids.filter(
    (pid) =>
      !HERO.some(([key]) => key === pid.key) &&
      pid.in_catalog &&
      !GAUGE_SKIP.has(pid.key) &&
      live[pid.key]?.v != null,
  );
  return (
    <section aria-labelledby="dash-title">
      <VehicleCard
        title={truck.title}
        subtitle={truck.subtitle}
        connection={connection}
        connected={connection === "CAR_CONNECTED"}
        color={truck.color}
        image={truck.image}
        lit={truck.lit}
      />
      <h1 id="dash-title">Dashboard</h1>
      {notice && (
        <p className="banner warn" role="status">
          {notice}. Worth checking in the manual. This is a hint, not a failed part.
        </p>
      )}
      <div className="hero">
        {HERO.map(([key, label]) => (
          <Gauge
            key={key}
            big
            pid={key}
            label={
              key === "RPM" && derived.engine_off
                ? "Gasoline engine"
                : known.has(key) || live[key]
                  ? label
                  : `${label} (not supported)`
            }
            value={key === "RPM" && derived.engine_off ? "Engine off" : (live[key]?.v ?? null)}
            updatedAt={live[key]?.t ?? null}
            now={now}
            periodS={pids.find((pid) => pid.key === key)?.period_s ?? 0.5}
            history={history[key] ?? []}
            units={units}
            offline={offline}
          />
        ))}
      </div>
      <p className="banner">
        Trip {formatDistance(derived.trip_km, units)} · {economyLine(derived, units)}
        {derived.learning ? " · enter the odometer in Settings to start the mileage estimate" : ""}
      </p>
      <div className="grid">
        {rest.map((pid) => (
          <Gauge
            key={pid.key}
            pid={pid.key}
            label={pid.name}
            value={
              derived.engine_off && (pid.key === "FUEL_RATE" || pid.key === "MAF")
                ? "Engine off"
                : (live[pid.key]?.v ?? null)
            }
            updatedAt={live[pid.key]?.t ?? null}
            now={now}
            periodS={pid.period_s}
            history={history[pid.key] ?? []}
            units={units}
            offline={offline}
          />
        ))}
      </div>
    </section>
  );
}

function Trips() {
  const units = useGarage((s) => s.units);
  const mode = useGarage((s) => s.mode);
  const [rows, setRows] = useState<Record<string, unknown>[]>([]);
  const [showPractice, setShowPractice] = useState(mode !== "live");
  useEffect(() => {
    const query = showPractice ? "?include_practice=true" : "";
    void api<{ trips: Record<string, unknown>[] }>(`/api/trips${query}`).then((body) => setRows(body.trips));
  }, [showPractice]);
  return (
    <section>
      <h1>Trips</h1>
      <p className="footer-note">Practice trips from the simulator stay out of lifetime stats.</p>
      {mode === "live" && (
        <label className="choice">
          <input type="checkbox" checked={showPractice} onChange={(event) => setShowPractice(event.target.checked)} />
          Show practice trips
        </label>
      )}
      {rows.length === 0 && <p>No trips yet. The current drive appears after the engine is seen running.</p>}
      {rows.map((trip) => {
        const practice = String(trip.data_source) !== "live";
        return (
          <article className="card" key={String(trip.id)}>
            <strong>{practice ? "Practice trip" : "Trip"} {String(trip.id)}</strong>
            <p>
              {formatDistance(Number(trip.distance_km ?? 0), units)} · {String(trip.status)}
            </p>
          </article>
        );
      })}
    </section>
  );
}

function serviceLabel(status: string): string {
  if (status === "manual_only") return "Interval not stored";
  if (status === "unknown_last_service") return "No service logged";
  if (status === "due_soon") return "Due soon";
  if (status === "overdue" || status === "due") return "Due";
  return "On schedule";
}

function Maintenance() {
  const units = useGarage((s) => s.units);
  const [items, setItems] = useState<Record<string, unknown>[]>([]);
  const load = () => {
    void api<{ items: Record<string, unknown>[] }>("/api/maintenance").then((body) => setItems(body.items));
  };
  useEffect(load, []);
  async function logService(event: FormEvent<HTMLFormElement>, itemId: number) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const date = String(data.get("date") ?? "");
    const miles = Number(data.get("miles"));
    await api(`/api/maintenance/items/${itemId}/events`, {
      method: "POST",
      body: JSON.stringify({
        odometer_miles: Number.isFinite(miles) ? miles : undefined,
        performed_at: date ? Date.parse(`${date}T12:00:00`) : undefined,
      }),
    });
    event.currentTarget.reset();
    load();
  }
  return (
    <section>
      <h1>Maintenance</h1>
      <p className="footer-note">
        Oil for this hybrid is capped at 10,000 miles or 12 months in the owner's manual (pages 313 and 460).
        Other items stay blank until that manual states a mileage. Nothing here is sent to the truck.
      </p>
      {items.map((item) => {
        const miles =
          item.interval_km == null
            ? null
            : units.distance === "km"
              ? `${Math.round(Number(item.interval_km)).toLocaleString("en-US")} km`
              : `${Math.round(Number(item.interval_km) / 1.609344).toLocaleString("en-US")} mi`;
        const months = item.interval_months == null ? null : `${String(item.interval_months)} months`;
        const interval = [miles, months].filter(Boolean).join(" or ");
        const lastMiles = item.last_odometer_km == null ? null : formatDistance(Number(item.last_odometer_km), units);
        return (
          <article className="card" key={String(item.id)}>
            <div className="row">
              <strong>{String(item.name)}</strong>
              <span className={`status-${String(item.status)}`}>{serviceLabel(String(item.status))}</span>
            </div>
            {interval ? <p>Change by {interval}.</p> : <p>No mileage is stored for this item. Copy one from your manual if you want a reminder.</p>}
            {item.notes ? <p className="footer-note">{String(item.notes)}</p> : null}
            {item.oil_life_label ? (
              <p>
                {item.oil_life_pct == null
                  ? String(item.oil_life_label)
                  : `Oil life about ${Math.round(Number(item.oil_life_pct))}%. ${String(item.oil_life_label)}`}
              </p>
            ) : null}
            {lastMiles ? <p>Last logged at {lastMiles}.</p> : null}
            <form className="row" onSubmit={(event) => void logService(event, Number(item.id))}>
              <label>
                Date
                <input name="date" type="date" required />
              </label>
              <label>
                Odometer (miles)
                <input name="miles" inputMode="decimal" required />
              </label>
              <button type="submit">Log service</button>
            </form>
          </article>
        );
      })}
    </section>
  );
}

function Diagnostics() {
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [ready, setReady] = useState<Record<string, unknown> | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function readCodes() {
    setError(null);
    try {
      setReport(await api("/api/dtc/read", { method: "POST" }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Read failed");
    }
  }
  async function refreshReady() {
    setReady(await api("/api/readiness/refresh", { method: "POST" }));
  }
  const stored = (report?.stored as Record<string, unknown>[] | undefined) ?? [];
  const pending = (report?.pending as Record<string, unknown>[] | undefined) ?? [];
  const mil = report?.mil === true;
  const monitors =
    (ready?.monitors as
      | Record<string, { available: boolean; complete: boolean; label?: string; drive_complete?: boolean | null }>
      | undefined) ?? {};
  const verdict = ready?.verdict as { wording?: string; summary?: string; reference?: string; verdict?: string } | null;
  const monitorRows = Object.entries(monitors);
  const showDrive = monitorRows.some(([, bit]) => typeof bit.drive_complete === "boolean");
  return (
    <section>
      <h1>Diagnostics</h1>
      <div className="row">
        <button className="primary" type="button" onClick={() => void readCodes()}>
          Read codes
        </button>
        <button type="button" onClick={() => void refreshReady()}>
          Refresh readiness
        </button>
        <button type="button" onClick={() => openDialog("clear-codes")}>
          Clear codes…
        </button>
      </div>
      {error && (
        <p className="banner warn" role="alert">
          {error}
        </p>
      )}
      {report && stored.length === 0 && pending.length === 0 && (
        <p role="status">No stored or pending codes · Check engine light: {mil ? "on" : "off"}</p>
      )}
      {stored.map((code) => (
        <CodeCard key={`stored-${String(code.code)}`} code={code} kind="Stored" />
      ))}
      {pending.map((code) => (
        <CodeCard key={`pending-${String(code.code)}`} code={code} kind="Pending" />
      ))}
      {verdict && (
        <article className="card">
          <h2>Readiness</h2>
          <p>{verdict.summary || verdict.wording}</p>
          {monitorRows.length > 0 && (
            <table>
              <caption>Emissions self-checks</caption>
              <thead>
                <tr>
                  <th scope="col">Check</th>
                  <th scope="col">Since codes cleared</th>
                  {showDrive && <th scope="col">This drive</th>}
                </tr>
              </thead>
              <tbody>
                {monitorRows.map(([name, bit]) => (
                  <tr key={name}>
                    <th scope="row">{bit.label || name.replaceAll("_", " ").toLowerCase()}</th>
                    <td>{monitorState(bit.available, bit.complete)}</td>
                    {showDrive && (
                      <td>
                        {typeof bit.drive_complete === "boolean"
                          ? monitorState(bit.available, bit.drive_complete)
                          : "—"}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {verdict.wording && verdict.summary && verdict.wording !== verdict.summary && (
            <details>
              <summary>Details</summary>
              <p>{verdict.wording}</p>
              {verdict.reference && (
                <p>
                  <a href={verdict.reference}>California inspection rule reference</a>
                </p>
              )}
            </details>
          )}
        </article>
      )}
      <ClearDialog />
    </section>
  );
}

function monitorState(available: boolean, complete: boolean): string {
  if (!available) return "Not supported";
  return complete ? "Done" : "Not done";
}

function CodeCard({ code, kind }: { code: Record<string, unknown>; kind: string }) {
  return (
    <article className="card">
      <h2>
        {kind} {String(code.code)} {code.title ? String(code.title) : "Manufacturer-specific or unlisted"}
      </h2>
      <p>{code.description ? String(code.description) : "Search your manual for this code."}</p>
      <p className="footer-note">Hints only — your factory manual is the source of truth.</p>
    </article>
  );
}

function ClearDialog() {
  const [message, setMessage] = useState<string | null>(null);
  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      await api("/api/dtc/clear", {
        method: "POST",
        body: JSON.stringify({
          confirm_text: String(data.get("confirm_text") ?? ""),
          acknowledge_readiness_reset: data.get("acknowledge_readiness_reset") === "on",
          acknowledge_freeze_frame_loss: data.get("acknowledge_freeze_frame_loss") === "on",
        }),
      });
      setMessage("Codes cleared. Readiness monitors were reset.");
      form.closest("dialog")?.close();
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Clear failed");
    }
  }
  return (
    <dialog id="clear-codes" aria-labelledby="clear-title">
      <h1 id="clear-title">Clear trouble codes</h1>
      <p>
        Clearing codes also resets all emissions readiness monitors and erases freeze-frame data.
        The vehicle will not pass a readiness check until the monitors complete again. It does not
        fix the underlying problem and the code may return.
      </p>
      <form onSubmit={(event) => void onSubmit(event)}>
        <label>
          <input type="checkbox" name="acknowledge_readiness_reset" /> I understand readiness monitors will reset
        </label>
        <label>
          <input type="checkbox" name="acknowledge_freeze_frame_loss" /> I understand freeze-frame data will be erased
        </label>
        <label htmlFor="confirm_text">
          Type CLEAR
          <input id="confirm_text" name="confirm_text" autoComplete="off" autoCapitalize="characters" />
        </label>
        {message && <p role="alert">{message}</p>}
        <div className="row">
          <button type="button" onClick={() => closeDialog("clear-codes")} autoFocus>
            Cancel
          </button>
          <button className="danger" type="submit">
            Clear codes
          </button>
        </div>
      </form>
    </dialog>
  );
}

type ManualRow = {
  id: number;
  status: string;
  title?: string | null;
  pages_done?: number | null;
  page_count?: number | null;
  error?: string | null;
};

function indexing(row: ManualRow | null): boolean {
  return row?.status === "indexing" || row?.status === "new";
}

function pageLabel(start: unknown, end: unknown, printed?: unknown): string {
  const shown = Number(printed);
  const a = Number(start);
  const b = Number(end);
  if (Number.isFinite(shown) && shown > 0) {
    return `page ${shown}`;
  }
  if (!Number.isFinite(a)) return "page";
  if (!Number.isFinite(b) || a === b) return `page ${a}`;
  return `pages ${a}–${b}`;
}

function Manual() {
  const [q, setQ] = useState("hub nut torque");
  const [manuals, setManuals] = useState<ManualRow[] | null>(null);
  const [active, setActive] = useState<ManualRow | null>(null);
  const [results, setResults] = useState<Record<string, unknown>[] | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [watch, setWatch] = useState(0);
  const [viewer, setViewer] = useState<{
    page: number;
    heading: string;
    zoom: number;
    printed: number | null;
  } | null>(null);
  const ready = active?.status === "ready";
  const pageCount = active?.page_count ?? 0;
  useEffect(() => {
    let stop = false;
    let timer = 0;
    const tick = async () => {
      try {
        const body = await api<{ manuals: ManualRow[] }>("/api/manual");
        if (stop) return;
        setManuals(body.manuals);
        const latest = body.manuals[0] ?? null;
        const live =
          latest && indexing(latest)
            ? await api<ManualRow>(`/api/manual/${latest.id}/status`)
            : latest;
        if (stop) return;
        setActive(live);
        if (indexing(live)) timer = window.setTimeout(() => void tick(), 700);
      } catch (err) {
        if (!stop) setNote(err instanceof Error ? err.message : "Could not load manuals");
      }
    };
    void tick();
    return () => {
      stop = true;
      window.clearTimeout(timer);
    };
  }, [watch]);
  async function upload(file: File) {
    const body = new FormData();
    body.append("file", file);
    const response = await fetch("/api/manual", { method: "POST", body });
    const payload = (await response.json()) as { id?: number; error?: { message?: string } };
    if (!response.ok || !payload.id) {
      setNote(payload.error?.message ?? "Upload failed");
      return;
    }
    setResults(null);
    setViewer(null);
    setNote(null);
    setActive({ id: payload.id, status: "indexing", pages_done: 0, page_count: null });
    setWatch((value) => value + 1);
  }
  async function search(event: FormEvent) {
    event.preventDefault();
    if (!ready || active == null) return;
    const body = await api<{ results: Record<string, unknown>[] }>(
      `/api/manual/${active.id}/search?q=${encodeURIComponent(q)}`,
    );
    setResults(body.results);
  }
  const done = active?.pages_done ?? 0;
  const total = active?.page_count ?? 0;
  return (
    <section>
      <h1>Service manual</h1>
      <p className="footer-note">Your PDF stays on this machine. Verify every hit against the original page.</p>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          const input = event.currentTarget.elements.namedItem("pdf");
          const file = input instanceof HTMLInputElement ? input.files?.[0] : undefined;
          if (file) void upload(file);
        }}
      >
        <label htmlFor="pdf">
          Add a PDF
          <input id="pdf" name="pdf" type="file" accept="application/pdf" />
        </label>
        <button type="submit">Index PDF</button>
      </form>
      {manuals !== null && manuals.length === 0 && !indexing(active) && (
        <p role="status">No manual indexed yet — add a PDF above</p>
      )}
      {indexing(active) && (
        <div role="status" aria-live="polite">
          <p>
            <span className="spinner" aria-hidden="true" />
            {total > 0 ? `Indexing ${done} / ${total} pages` : "Indexing…"}
          </p>
          {total > 0 && <progress value={done} max={total} aria-label="Indexing progress" />}
        </div>
      )}
      {active?.status === "needs_ocr" || active?.status === "error" ? (
        <p role="status">{active.error ?? active.status}</p>
      ) : null}
      {note && <p role="status">{note}</p>}
      <search>
        <form onSubmit={(event) => void search(event)} aria-labelledby="search-title">
          <h2 id="search-title">Search</h2>
          <label htmlFor="q">
            Query
            <input id="q" value={q} onChange={(event) => setQ(event.target.value)} />
          </label>
          <button type="submit" disabled={!ready}>
            Search
          </button>
        </form>
      </search>
      {results !== null && results.length === 0 && <p role="status">No matches</p>}
      {results?.map((hit) => (
        <button
          type="button"
          className="card result"
          key={String(hit.chunk_id)}
          onClick={() =>
            setViewer({
              page: Number(hit.page_start) || 1,
              heading: String(hit.heading || "Section"),
              zoom: 1,
              printed: Number(hit.printed_page) || null,
            })
          }
        >
          <strong>{String(hit.heading || "Section")}</strong>
          <p>{pageLabel(hit.page_start, hit.page_end, hit.printed_page)}</p>
          <Snippet html={String(hit.snippet_html ?? "")} />
        </button>
      ))}
      {viewer && active && (
        <PageDialog
          manualId={active.id}
          pageCount={pageCount}
          viewer={viewer}
          onChange={setViewer}
          onClose={() => setViewer(null)}
        />
      )}
    </section>
  );
}

function PageDialog({
  manualId,
  pageCount,
  viewer,
  onChange,
  onClose,
}: {
  manualId: number;
  pageCount: number;
  viewer: { page: number; heading: string; zoom: number; printed: number | null };
  onChange: (next: { page: number; heading: string; zoom: number; printed: number | null }) => void;
  onClose: () => void;
}) {
  useEffect(() => {
    let stop = false;
    void api<{ heading?: string; printed_page?: number }>(
      `/api/manual/${manualId}/locate?page=${viewer.page}`,
    ).then((body) => {
      if (stop) return;
      const heading = body.heading || viewer.heading;
      const printed = typeof body.printed_page === "number" ? body.printed_page : viewer.printed;
      if (heading !== viewer.heading || printed !== viewer.printed) {
        onChange({ ...viewer, heading, printed });
      }
    });
    return () => {
      stop = true;
    };
  }, [manualId, onChange, viewer]);
  useEffect(() => {
    const dialog = document.getElementById("manual-page");
    if (!(dialog instanceof HTMLDialogElement)) return;
    if (!dialog.open) dialog.showModal();
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "ArrowLeft") onChange({ ...viewer, page: Math.max(1, viewer.page - 1) });
      if (event.key === "ArrowRight") {
        const cap = pageCount > 0 ? pageCount : viewer.page + 1;
        onChange({ ...viewer, page: Math.min(cap, viewer.page + 1) });
      }
    };
    dialog.addEventListener("keydown", onKey);
    const onDialogClose = () => onClose();
    dialog.addEventListener("close", onDialogClose);
    return () => {
      dialog.removeEventListener("keydown", onKey);
      dialog.removeEventListener("close", onDialogClose);
    };
  }, [viewer, pageCount, onChange, onClose]);
  return (
    <dialog id="manual-page" aria-labelledby="page-view-title">
      <h2 id="page-view-title">{viewer.heading}</h2>
      <p>
        {viewer.printed && viewer.printed !== viewer.page
          ? `Printed page ${viewer.printed}`
          : `Page ${viewer.page}`}
      </p>
      <div className="row">
        <button
          type="button"
          onClick={() => onChange({ ...viewer, page: Math.max(1, viewer.page - 1) })}
          disabled={viewer.page <= 1}
        >
          Previous page
        </button>
        <button
          type="button"
          onClick={() => {
            const cap = pageCount > 0 ? pageCount : viewer.page + 1;
            onChange({ ...viewer, page: Math.min(cap, viewer.page + 1) });
          }}
          disabled={pageCount > 0 && viewer.page >= pageCount}
        >
          Next page
        </button>
        <button type="button" onClick={() => onChange({ ...viewer, zoom: Math.min(2.5, viewer.zoom + 0.5) })}>
          Zoom in
        </button>
        <button type="button" onClick={() => onChange({ ...viewer, zoom: Math.max(0.75, viewer.zoom - 0.5) })}>
          Zoom out
        </button>
        <button type="button" onClick={() => onChange({ ...viewer, zoom: 1 })}>
          Fit width
        </button>
        <a href={`/api/manual/${manualId}/file#page=${viewer.page}`} target="_blank" rel="noreferrer">
          Open PDF at this page
        </a>
        <button
          type="button"
          autoFocus
          onClick={() => {
            const dialog = document.getElementById("manual-page");
            if (dialog instanceof HTMLDialogElement) dialog.close();
          }}
        >
          Close
        </button>
      </div>
      <div className="page-scroll">
        <img
          className="page-view"
          alt={`Manual page ${viewer.page}`}
          src={`/api/manual/${manualId}/page/${viewer.page}.png?scale=2`}
          style={{ width: `${viewer.zoom * 100}%` }}
        />
      </div>
    </dialog>
  );
}

function Snippet({ html }: { html: string }) {
  const bold = html.split(/(<\/?b>)/g);
  const nodes: { text: string; strong: boolean }[] = [];
  let strong = false;
  for (const part of bold) {
    if (part === "<b>") {
      strong = true;
      continue;
    }
    if (part === "</b>") {
      strong = false;
      continue;
    }
    nodes.push({ text: part, strong });
  }
  return (
    <p>
      {nodes.map((part, index) =>
        part.strong ? <strong key={index}>{part.text}</strong> : <span key={index}>{part.text}</span>,
      )}
    </p>
  );
}

function Offroad() {
  const [lists, setLists] = useState<Record<string, unknown>[]>([]);
  useEffect(() => {
    void api<{ checklists: Record<string, unknown>[] }>("/api/checklists").then((body) => setLists(body.checklists));
  }, []);
  return (
    <section>
      <h1>Off-road</h1>
      <p className="footer-note">Starter lists only. Edit them for your vehicle. No pressures are recommended.</p>
      {lists.map((list) => (
        <article className="card" key={String(list.id)}>
          <h2>{String(list.name)}</h2>
          <ul>
            {((list.items as { id: number; label: string }[]) ?? []).map((item) => (
              <li key={item.id}>{item.label}</li>
            ))}
          </ul>
        </article>
      ))}
    </section>
  );
}

type HostPort = { path: string; kind: string; preferred: boolean; note: string };

function Settings() {
  const units = useGarage((s) => s.units);
  const setUnits = useGarage((s) => s.setUnits);
  const [message, setMessage] = useState<string | null>(null);
  const [transport, setTransport] = useState<"usb" | "bluetooth">("usb");
  const [kind, setKind] = useState<"spp" | "ble">("spp");
  const [ports, setPorts] = useState<HostPort[]>([]);
  useEffect(() => {
    void api<{ transport?: string; bluetooth_kind?: string; device_name?: string }>("/api/connection").then(
      (body) => {
        if (body.transport === "usb" || body.transport === "bluetooth") setTransport(body.transport);
        if (body.bluetooth_kind === "spp" || body.bluetooth_kind === "ble") setKind(body.bluetooth_kind);
      },
    );
  }, []);
  async function scanPorts() {
    try {
      const body = await api<{ details: HostPort[] }>("/api/connection/ports");
      setPorts(body.details);
      setMessage(body.details.length ? "Ports updated." : "No serial ports found.");
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Port scan failed.");
    }
  }
  async function choosePort(path: string) {
    try {
      const ble = transport === "bluetooth" && kind === "ble";
      await api("/api/connection/connect", {
        method: "POST",
        body: JSON.stringify({
          ...(ble ? {} : { port: path }),
          transport,
          bluetooth_kind: transport === "bluetooth" ? kind : "spp",
        }),
      });
      setMessage(
        ble
          ? "Saved experimental BLE (IOS-Vlink). GATT services are discovered when the mode is live. Install bleak with uv sync --extra ble."
          : `Saved ${path}. It is used when the mode is live. On a Mac, pick the cu. port, not tty.`,
      );
    } catch (err) {
      setMessage(err instanceof Error ? err.message : "Could not apply that port.");
    }
  }
  async function saveUnits(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    const next: UnitPrefs = {
      distance: String(data.get("distance")) as UnitPrefs["distance"],
      speed: String(data.get("speed")) as UnitPrefs["speed"],
      volume: units.volume,
      temp: String(data.get("temp")) as UnitPrefs["temp"],
      pressure: units.pressure,
      economy: units.economy,
    };
    await api("/api/settings", { method: "PUT", body: JSON.stringify({ units: next }) });
    setUnits(next);
    setMessage("Units saved.");
  }
  async function anchor(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    await api("/api/odometer/anchor", {
      method: "POST",
      body: JSON.stringify({ miles: Number(data.get("miles")), source: "initial" }),
    });
    setMessage("Odometer anchor saved. Future distance is added to it.");
  }
  return (
    <section>
      <h1>Settings</h1>
      <p className="footer-note">
        On a Mac, choose Bluetooth. The adapter shows up as <strong>IOS-Vlink</strong>.
      </p>
      {message && <p role="status">{message}</p>}
      <form className="stack" aria-labelledby="adapter-title" onSubmit={(event) => event.preventDefault()}>
        <h2 id="adapter-title">Adapter</h2>
        <fieldset>
          <legend>Connection</legend>
          <div className="choice">
            <input
              id="transport-usb"
              type="radio"
              name="transport"
              value="usb"
              checked={transport === "usb"}
              onChange={() => setTransport("usb")}
            />
            <label htmlFor="transport-usb">USB serial</label>
          </div>
          <div className="choice">
            <input
              id="transport-bt"
              type="radio"
              name="transport"
              value="bluetooth"
              checked={transport === "bluetooth"}
              onChange={() => setTransport("bluetooth")}
            />
            <label htmlFor="transport-bt">Bluetooth</label>
          </div>
        </fieldset>
        {transport === "bluetooth" && (
          <button type="button" onClick={() => void choosePort("ble://IOS-Vlink")}>
            Connect IOS-Vlink
          </button>
        )}
        <details className="stack">
          <summary>Advanced</summary>
          <p className="footer-note">
            Classic Bluetooth (Android-Vlink, PIN 1234) did not return data on this Mac. USB still needs the
            FTDI driver. Port names, <code>cu.</code> versus <code>tty.</code>, and the adapter's Bluetooth
            service numbers live here.
          </p>
        {transport === "bluetooth" && (
          <fieldset>
            <legend>Bluetooth identity</legend>
            <div className="choice">
              <input
                id="bt-spp"
                type="radio"
                name="bt-kind"
                value="spp"
                checked={kind === "spp"}
                onChange={() => setKind("spp")}
              />
              <label htmlFor="bt-spp">Classic SPP, Android-Vlink (PIN 1234)</label>
            </div>
            <div className="choice">
              <input
                id="bt-ble"
                type="radio"
                name="bt-kind"
                value="ble"
                checked={kind === "ble"}
                onChange={() => setKind("ble")}
              />
              <label htmlFor="bt-ble">BLE, IOS-Vlink (use this on a Mac)</label>
            </div>
            <p id="ble-note" className="port-note">
              IOS-Vlink does not pair in System Settings. The Vgate service is 18F0, notify 2AF0, write 2AF1.
              If connect says Bluetooth is turned off, restart Terminal after allowing Bluetooth.
            </p>
          </fieldset>
        )}
        <button type="button" onClick={() => void scanPorts()}>
          Scan ports
        </button>
        <ul className="port-list">
          {ports.map((port) => (
            <li key={port.path}>
              <button type="button" onClick={() => void choosePort(port.path)}>
                {port.preferred ? "Use" : "Avoid"} {port.path}
              </button>
              <p className="port-note">{port.note}</p>
            </li>
          ))}
        </ul>
        </details>
      </form>
      <form className="stack" onSubmit={(event) => void saveUnits(event)}>
        <h2>Units</h2>
        <label htmlFor="distance">
          Distance
          <select id="distance" name="distance" defaultValue={units.distance}>
            <option value="mi">Miles</option>
            <option value="km">Kilometres</option>
          </select>
        </label>
        <label htmlFor="speed">
          Speed
          <select id="speed" name="speed" defaultValue={units.speed}>
            <option value="mph">mph</option>
            <option value="kph">km/h</option>
          </select>
        </label>
        <label htmlFor="temp">
          Temperature
          <select id="temp" name="temp" defaultValue={units.temp}>
            <option value="F">Fahrenheit</option>
            <option value="C">Celsius</option>
          </select>
        </label>
        <button type="submit">Save units</button>
      </form>
      <form className="stack" onSubmit={(event) => void anchor(event)}>
        <h2>Odometer anchor</h2>
        <label htmlFor="miles">
          Current odometer (miles)
          <input id="miles" name="miles" inputMode="decimal" required />
        </label>
        <button type="submit">Save anchor</button>
      </form>
    </section>
  );
}
