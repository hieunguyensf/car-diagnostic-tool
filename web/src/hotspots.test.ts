import { activeHotspots } from "./hotspots";

const spots = [
  { id: "engine", watches: ["engine", "cooling"] },
  { id: "wheel", watches: ["tires"] },
  { id: "battery", watches: ["battery"] },
];

describe("activeHotspots", () => {
  it("stays dark when nothing is due", () => {
    expect(activeHotspots(spots, { categories: [], text: "", codes: [] })).toEqual([]);
  });

  it("lights the matching badge", () => {
    expect(activeHotspots(spots, { categories: ["tires"], text: "coolant high", codes: ["P0420"] })).toEqual([
      "engine",
      "wheel",
    ]);
    expect(activeHotspots(spots, { categories: [], text: "voltage low", codes: [] })).toEqual(["battery"]);
  });
});
