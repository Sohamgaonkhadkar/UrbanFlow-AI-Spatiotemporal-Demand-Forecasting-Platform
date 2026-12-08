import { expect, test } from "@playwright/test";

test("Model Intelligence separates historical evidence and the modern prospective gate", async ({ page }) => {
  test.skip(process.env.URBANFLOW_MODERN_EXPERIMENT !== "1", "Modern experiment is off by default");
  for (const width of [1440, 390]) {
    await page.setViewportSize({ width, height: 900 });
    await page.goto("/#/model");
    await expect(page.getByRole("heading", { name: /June 2016 · Frozen v4/ }).first()).toBeVisible();
    await page.getByRole("button", { name: "Modern TLC experiment", exact: true }).click();
    const modern = page.getByRole("region", { name: "Modern TLC experiment" });
    await expect(modern.getByRole("heading", { name: "Development evidence" })).toBeVisible();
    await expect(modern.getByText("31.30% WAPE")).toBeVisible();
    await expect(modern.getByText("Pending", { exact: true })).toBeVisible();
    await expect(modern.getByText("Latest eligible TLC month")).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width + 2);
  }
});
