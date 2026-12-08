/** Which profile hotspots should light, from maintenance, notices, and codes. */

export type HotspotWatch = { id: string; watches?: string[] };

export function activeHotspots(
  hotspots: HotspotWatch[],
  signals: { categories: string[]; text: string; codes: string[] },
): string[] {
  const watched = new Set(signals.categories);
  const text = signals.text.toLowerCase();
  if (text.includes("coolant")) watched.add("cooling");
  if (text.includes("voltage")) watched.add("battery");
  if (signals.codes.some((code) => code.toUpperCase().startsWith("P"))) watched.add("engine");
  return hotspots
    .filter((spot) => (spot.watches ?? []).some((name) => watched.has(name)))
    .map((spot) => spot.id);
}
