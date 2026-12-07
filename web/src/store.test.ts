import { applySamples, type LiveItem } from "./store";

describe("last good sample", () => {
  it("keeps the previous number when a read fails", () => {
    const live: Record<string, LiveItem> = { RPM: { k: "RPM", v: 900, t: 1_000 } };
    const history = { RPM: [900] };
    const kept = applySamples(live, history, [{ k: "RPM", v: null, ok: false, t: 5_000 }], 5_000);
    expect(kept.live.RPM).toEqual({ k: "RPM", v: 900, t: 1_000 });
    expect(kept.history.RPM).toEqual([900]);
  });

  it("shows nothing until a PID has succeeded once", () => {
    const first = applySamples({}, {}, [{ k: "RPM", v: null, ok: false }], 5_000);
    expect(first.live.RPM).toBeUndefined();
    const next = applySamples(first.live, first.history, [{ k: "RPM", v: 800, ok: true, t: 2 }], 9_000);
    expect(next.live.RPM?.v).toBe(800);
    expect(next.live.RPM?.t).toBe(2_000);
  });
});
