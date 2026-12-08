/** Display conversions. The API speaks SI; this is the only place the UI converts. */

export type UnitPrefs = {
  distance: "mi" | "km";
  speed: "mph" | "kph";
  volume: "gal" | "L";
  temp: "F" | "C";
  pressure: "psi" | "kPa";
  economy: "mpg" | "l_per_100km";
};

export const DEFAULT_UNITS: UnitPrefs = {
  distance: "mi",
  speed: "mph",
  volume: "gal",
  temp: "F",
  pressure: "psi",
  economy: "mpg",
};

const KM_PER_MI = 1.609344;
const L_PER_GAL = 3.785411784;
const KPA_PER_PSI = 6.894757;

export function formatValue(key: string, value: number | null, units: UnitPrefs): string {
  if (value === null || Number.isNaN(value)) return "no data";
  switch (key) {
    case "SPEED":
      return units.speed === "mph" ? `${(value / KM_PER_MI).toFixed(0)} mph` : `${value.toFixed(0)} km/h`;
    case "COOLANT_TEMP":
    case "INTAKE_TEMP":
    case "OIL_TEMP":
    case "AMBIANT_AIR_TEMP":
      return units.temp === "F" ? `${((value * 9) / 5 + 32).toFixed(1)} °F` : `${value.toFixed(0)} °C`;
    case "INTAKE_PRESSURE":
    case "BAROMETRIC_PRESSURE":
      return units.pressure === "psi" ? `${(value / KPA_PER_PSI).toFixed(1)} psi` : `${value.toFixed(0)} kPa`;
    case "RPM":
      return `${Math.round(value).toLocaleString("en-US")} rpm`;
    case "FUEL_RATE":
      return units.volume === "gal" ? `${(value / L_PER_GAL).toFixed(2)} gal/h` : `${value.toFixed(2)} L/h`;
    case "RUN_TIME": {
      const total = Math.max(0, Math.round(value));
      const minutes = Math.floor(total / 60);
      const seconds = total % 60;
      if (minutes <= 0) return `${seconds} s`;
      return `${minutes} min ${seconds.toString().padStart(2, "0")} s`;
    }
    case "TIMING_ADVANCE":
      return `${value.toFixed(1)}°`;
    default:
      if (key.includes("VOLTAGE") || key === "O2_B1S1" || key === "ELM_VOLTAGE") return `${value.toFixed(1)} V`;
      if (key.includes("TRIM") || key.endsWith("_POS") || key === "ENGINE_LOAD" || key === "FUEL_LEVEL") {
        return `${value.toFixed(0)} %`;
      }
      if (key === "MAF") return `${value.toFixed(1)} g/s`;
      if (key.startsWith("DISTANCE") || key === "ODOMETER") return formatDistance(value, units);
      if (key.includes("WARMUP")) return `${Math.round(value)}`;
      return `${value.toFixed(1)}`;
  }
}

export function formatDistance(km: number | null, units: UnitPrefs, uncertaintyKm?: number | null): string {
  if (km === null) return "learning";
  if (units.distance === "km") {
    const whole = uncertaintyKm != null && uncertaintyKm > 8;
    return whole ? `${Math.round(km)} km` : `${km.toFixed(1)} km`;
  }
  const miles = km / KM_PER_MI;
  const uncertaintyMi = uncertaintyKm == null ? 0 : uncertaintyKm / KM_PER_MI;
  if (uncertaintyMi > 5) return `${Math.round(miles)} mi`;
  return `${miles.toFixed(1)} mi`;
}

export function formatMpg(mpg: number | null, units: UnitPrefs): string {
  if (mpg === null) return "no data";
  if (units.economy === "l_per_100km") {
    const lPer100 = 235.214583 / mpg;
    return `${lPer100.toFixed(1)} L/100km`;
  }
  return `${mpg.toFixed(1)} mpg`;
}

export function formatAge(ageS: number): string {
  const seconds = Math.max(0, Math.round(ageS));
  if (seconds < 90) return `${seconds}s`;
  const minutes = Math.round(seconds / 60);
  return `${minutes} min`;
}

export function gaugeStatus(hasValue: boolean, stale: boolean, ageS: number): string {
  if (!hasValue) return "no data";
  if (!stale) return "live";
  return `stale · last updated ${formatAge(ageS)} ago`;
}

export function isStale(ageS: number, periodS: number | null): boolean {
  if (!periodS || periodS <= 0) return ageS > 5;
  return ageS > periodS * 3;
}

/** When the link is down, every gauge that has a value is stale at the same moment. */
export function gaugeIsStale(ageS: number, periodS: number | null, linkDown: boolean): boolean {
  if (linkDown) return true;
  return isStale(ageS, periodS);
}

export function connectionLabel(state: string): string {
  switch (state) {
    case "CAR_CONNECTED":
      return "Connected";
    case "RECONNECTING":
      return "Reconnecting";
    case "OBD_CONNECTED":
      return "Ignition off";
    case "ELM_CONNECTED":
      return "Adapter only";
    case "NOT_CONNECTED":
      return "Not connected";
    default:
      return state.replaceAll("_", " ").toLowerCase();
  }
}

export function modeLabel(mode: string): string {
  if (mode === "live") return "Live";
  if (mode === "replay") return "Replay";
  return "Simulator";
}

export function confidenceLabel(confidence: string | null): string {
  if (confidence === "high") return "solid reading";
  if (confidence === "medium") return "fair reading";
  return "rough estimate";
}
