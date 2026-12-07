/** Generic pickup drawing used only when a vehicle profile has no image. Not a Ford asset. */

type Zone = "engine" | "wheels" | "battery";

type Props = {
  color?: string;
  lit?: Zone[];
  title?: string;
};

export function Maverick({ color = "#1B4E8C", lit = [], title = "2024 Maverick hybrid" }: Props) {
  const on = (zone: Zone) => (lit.includes(zone) ? "zone lit" : "zone");
  return (
    <svg
      className="truck"
      viewBox="0 0 720 260"
      role="img"
      aria-label={title}
      style={{ ["--paint" as string]: color }}
    >
      <title>{title}</title>
      <ellipse cx="360" cy="228" rx="280" ry="10" fill="#000" opacity="0.35" />
      <path className={on("battery")} d="M250 176h92v16h-92z" fill="#16324f" />
      <path
        fill="var(--paint)"
        d="M48 176
           L48 150
           C52 128 78 112 118 104
           L196 92
           C214 86 228 70 262 60
           L390 54
           C418 52 434 64 448 86
           L470 118
           L470 176 Z"
      />
      <path fill="var(--paint)" d="M470 132h188v44H470z" />
      <path fill="#14110c" d="M486 118h156v16H486z" />
      <path fill="#2c261c" d="M486 134h156v8H486z" />
      <path d="M658 132v44" stroke="#0c1014" strokeWidth="3" />
      <path fill="#10140e" d="M268 64h156c6 0 10 6 8 12l-16 36H258l4-36c1-8 4-12 10-12z" />
      <path fill="#9fd0ea" opacity="0.9" d="M278 72h136l-12 30H272z" />
      <path fill="#0e1210" d="M168 96h78l6 24H162z" />
      <path className={on("engine")} d="M78 112h78v40H90c-12 0-18-8-16-20 2-12 8-20 18-20z" fill="#1a3f68" />
      <path d="M64 124h58v7H72c-8 0-10-2-8-7z" fill="#d7e4f2" />
      <path d="M70 136h46v4H74z" fill="#d7e4f2" opacity="0.7" />
      <path d="M70 146h40v4H76z" fill="#d7e4f2" opacity="0.55" />
      <path fill="#12160f" d="M40 176h628v16H40z" />
      <g className={on("wheels")}>
        <Wheel cx={168} />
        <Wheel cx={560} />
      </g>
    </svg>
  );
}

function Wheel({ cx }: { cx: number }) {
  return (
    <g>
      <circle cx={cx} cy={192} r="36" fill="#1a1c18" />
      <circle cx={cx} cy={192} r="22" fill="#3a3e36" />
      <circle cx={cx} cy={192} r="8" fill="#c5bfb0" />
    </g>
  );
}
