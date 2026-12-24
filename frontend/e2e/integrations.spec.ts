import { expect, test } from "@playwright/test";
import { button, visit, login } from "./session";

test("synthetic GitHub directory, explicit employee match and removal", async ({
  page,
}) => {
  await login(page, "owner");
  await visit(page, "Integrations");
  await button(page, "Start demo").click();
  await expect(page.getByText("Synthetic demo")).toBeVisible();
  await page.getByText("Manage integration").click();
  await expect(page.getByText("69%")).toBeVisible();
  await button(page, "Accounts").click();
  await button(page, "Next").click();
  await expect(page.getByText("sl-demo-maya")).toBeVisible();
  await page.getByLabel("Search accounts").fill("blair");
  await button(page, "Map sl-demo-blair").click();
  await expect(button(page, "Confirm mapping")).toBeDisabled();
  await page.getByLabel("Find employee").fill("Blair");
  await page.getByRole("button", { name: /Blair West/ }).click();
  await button(page, "Confirm mapping").click();
  await button(page, "Remove mapping for sl-demo-blair").click();
  await button(page, "Remove mapping").click();
  await expect(button(page, "Map sl-demo-blair")).toBeVisible();
});
test("synthetic failed sync preserves the directory and recovery reports unchanged members", async ({
  page,
}) => {
  await login(page, "admin");
  await visit(page, "Integrations");
  await page.getByText("Manage integration").click();
  await expect(button(page, "Disconnect")).toHaveCount(0);
  await button(page, "Verify connection").click();
  await expect(page.getByText(/Verification passed/)).toBeVisible();
  await button(page, "Simulate failure").click();
  await expect(page.getByText(/Previous results are preserved/)).toBeVisible();
  await button(page, "Review").click();
  await expect(page.getByText(/Previously sl-demo-avery-old/)).toBeVisible();
  await expect(page.getByText(/Departed employee · Casey/)).toBeVisible();
  await button(page, "Sync now").click();
  await expect(page.getByText(/16 unchanged/)).toBeVisible();
  await button(page, "Sync history").click();
  await expect(page.getByText("Failed").first()).toBeVisible();
  await button(page, "Switch organization").click();
  await button(page, "Southern Cross Design").click();
  await visit(page, "Integrations");
  await expect(button(page, "Start demo")).toBeVisible();
  await expect(page.getByText("harbour-labs-demo")).toHaveCount(0);
});
test("mobile synthetic review and restricted workspace switch", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "viewer");
  await button(page, "Open navigation").click();
  await expect(page.getByRole("link", { name: "Integrations" })).toHaveCount(0);
  await button(page, "Switch organization").click();
  await button(page, "Melbourne Digital Studio").click();
  await button(page, "Open navigation").click();
  await visit(page, "Integrations");
  await button(page, "Start demo").click();
  await page.getByText("Manage integration").click();
  await button(page, "Review").click();
  await expect(page.locator(".igFinding").first()).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
});
