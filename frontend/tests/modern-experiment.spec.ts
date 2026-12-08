import { expect, test } from "@playwright/test";

test("experiment handles same-day and six-month forecasts and returns to historical v4", async ({ page }) => {
  test.skip(process.env.URBANFLOW_MODERN_EXPERIMENT !== "1", "Modern experiment is off by default");
  await page.goto("/#/forecast");
  await page.getByRole("button", { name: "Modern experiment", exact: true }).click();
  const parameters = page.getByRole("heading", { name: /FORECAST MODERN DEMAND/ });
  await expect(parameters).toBeVisible();
  const date = page.locator('form input[type="date"]');
  await expect(date).toHaveAttribute("max", /^20\d\d-/);
  await page.getByLabel(/Geographic level/).selectOption("zone");
  await page.getByLabel(/Location/).selectOption("132");
  await page.getByLabel(/Forecast duration/).selectOption("1");
  await page.getByRole("button", { name: /Generate modern forecast/ }).click();
  const modern = page.getByRole("region", { name: "Modern forecast results" });
  await expect(modern.getByRole("heading", { name: "JFK Airport" })).toBeVisible({ timeout:15000 });
  await expect(modern.getByText("Same day", { exact:true })).toBeVisible();
  await expect(modern.locator("tbody tr")).toHaveCount(1);

  await date.fill((await date.getAttribute("max"))!);
  await page.locator('form input[type="time"]').fill("12:00");
  await page.getByLabel(/Forecast duration/).selectOption("48");
  await page.getByRole("button", { name: /Generate modern forecast/ }).click();
  await expect(modern.getByText("Up to 6 months", { exact:true })).toBeVisible();
  await expect(modern.locator("tbody tr")).toHaveCount(48);
  await expect(modern.getByText(/Independent review pending/)).toBeVisible();
  await expect(modern.getByText(/Latest eligible TLC month/)).toBeVisible();
  await page.getByRole("button", { name: "Historical v4", exact:true }).click();
  await expect(page.getByRole("heading", { name:/FORECAST THE CITY/ })).toBeVisible();
});
