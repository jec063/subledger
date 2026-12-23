import { test, expect } from "@playwright/test";
import { login, button, visit } from "./session";

test("employee directory, dated assignments and evidence", async ({ page }) => {
  await login(page, "admin");
  await visit(page, "Employees");
  await page.getByRole("searchbox").fill("Avery");
  await expect(page.locator(".roster tbody tr")).toHaveCount(1);
  await page.locator(".roster .entity").click();
  await expect(page.getByText("Recently active").first()).toBeVisible();
  await expect(page.getByText(/Synthetic evidence/).first()).toBeVisible();
  await page.getByLabel("Inactivity threshold").selectOption("90");
  await expect(page.getByText("New assignment").first()).toBeVisible();
});
test("mobile final seat, full capacity, revoke and recheck allocation", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await login(page, "owner");
  await button(page, "Open navigation").click();
  await visit(page, "Licences");
  await expect(page.locator(".inventory")).toContainText("81.4%");
  await page.locator(".lictable .entity").filter({ hasText: "Figma" }).click();
  await button(page, "Assign licence").click();
  await expect(page.getByRole("dialog")).toContainText("1 of 3 available");
  await page.getByLabel("Find employee").fill("Zoe");
  await page
    .getByRole("dialog")
    .getByRole("combobox")
    .selectOption({ label: "Zoe Hall · SL-026" });
  await button(page, "Confirm assignment").click();
  await expect(button(page, "Fully allocated")).toBeDisabled();
  await expect(page.getByText("3 of 3 assigned · 0 available")).toBeVisible();
  await page
    .locator(".plan")
    .filter({ hasText: "Zoe Hall" })
    .getByRole("button", { name: "Revoke" })
    .click();
  await button(page, "Confirm revocation").click();
  await expect(page.getByText("2 of 3 assigned · 1 available")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await page.getByLabel("Include history").check();
  await expect(
    page.locator(".plan").filter({ hasText: "Zoe Hall" }),
  ).toContainText("Closed");
});
test("renewal scenario respects a seat floor and leaves expenditure unchanged", async ({
  page,
}) => {
  await login(page, "admin");
  await visit(page, "Optimization");
  await expect(page.locator(".valuation")).toContainText("A$114.98");
  const slack = page.locator(".opportunity").filter({ hasText: "Slack" });
  await slack.getByText("Scenario").click();
  const slider = page.getByRole("slider");
  await expect(slider).toHaveAttribute("min", "18");
  await expect(page.locator(".estimate")).toContainText("A$479.76");
  await slider.press("ArrowRight");
  await expect(page.locator(".estimate")).toContainText("A$239.88");
  await page.keyboard.press("Escape");
  await visit(page, "Overview");
  await expect(page.locator(".metrics")).toContainText("A$2,008.13");
  await expect(page.locator(".snapshot")).toContainText("57 of 70");
});
test("switching from owner to viewer clears employee data and management actions", async ({
  page,
}) => {
  await login(page, "viewer");
  await button(page, "Switch organization").click();
  await button(page, "Melbourne Digital Studio").click();
  await visit(page, "Employees");
  await page.locator(".roster .entity").first().click();
  await expect(button(page, "Offboard")).toBeVisible();
  await button(page, "Switch organization").click();
  await button(page, "Harbour Analytics").click();
  await expect(page.locator(".snapshot")).toContainText("57 of 70");
  await expect(page.getByText("Employees", { exact: true })).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText("@example.com");
  await visit(page, "Licences");
  await page.locator(".lictable .entity").first().click();
  await expect(page.getByText("Contract details")).toBeVisible();
  await expect(button(page, "Assign licence")).toHaveCount(0);
  await expect(page.getByText("Assignments", { exact: true })).toHaveCount(0);
});
test("offboarding confirmation removes internal seats and keeps the employee record", async ({
  page,
}) => {
  await login(page, "admin");
  await visit(page, "Employees");
  await page
    .locator(".roster .entity")
    .filter({ hasText: "Blair West" })
    .click();
  await button(page, "Offboard").click();
  await page.getByLabel(/Release all open/).check();
  await expect(page.getByRole("dialog")).toContainText(
    "External accounts remain unchanged",
  );
  await button(page, "Confirm departure · Release all").click();
  await expect(page.getByText("No assignments")).toBeVisible();
  await expect(page.locator(".badge.DEPARTED")).toBeVisible();
  await expect(button(page, "Assign licence")).toHaveCount(0);
  await page.getByLabel("Include history").check();
  await expect(page.getByText("Closed")).toHaveCount(6);
});
