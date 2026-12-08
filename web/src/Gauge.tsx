import { formatValue, gaugeIsStale, gaugeStatus, type UnitPrefs } from "./units";

type Props = {
  pid: string;
  label: string;
  value: number | string | boolean | null;
  updatedAt: number | null;
  now: number;
  periodS: number | null;
  history: number[];
  units: UnitPrefs;
  big?: boolean;
  offline?: boolean;
};

export function Gauge({ pid, label, value, updatedAt, now, periodS, history, units, big, offline }: Props) {
  const ageS = updatedAt == null ? 99 : (now - updatedAt) / 1000;
  const missing = value == null;
  const stale = !missing && updatedAt != null && gaugeIsStale(ageS, periodS, Boolean(offline));
  const prose = typeof value === "string";
  const text = typeof value === "number" ? formatValue(pid, value, units) : value == null ? "no data" : String(value);
  const status = gaugeStatus(!missing, stale, ageS);
  const points = spark(history);
  const className = [big ? "gauge big" : "gauge", stale ? "stale" : ""].filter(Boolean).join(" ");
  return (
    <article className={className} data-testid={`gauge-${pid}`} aria-label={label}>
      <header>
        <span>{label}</span>
        <span>{status}</span>
      </header>
      <p className={prose ? "readout prose" : "readout"}>{text}</p>
      <svg className="spark" viewBox="0 0 100 36" aria-hidden="true">
        {points ? <polyline points={points} /> : null}
      </svg>
    </article>
  );
}

function spark(history: number[]): string | null {
  if (history.length < 2) return null;
  const min = Math.min(...history);
  const max = Math.max(...history);
  const span = max - min || 1;
  return history
    .map((value, index) => {
      const x = (index / (history.length - 1)) * 100;
      const y = 32 - ((value - min) / span) * 28;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");
}
