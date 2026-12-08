import { connectionLabel, formatDistance, formatValue, gaugeIsStale, gaugeStatus, isStale, DEFAULT_UNITS } from "./units";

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

  it("shows a unit for runtime", () => {
    expect(formatValue("RUN_TIME", 58, DEFAULT_UNITS)).toBe("58 s");
    expect(formatValue("RUN_TIME", 90, DEFAULT_UNITS)).toBe("1 min 30 s");
    expect(formatValue("TIMING_ADVANCE", 12.5, DEFAULT_UNITS)).toBe("12.5°");
  });

  it("marks a tile stale after three periods", () => {
    expect(isStale(2, 0.5)).toBe(true);
    expect(isStale(1, 0.5)).toBe(false);
    expect(gaugeStatus(false, false, 0)).toBe("no data");
    expect(gaugeStatus(true, true, 45)).toBe("stale · last updated 45s ago");
    expect(gaugeStatus(true, false, 1)).toBe("live");
    expect(gaugeIsStale(2, 30, true)).toBe(true);
    expect(gaugeIsStale(2, 30, false)).toBe(false);
    expect(connectionLabel("CAR_CONNECTED")).toBe("Connected");
    expect(connectionLabel("NOT_CONNECTED")).toBe("Not connected");
  });
});
