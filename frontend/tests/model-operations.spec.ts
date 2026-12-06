import { expect, test } from "@playwright/test";
import { readFileSync } from "node:fs";

test("Model Operations connects replay, evaluation and existing region views", async ({ page }) => {
  const status = JSON.parse(readFileSync("../backend/data/replay_demo.json", "utf8"));
  // Use the recorded API response when testing without the optional local ledger.
  if (!process.env.URBANFLOW_TEST_REPLAY_LIVE) {
    await page.route("**/api/operations", route => route.fulfill({json: status}));
  }
  await page.goto("/#/model");
  const operations = page.getByRole("region", {name:"Model Operations"});
  await expect(operations).toBeVisible();
  await expect(operations.getByText("Calendar feedback v4",{exact:true})).toBeVisible();
  await operations.getByRole("button",{name:/Label delayed/}).first().click();
  await expect(operations.getByText(/missed its scheduled close/)).toBeVisible();

  await operations.getByRole("button",{name:"Evaluation",exact:true}).click();
  await operations.getByRole("button",{name:"Individual-step WAPE"}).click();
  await expect(operations.getByText(/Error at each lead alone/)).toBeVisible();
  await operations.getByRole("button",{name:"Release experiment"}).click();
  await expect(operations.getByText(/Paired 95% interval/)).toBeVisible();
  await operations.getByLabel("Release evaluation").selectOption({label:"Negative-control calibration · rejected"});
  await expect(operations.getByText(/Overall WAPE gain is below/).first()).toBeVisible();

  await operations.getByRole("button",{name:"Versions",exact:true}).click();
  await operations.getByText("Calendar feedback v4 · Active replay champion",{exact:true}).click();
  await expect(operations.getByText(status.registry.active_sha256,{exact:true})).toBeVisible();
  await operations.getByRole("button",{name:"Regions",exact:true}).click();
  await expect(operations.getByRole("group",{name:"Region scores"}).getByRole("button")).toHaveCount(30);
  await operations.getByRole("button",{name:/Region 3 ·/}).click();
  await expect(operations.getByRole("button",{name:/Region 3 ·/})).toHaveAttribute("aria-pressed","true");
  await operations.getByRole("button",{name:"Open City Explorer"}).click();
  await expect(page).toHaveURL(/#\/explorer$/);
  await expect(page.locator('.uf-marker[data-region="3"]')).toHaveClass(/is-selected/);
});
