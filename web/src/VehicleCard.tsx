import { Maverick } from "./Maverick";
import { connectionLabel } from "./units";

export type VehicleImage = {
  alt: string;
  jpeg: string;
  webp?: string | null;
  width?: number;
  height?: number;
  sources?: { src: string; width: number }[];
  jpeg_sources?: { src: string; width: number }[];
  hotspots?: { id: string; label: string; x: number; y: number; watches?: string[] }[];
};

type Props = {
  title: string;
  subtitle: string;
  connection: string;
  connected: boolean;
  color: string;
  image: VehicleImage | null;
  lit: string[];
};

const SIZES = "(max-width: 800px) 100vw, 42rem";

function srcSet(items: { src: string; width: number }[] | undefined): string | undefined {
  if (!items || items.length === 0) return undefined;
  return items.map((item) => `${item.src} ${item.width}w`).join(", ");
}

export function VehicleCard({ title, subtitle, connection, connected, color, image, lit }: Props) {
  const webp = srcSet(image?.sources);
  const jpeg = srcSet(image?.jpeg_sources);
  return (
    <article className="vehicle-card">
      <div className="vehicle-stage">
        {image ? (
          <picture>
            {webp ? <source type="image/webp" srcSet={webp} sizes={SIZES} /> : null}
            <img
              src={image.jpeg}
              srcSet={jpeg}
              sizes={SIZES}
              alt={image.alt}
              width={image.width ?? 1280}
              height={image.height ?? 720}
              fetchPriority="high"
              decoding="async"
            />
          </picture>
        ) : (
          <Maverick color={color} title={title} />
        )}
        {(image?.hotspots ?? []).map((spot) => {
          const on = lit.includes(spot.id);
          return (
            <span
              key={spot.id}
              className={on ? "hotspot lit" : "hotspot"}
              style={{ left: `${spot.x}%`, top: `${spot.y}%` }}
              role="status"
              aria-label={on ? `${spot.label}, needs a look` : `${spot.label}, quiet`}
            >
              <span className="hotspot-dot" aria-hidden="true" />
              <span className="hotspot-label">{spot.label}</span>
            </span>
          );
        })}
      </div>
      <div className="vehicle-meta">
        <h2>{title}</h2>
        <p>{subtitle}</p>
        <p className={connected ? "pill ok" : connection === "RECONNECTING" ? "pill live" : "pill warn"}>
          <span className="dot" aria-hidden="true" />
          {connectionLabel(connection)}
        </p>
      </div>
    </article>
  );
}
