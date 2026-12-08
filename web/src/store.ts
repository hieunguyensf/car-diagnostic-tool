import { create } from "zustand";
import { DEFAULT_UNITS, type UnitPrefs } from "./units";

export type LiveItem = { k: string; v: number | string | boolean | null; t: number };

export type SampleMsg = {
  k: string;
  v: number | string | boolean | null;
  ok?: boolean;
  t?: number;
};
export type PidMeta = {
  key: string;
  name: string;
  unit: string | null;
  min: number | null;
  max: number | null;
  tier: string;
  period_s: number | null;
  in_catalog: boolean;
};

type State = {
  mode: string;
  connection: string;
  hint: string;
  pids: PidMeta[];
  live: Record<string, LiveItem>;
  history: Record<string, number[]>;
  derived: {
    odometer_km_est: number | null;
    trip_km: number | null;
    mpg_trip: number | null;
    mpg_method: string | null;
    confidence: string | null;
    learning: boolean;
    uncertainty_km: number | null;
    fuel_lph: number | null;
    engine_off: boolean;
    economy_label: string | null;
  };
  units: UnitPrefs;
  notice: string | null;
  setUnits: (units: UnitPrefs) => void;
  apply: (message: Record<string, unknown>) => void;
};

const emptyDerived = {
  odometer_km_est: null,
  trip_km: null,
  mpg_trip: null,
  mpg_method: null,
  confidence: null,
  learning: true,
  uncertainty_km: null,
  fuel_lph: null,
  engine_off: false,
  economy_label: null,
};

export const useGarage = create<State>((set) => ({
  mode: "sim",
  connection: "NOT_CONNECTED",
  hint: "",
  pids: [],
  live: {},
  history: {},
  derived: emptyDerived,
  units: DEFAULT_UNITS,
  notice: null,
  setUnits: (units) => set({ units }),
  apply: (message) =>
    set((state) => {
      const type = String(message.type ?? "");
      if (type === "hello") return { mode: String(message.mode ?? state.mode) };
      if (type === "connection") {
        return {
          connection: String(message.state ?? state.connection),
          hint: String(message.hint ?? ""),
          mode: String(message.mode ?? state.mode),
        };
      }
      if (type === "pids" && Array.isArray(message.supported)) {
        return { pids: message.supported as PidMeta[] };
      }
      if (type === "samples" && Array.isArray(message.items)) {
        const now = Number(message.t ?? Date.now());
        return applySamples(state.live, state.history, message.items as SampleMsg[], now);
      }
      if (type === "derived") {
        return {
          derived: {
            odometer_km_est: num(message.odometer_km_est),
            trip_km: num(message.trip_km),
            mpg_trip: num(message.mpg_trip),
            mpg_method: message.mpg_method == null ? null : String(message.mpg_method),
            confidence: message.confidence == null ? null : String(message.confidence),
            learning: Boolean(message.learning),
            uncertainty_km: num(message.uncertainty_km),
            fuel_lph: num(message.fuel_lph),
            engine_off: Boolean(message.engine_off),
            economy_label: message.economy_label == null ? null : String(message.economy_label),
          },
        };
      }
      if (type === "event") {
        const kind = String(message.kind ?? "");
        if (kind === "anomaly" || kind === "dtc_new" || kind === "maintenance_due") {
          return { notice: String(message.message ?? message.kind) };
        }
      }
      return {};
    }),
}));

function num(value: unknown): number | null {
  return typeof value === "number" ? value : null;
}

function sampleTime(t: number | undefined, fallback: number): number {
  if (typeof t !== "number" || !Number.isFinite(t)) return fallback;
  return t < 10_000_000_000 ? t * 1000 : t;
}

/** A failed read keeps the last good value. "no data" is only for a PID that has never succeeded. */
export function applySamples(
  live: Record<string, LiveItem>,
  history: Record<string, number[]>,
  items: SampleMsg[],
  fallbackT: number,
): { live: Record<string, LiveItem>; history: Record<string, number[]> } {
  const nextLive = { ...live };
  const nextHistory = { ...history };
  for (const item of items) {
    const failed = item.ok === false || item.v == null;
    if (failed) continue;
    const prev = nextLive[item.k];
    const t = sampleTime(item.t, fallbackT);
    const changed = prev == null || prev.t !== t || prev.v !== item.v;
    nextLive[item.k] = { k: item.k, v: item.v, t };
    if (changed && typeof item.v === "number") {
      const prevHist = nextHistory[item.k] ?? [];
      nextHistory[item.k] = [...prevHist, item.v].slice(-40);
    }
  }
  return { live: nextLive, history: nextHistory };
}
