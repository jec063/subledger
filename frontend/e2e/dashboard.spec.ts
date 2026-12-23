import { execFileSync } from "node:child_process";
import { test, expect, type Page } from "@playwright/test";
import type { S } from "../src/api";

const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
const visit = (page: Page, name: string) =>
  page.getByRole("link", { name, exact: true }).click();
async function login(page: Page, user: string) {
  await page.goto("/");
  const cmd = ["-m", "app.operator", user + "@example.com"];
  const code = process.env.DATABASE_URL
    ? execFileSync(".venv/bin/python", cmd, { cwd: "../backend" })
    : execFileSync(
        "docker",
        ["compose", "exec", "-T", "api", "python", ...cmd],
        { cwd: ".." },
      );
  await page
    .getByLabel("Sign-in code", { exact: true })
    .fill(code.toString().trim());
  const response = page.waitForResponse((r) => r.url().endsWith("/auth/login"));
  await button(page, "Sign in").click();
  const token: S["Token"] = await (await response).json();
  const headers = { Authorization: "Bearer " + token.access_token };
  return async function get<T>(url: string) {
    const r = await page.request.get(url, { headers });
    expect(r.ok()).toBeTruthy();
    return (await r.json()) as T;
  };
}
async function harbour(page: Page, user = "admin") {
  const get = await login(page, user);
  const orgs = await get<S["OrganizationOut"][]>("/api/v1/organizations");
  const base =
    "/api/v1/organizations/" +
    orgs.find((o) => o.name === "Harbour Analytics")!.id;
  await expect(page.locator(".metrics")).toContainText("A$2,008.13");
  return { get, base };
}
test("compare all KPI currencies and counts with a separate authenticated request", async ({
  page,
}) => {
  const { get, base } = await harbour(page, "owner");
  const summary = await get<S["Summary"]>(
    base + "/analytics/summary?as_of=2027-01-01&days=30",
  );
  expect(summary).toMatchObject({
    total_count: 15,
    active_count: 12,
    purchased_seats: 70,
    upcoming_renewal_count: 9,
    scheduled_cancellation_count: 1,
  });
  const cards = page.locator("article");
  await expect(cards.nth(2)).toContainText("15 total · 70 seats");
  await expect(cards.nth(2).locator("strong")).toHaveText("12");
  await expect(cards.nth(3).locator("strong")).toHaveText("9");
  await expect(page.locator(".scope")).toContainText(
    "1 scheduled cancellation",
  );
  for (const [code, m, a, due, symbol] of [
    ["AUD", "2008.13", "24097.60", "3389.80", "A$"],
    ["USD", "244.00", "2928.00", "444.00", "US$"],
    ["JPY", "1250", "15000", "0", "¥"],
  ]) {
    await page.getByLabel("Reporting currency").selectOption(code);
    const total = summary.totals_by_currency.find((x) => x.currency === code);
    expect(total).toMatchObject({ monthly_equivalent: m, annualized_cost: a });
    expect(
      summary.renewals_by_currency.find((x) => x.currency === code)?.amount ??
        "0",
    ).toBe(due);
    const display = (v: string) =>
      symbol + v.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    await expect(cards.first().locator("strong")).toHaveText(display(m));
    await expect(cards.nth(1).locator("strong")).toHaveText(display(a));
    await expect(cards.nth(3)).toContainText(display(due) + " due in " + code);
    await expect(page.locator(".donut")).toContainText(display(m));
  }
  await button(page, "Sign out").click();
  await expect(page.getByText("Sign in to SubLedger")).toBeVisible();
  await expect(page.locator("body")).not.toContainText("Harbour Analytics");
  expect(
    await page.evaluate(() => [localStorage.length, sessionStorage.length]),
  ).toEqual([0, 0]);
});
test("viewer switches to owner and leaves all previous filters behind", async ({
  page,
}) => {
  await harbour(page, "viewer");
  await expect(button(page, "Add subscription")).toHaveCount(0);
  await expect(page.getByRole("link", { name: "Activity" })).toHaveCount(0);
  await page.locator(".bar").first().click();
  await expect(page.locator("tbody")).toContainText("Salesforce");
  await button(page, "Switch organization").click();
  await button(page, "Melbourne Digital Studio").click();
  await expect(page.locator(".profile:visible")).toContainText("Owner");
  await expect(page.locator(".metrics")).toContainText("A$2,364.78");
  await expect(page.locator("main")).not.toContainText("2,008.13");
  await expect(button(page, "Add subscription")).toBeVisible();
  await visit(page, "Subscriptions");
  await expect(page.getByLabel("Vendors", { exact: true })).toHaveValue("");
});
test("member can edit vendors, loses permission in viewer workspace", async ({
  page,
}) => {
  await harbour(page, "member");
  await expect(button(page, "Add subscription")).toHaveCount(0);
  await visit(page, "Vendors");
  await expect(button(page, "Add vendor")).toBeVisible();
  await button(page, "Switch organization").click();
  await button(page, "Southern Cross Design").click();
  await expect(page.locator(".metrics")).toContainText("A$2,186.46");
  await visit(page, "Vendors");
  await expect(page.getByRole("heading", { name: "Vendors" })).toBeVisible();
  await expect(button(page, "Add vendor")).toHaveCount(0);
});
test("no memberships", async ({ page }) => {
  await login(page, "guest");
  await expect(page.getByText("No workspace yet")).toBeVisible();
  await expect(page.locator(".metrics")).toHaveCount(0);
});
test("renewals use period charges, inclusive through date and currency filter", async ({
  page,
}) => {
  const { base, get } = await harbour(page);
  await visit(page, "Renewals");
  await expect(page.locator("tbody tr")).toHaveCount(9);
  const events = await get<S["Renewal"][]>(
    base + "/renewals?as_of=2027-01-01&days=30",
  );
  expect(events.find((x) => x.name === "Notion Wiki")?.amount).toBe("1200.00");
  await expect(
    page.locator("tr").filter({ hasText: "Notion Wiki" }),
  ).toContainText("A$1,200.00");
  await button(page, "7 days").click();
  await expect(page.locator("tbody tr")).toHaveCount(4);
  await page.getByLabel("AUD only").check();
  await expect(page.locator("tbody tr")).toHaveCount(3);
  await page.getByLabel("Through").fill("2027-01-04");
  await expect(page.locator("tbody tr")).toHaveCount(2);
  await expect(page.locator("tbody")).toContainText("Slack Collaboration");
});
test("mobile navigation, pagination, filters and details", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await harbour(page);
  await button(page, "Open navigation").click();
  await visit(page, "Subscriptions");
  await button(page, "Next").click();
  await expect(page.getByText("Page 2")).toBeVisible();
  await page.getByLabel("Currencies").selectOption("USD");
  await expect(page.locator("tbody tr")).toHaveCount(3);
  await page.getByRole("searchbox").fill("HubSpot");
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await expect(page.locator("tbody")).toContainText("US$100.00");
  await page.locator(".entity").click();
  await expect(page.getByText("Contract terms")).toBeVisible();
  await button(page, "Edit subscription").click();
  await expect(page.getByRole("dialog")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(
    390,
  );
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});
test("create, refetch, edit, schedule, withdraw and close on disposable database", async ({
  page,
}) => {
  const { base, get } = await harbour(page);
  const name = "A demo workspace";
  await button(page, "Add subscription").click();
  await page.getByLabel("Subscription name").fill(name);
  await page.locator("select[name=vendor_id]").selectOption({ label: "Slack" });
  await page
    .locator("select[name=plan_id]")
    .selectOption({ label: "Collaboration" });
  await page
    .locator("select[name=department_id]")
    .selectOption({ label: "Engineering" });
  await page.getByLabel("Unit price").fill("20");
  await page.getByLabel("Quantity").fill("10");
  await page.getByLabel("Start date").fill("2026-01-01");
  await button(page, "Review subscription").click();
  await button(page, "Confirm subscription").click();
  await expect(page.locator(".metrics")).toContainText("A$2,208.13");
  await expect(page.locator(".bars")).toContainText("A$599.80");
  await expect(page.locator(".legend")).toContainText("A$599.80");
  await visit(page, "Subscriptions");
  const row = page.locator("tbody tr").filter({ hasText: name });
  await expect(row).toContainText("A$200.00");
  await row.locator(".entity").click();
  await expect(page.locator(".strip")).toContainText("A$2,400.00");
  await button(page, "Edit subscription").click();
  await page.getByLabel("Quantity").fill("12");
  await page.getByLabel("Unit price").fill("25");
  await button(page, "Review changes").click();
  await button(page, "Confirm changes").click();
  await expect(page.locator(".strip")).toContainText("A$3,600.00");
  const detail = () =>
    get<S["ContractOut"]>(
      base + new URL(page.url()).pathname + "?as_of=2027-01-01",
    );
  expect(await detail()).toMatchObject({
    quantity: 12,
    monthly_equivalent: "300.00",
  });
  await button(page, "Cancel subscription").click();
  await page.getByLabel("Effective date").fill("2099-01-01");
  await button(page, "Confirm cancellation").click();
  await button(page, "Withdraw cancellation").click();
  await button(page, "Confirm withdrawal").click();
  await button(page, "Cancel subscription").click();
  expect((await detail()).cancellation_effective_date).toBeNull();
  await button(page, "Confirm cancellation").click();
  await expect(page.locator(".warning")).toContainText(
    "Cancellation effective",
  );
  await expect(button(page, "Withdraw cancellation")).toHaveCount(0);
});
test("admin invites and revokes an existing guest, with audit evidence", async ({
  page,
}) => {
  await login(page, "admin");
  await visit(page, "Team");
  await button(page, "Invite user").click();
  await page.getByLabel("Account email").fill("guest@example.com");
  await button(page, "Send invitation").click();
  await button(page, "Revoke").click();
  await page
    .getByRole("dialog")
    .getByRole("button", { name: "Revoke" })
    .click();
  await expect(page.getByText("No pending invitations")).toBeVisible();
  await visit(page, "Activity");
  await page.getByLabel("Resource").selectOption("invitation");
  await expect(page.locator(".plan")).toHaveCount(2);
});
