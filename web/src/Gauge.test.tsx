import { render } from "@testing-library/react";
import { Gauge } from "./Gauge";
import { DEFAULT_UNITS } from "./units";

describe("Gauge", () => {
  it("shows no data instead of zero when the value is missing", () => {
    const view = render(
      <Gauge
        pid="MAF"
        label="Mass air flow"
        value={null}
        updatedAt={null}
        now={1_700_000_000_000}
        periodS={2}
        history={[]}
        units={DEFAULT_UNITS}
      />,
    );
    const text = view.getByTestId("gauge-MAF").textContent ?? "";
    expect(text).toContain("no data");
    expect(text).not.toMatch(/\b0 g\/s\b/);
  });

  it("shows an engine-off message instead of 0 rpm", () => {
    const view = render(
      <Gauge
        pid="RPM"
        label="Gasoline engine"
        value="Engine off"
        updatedAt={1_700_000_000_000}
        now={1_700_000_000_000}
        periodS={0.5}
        history={[]}
        units={DEFAULT_UNITS}
      />,
    );
    const text = view.getByTestId("gauge-RPM").textContent ?? "";
    expect(text).toContain("Engine off");
    expect(text).not.toContain("no data");
    expect(text).not.toMatch(/\b0 rpm\b/);
  });
});
