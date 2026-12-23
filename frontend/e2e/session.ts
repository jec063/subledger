import { execFileSync } from "node:child_process";
import { expect, type Page } from "@playwright/test";
import type { S } from "../src/api";

export const button = (page: Page, name: string) =>
  page.getByRole("button", { name, exact: true });
export const visit = (page: Page, name: string) =>
  page.getByRole("link", { name, exact: true }).click();
export async function login(page: Page, user: string) {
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
