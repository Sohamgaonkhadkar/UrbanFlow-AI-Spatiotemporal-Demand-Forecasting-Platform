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
  const benchmark = operations.getByRole("region",{name:"June 2016 · Frozen v4"});
  await expect(benchmark).toContainText("79,200");
  await expect(benchmark).toContainText("11.6086%");
  await expect(operations.getByRole("button",{name:"Evaluation",exact:true})).toHaveAttribute("aria-pressed","true");
  await expect(operations.getByRole("heading",{name:"Forecast error by horizon"})).toBeVisible();
  await expect(operations.getByRole("heading",{name:"Paired release decision"})).toHaveCount(0);

  await operations.getByRole("button",{name:"Replay",exact:true}).click();
  await expect(operations.getByText("Calendar feedback v4",{exact:true})).toBeVisible();
  await operations.getByRole("button",{name:/Label delayed/}).first().click();
  await expect(operations.getByText(/missed its scheduled close/)).toBeVisible();

  await operations.getByRole("button",{name:"Evaluation",exact:true}).click();
  await operations.getByRole("button",{name:"Individual-step WAPE"}).click();
  await expect(operations.getByText(/Error at each lead alone/)).toBeVisible();
  await operations.getByRole("button",{name:"Synthetic release demo",exact:true}).click();
  await expect(operations.getByText(/comparison uses simulated labels/)).toBeVisible();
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

test("historical evidence and the forecast pipeline remain readable on mobile without a replay ledger", async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 850 });
  await page.route("**/api/operations", route => route.fulfill({ status: 404, json: { detail: "Local replay ledger is not configured." } }));
  await page.goto("/#/model");
  const operations = page.getByRole("region", { name: "Model Operations" });
  await expect(operations.getByRole("region", { name: "June 2016 · Frozen v4" })).toBeVisible();
  await expect(operations.getByRole("button", { name: "Synthetic release demo" })).toHaveCount(0);
  await operations.getByRole("button", { name: "Replay", exact: true }).click();
  await expect(operations.getByText("No local replay session is configured.")).toBeVisible();

  const pipeline = page.getByRole("region", { name: "Forecast pipeline" });
  await expect(pipeline.getByRole("list", { name: "Forecast pipeline stages" }).getByRole("heading")).toHaveText([
    "Retained Yellow Taxi trips", "Frozen spatial assignment", "15-minute regional counts",
    "Availability validation", "46 Fitted Features", "XGBoost + calendar", "Joint recursive inference",
    "FastAPI", "UrbanFlow frontend",
  ]);
  await expect(pipeline.getByText(/nearest of 30 fixed K-means centers/)).toBeVisible();
  await expect(pipeline.getByRole("heading", { name: "Local registry-backed replay" })).toBeVisible();
  await expect(pipeline.getByText(/resolve the active registry artifact/i)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});

test("life cycle stages expose recorded evidence and preserve reduced motion on mobile", async ({ page }) => {
  const report = JSON.parse(readFileSync("../backend/data/replay_demo.json", "utf8"));
  await page.setViewportSize({ width: 360, height: 850 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/operations", route => route.fulfill({ json: report }));
  await page.goto("/#/model");
  await page.getByRole("button", { name: "Model Operations", exact: true }).click();
  const workflow = page.getByRole("region", { name: "ML lifecycle workflow" });
  const evidence = workflow.getByRole("region", { name: "Lifecycle stage evidence" });
  const steps = workflow.getByRole("list", { name: "Lifecycle stages" });
  await expect(steps.getByRole("button")).toHaveCount(9);
  await expect(evidence).toContainText("1,584");
  await steps.getByRole("button", { name: "Availability validation" }).click();
  await expect(evidence).toContainText("1535/1536 sealed bins");
  await steps.getByRole("button", { name: "Candidate training" }).click();
  await expect(evidence).toContainText(report.registry.candidates.at(-1).run_id);
  await steps.getByRole("button", { name: "Model decisions" }).click();
  await expect(evidence).toContainText("rejected → promoted → rollback");
  await steps.getByRole("button", { name: "Paired evaluation" }).click();
  await expect(evidence).toContainText("Synthetic release demo");
  await evidence.getByRole("button", { name: "Open Paired evaluation" }).click();
  await expect(page.getByRole("heading", { name: "Paired release decision" })).toBeVisible();
  expect(await workflow.locator(".intel-stage-item").first().evaluate(el => getComputedStyle(el, "::before").animationName)).toBe("none");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(360);
});
