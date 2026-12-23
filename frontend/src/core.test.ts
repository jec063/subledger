import { afterEach, expect, it, vi } from "vitest";
import { money, dateText, addDays, distance } from "./format";
import { validPrice } from "./Editor";
import { client, ApiError, params, canManage, canEditVendor } from "./api";
afterEach(() => {
  vi.unstubAllGlobals();
});
it("groups Australian dollar amounts without binary rounding", () => {
  expect(money("9007199254740993.015", "AUD")).toBe(
    "A$9,007,199,254,740,993.02",
  );
  expect(money("2008.13", "AUD")).toBe("A$2,008.13");
});
it("disambiguates US dollars and displays zero yen minor units", () => {
  expect(money("244", "USD")).toBe("US$244.00");
  expect(money("1250", "JPY")).toBe("¥1,250");
});
it("keeps dates stable through leap days and a year boundary", () => {
  expect(dateText("2027-01-01")).toBe("1 Jan 2027");
  expect(addDays("2028-02-29", 1)).toBe("2028-03-01");
  expect(distance("2026-12-31", "2027-01-02")).toBe(2);
});
it("rejects excess precision and negative or scientific prices", () => {
  expect(validPrice("0", "JPY")).toBe(true);
  expect(validPrice("19.99", "USD")).toBe(true);
  expect(validPrice("1.1", "JPY")).toBe(false);
  for (const v of ["-1", "1e4", "3.123", "1000000000"])
    expect(validPrice(v, "AUD")).toBe(false);
});
it("differentiates member and viewer permissions", () => {
  expect(canManage("MEMBER")).toBe(false);
  expect(canEditVendor("MEMBER")).toBe(true);
  expect(canEditVendor("VIEWER")).toBe(false);
});
it("encodes filters while retaining zero offsets", () => {
  expect(
    params({ search: "a & b", offset: 0, status: "", currency: undefined }),
  ).toBe("search=a+%26+b&offset=0");
});
it("expires authenticated requests on 401", async () => {
  const expire = vi.fn();
  vi.stubGlobal("fetch", async () => new Response(null, { status: 401 }));
  await expect(client("test", expire)("/me")).rejects.toThrow("expired");
  expect(expire).toHaveBeenCalledOnce();
});
it("reports field validation without exposing server failures", () => {
  expect(
    new ApiError(422, [{ loc: ["body", "quantity"], msg: "Required" }]).message,
  ).toBe("quantity: Required");
  for (const code of [403, 404, 500, 503])
    expect(new ApiError(code, "private").message).not.toContain("private");
  expect(new ApiError(409, "Already pending").message).toBe("Already pending");
});

import { pct } from "./Licences";
it("distinguishes undefined allocation from a measured zero and keeps tenths", () => {
  expect([null, "0.0", "80.0", "87.5"].map(pct)).toEqual([
    "—",
    "0%",
    "80%",
    "87.5%",
  ]);
});
