import { expect, test } from "@playwright/test";

test("simulator dashboard updates and codes can be read", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "I understand" }).click();
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  const rpm = page.getByTestId("gauge-RPM");
  await expect(rpm).toContainText(/\d/);
  await expect(rpm).not.toContainText("no data");
  await expect(page.getByTestId("gauge-COOLANT_TEMP")).toContainText("°");
  await expect(page.getByTestId("gauge-ENGINE_LOAD")).not.toContainText("no data");
  await expect(page.getByTestId("gauge-INTAKE_PRESSURE")).not.toContainText("no data");
  await expect(page.getByTestId("gauge-FUEL_LEVEL")).not.toContainText("no data");
  await page.screenshot({ path: "test-results/dashboard.png", fullPage: true });

  await page.getByRole("link", { name: "Diagnostics" }).click();
  await page.getByRole("button", { name: "Read codes" }).click();
  await expect(page.getByRole("heading", { name: /P0420/ })).toBeVisible();
  await expect(page.getByText("Hints only")).toBeVisible();
  await page.getByRole("button", { name: "Refresh readiness" }).click();
  await expect(page.getByText(/emissions self-checks/)).toBeVisible();
  await expect(page.getByRole("row", { name: /Misfire/ })).toContainText("Done");
  await expect(page.getByRole("row", { name: /Heated catalyst/ })).toContainText("Not supported");
  await page.screenshot({ path: "test-results/diagnostics.png", fullPage: true });
});

const TABS = ["Dashboard", "Trips", "Maintenance", "Diagnostics", "Manual", "Off-road", "Settings"] as const;

for (const viewport of [
  { width: 1440, height: 900 },
  { width: 390, height: 844 },
]) {
  test(`primary nav stays one row at ${viewport.width}px`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.goto("/");
    await page.getByRole("button", { name: "I understand" }).click();
    const nav = page.getByRole("navigation", { name: "Primary" });
    for (const name of TABS) {
      await page.getByRole("link", { name, exact: true }).click();
      const box = await nav.boundingBox();
      expect(box?.height ?? 999).toBeLessThan(80);
      const current = nav.getByRole("link", { name, exact: true });
      await expect(current).toHaveAttribute("aria-current", "page");
      const link = await current.boundingBox();
      expect(link?.height ?? 999).toBeLessThan(64);
    }
  });
}

test("manual search explains an empty library", async ({ page }) => {
  await page.goto("/#manual");
  await page.getByRole("button", { name: "I understand" }).click();
  await expect(page.getByText("No manual indexed yet — add a PDF above")).toBeVisible();
  await expect(page.getByRole("button", { name: "Search" })).toBeDisabled();
});

test("manual search says when nothing matches and shows a hit", async ({ page }) => {
  await page.goto("/#manual");
  await page.getByRole("button", { name: "I understand" }).click();
  await page.getByLabel("Add a PDF").setInputFiles("../fixtures/manuals/fake_manual.pdf");
  await page.getByRole("button", { name: "Index PDF" }).click();
  await expect(page.getByRole("button", { name: "Search" })).toBeEnabled({ timeout: 30_000 });
  await page.getByLabel("Query").fill("zzzznomatch");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("No matches")).toBeVisible();
  await page.getByLabel("Query").fill("hub nut");
  await page.getByRole("button", { name: "Search" }).click();
  await expect(page.getByText("page 12")).toBeVisible();
  await page.getByRole("button", { name: /FRONT AXLE/ }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByRole("img", { name: "Manual page 12" })).toBeVisible();
  const img = page.getByRole("img", { name: "Manual page 12" });
  const before = await img.evaluate((el) => el.getBoundingClientRect().width);
  await page.getByRole("button", { name: "Zoom in" }).click();
  const after = await img.evaluate((el) => el.getBoundingClientRect().width);
  expect(after).toBeGreaterThan(before + 20);
  await expect(page.getByRole("link", { name: "Open PDF at this page" })).toHaveAttribute("href", /#page=12/);
});
