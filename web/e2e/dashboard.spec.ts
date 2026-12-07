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
  await page.screenshot({ path: "test-results/diagnostics.png", fullPage: true });
});
