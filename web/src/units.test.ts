import { formatDistance, formatValue, isStale, DEFAULT_UNITS } from "./units";

describe("units", () => {
  it("does not render null as zero", () => {
    expect(formatValue("RPM", null, DEFAULT_UNITS)).toBe("no data");
    expect(formatValue("SPEED", null, DEFAULT_UNITS)).toBe("no data");
  });

  it("converts speed and temperature at the edge", () => {
    expect(formatValue("SPEED", 96.56, DEFAULT_UNITS)).toBe("60 mph");
    expect(formatValue("COOLANT_TEMP", 90, DEFAULT_UNITS)).toContain("°F");
    expect(formatValue("COOLANT_TEMP", 90, { ...DEFAULT_UNITS, temp: "C" })).toBe("90 °C");
  });

  it("rounds a fuzzy odometer to whole miles", () => {
    expect(formatDistance(160934.4, DEFAULT_UNITS, 20_000)).toBe("100000 mi");
    expect(formatDistance(1.609344, DEFAULT_UNITS, 0)).toBe("1.0 mi");
  });

  it("marks a tile stale after three periods", () => {
    expect(isStale(2, 0.5)).toBe(true);
    expect(isStale(1, 0.5)).toBe(false);
  });
});
