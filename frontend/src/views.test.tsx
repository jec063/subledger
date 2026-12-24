import { afterEach, expect, it, vi } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import {
  Auth,
  Workspace,
  client,
  type Contract,
  type Role,
  type Org,
} from "./api";
import { Add, Cancellation } from "./Subscriptions";
import { SignIn, App } from "./App";
import { Overview } from "./Reports";
import { Choice, Load, Loading, Pager } from "./ui";

const org: Org = {
  id: "one",
  name: "First",
  timezone: "Australia/Sydney",
  default_currency: "AUD",
  slug: "one",
  created_at: "",
  updated_at: "",
};
function view(child: ReactNode, role: Role = "OWNER") {
  const cache = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <MemoryRouter>
      <QueryClientProvider client={cache}>
        <Auth.Provider value={{ request: client(), logout: vi.fn() }}>
          <Workspace.Provider
            value={{
              org,
              role,
              day: "2027-01-01",
              code: "AUD",
              days: 30,
              reference: "",
              setCode: vi.fn(),
              setDays: vi.fn(),
              setReference: vi.fn(),
              notify: vi.fn(),
            }}
          >
            <Load>{child}</Load>
          </Workspace.Provider>
        </Auth.Provider>
      </QueryClientProvider>
    </MemoryRouter>,
  );
}
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});
it("renders no imaginary totals while loading", () => {
  render(<Loading />);
  expect(screen.getByRole("status")).toHaveAttribute("aria-busy", "true");
  expect(screen.queryByText(/\$/)).toBeNull();
});
it("shows an empty portfolio and a recovery action", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json({
      total_count: 0,
      totals_by_currency: [],
      renewals_by_currency: [],
    }),
  );
  view(<Overview />);
  expect(await screen.findByText("No subscriptions yet")).toBeVisible();
  expect(screen.getByText("Add subscription")).toBeEnabled();
});
it("hides financial mutations for viewers", () => {
  view(<Add />, "VIEWER");
  expect(screen.queryByRole("button")).toBeNull();
});
it("explains permanent cancellation before submitting", async () => {
  const close = vi.fn(),
    fetcher = vi.fn();
  vi.stubGlobal("fetch", fetcher);
  view(
    <Cancellation row={{ id: "1", name: "Test" } as Contract} close={close} />,
  );
  expect(screen.getByText(/cannot be reversed/)).toBeVisible();
  await userEvent.click(screen.getByText("Go back"));
  expect(close).toHaveBeenCalledOnce();
  expect(fetcher).not.toHaveBeenCalled();
});
it("moves by page size and prevents negative offsets", async () => {
  const go = vi.fn();
  render(<Pager offset={0} size={10} more go={go} />);
  expect(screen.getByText("Previous")).toBeDisabled();
  await userEvent.click(screen.getByText("Next"));
  expect(go).toHaveBeenCalledWith(10);
});
it("filters by key instead of display label", async () => {
  const change = vi.fn();
  render(
    <Choice
      title="Billing"
      options={[
        ["", "All"],
        ["MONTHLY", "Monthly"],
      ]}
      value=""
      onChange={change}
    />,
  );
  await userEvent.selectOptions(screen.getByLabelText("Billing"), "Monthly");
  expect(change).toHaveBeenCalledWith("MONTHLY");
});
it("allows retry after an unavailable report", async () => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  vi.stubGlobal(
    "fetch",
    vi
      .fn()
      .mockResolvedValueOnce(new Response(null, { status: 503 }))
      .mockResolvedValueOnce(
        Response.json({
          total_count: 0,
          totals_by_currency: [],
          renewals_by_currency: [],
        }),
      ),
  );
  view(<Overview />);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Service unavailable",
  );
  await userEvent.click(screen.getByText("Retry"));
  expect(await screen.findByText("No subscriptions yet")).toBeVisible();
});
it("explains an expired login code", async () => {
  vi.stubGlobal("fetch", async () => new Response(null, { status: 401 }));
  render(<SignIn login={vi.fn()} message="" />);
  fireEvent.change(screen.getByLabelText("Sign-in code"), {
    target: { value: "invalid" },
  });
  await userEvent.click(screen.getByText("Sign in"));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "Invalid or expired",
  );
});
it("switches the active role and resets the workspace", async () => {
  vi.stubGlobal("scrollTo", vi.fn());
  vi.stubGlobal("fetch", async (url: string) => {
    const path = url.split("?")[0].slice(7);
    const routes: Record<string, unknown> = {
      "/auth/login": {
        access_token: "sample",
        expires_at: new Date(Date.now() + 60000).toISOString(),
      },
      "/me": { display_name: "Demo" },
      "/me/memberships": [
        { organization_id: "one", role: "OWNER" },
        { organization_id: "two", role: "VIEWER" },
      ],
      "/organizations": [org, { ...org, id: "two", name: "Second" }],
      "/me/invitations": [],
    };
    return Response.json(
      routes[path] ?? {
        total_count: 0,
        totals_by_currency: [],
        renewals_by_currency: [],
      },
    );
  });
  render(
    <MemoryRouter>
      <App />
    </MemoryRouter>,
  );
  fireEvent.change(screen.getByLabelText("Sign-in code"), {
    target: { value: "demo" },
  });
  await userEvent.click(screen.getByText("Sign in"));
  expect(await screen.findByText("Add subscription")).toBeEnabled();
  await userEvent.click(
    screen.getByRole("button", { name: "Switch organization" }),
  );
  await userEvent.click(screen.getByRole("button", { name: "Second" }));
  await waitFor(() =>
    expect(screen.queryByText("Add subscription")).toBeNull(),
  );
  expect(await screen.findByText("No subscriptions yet")).toBeVisible();
  expect(screen.queryByText("Add subscription")).toBeNull();
  expect(screen.getAllByText("Viewer").length).toBeGreaterThan(0);
});
it("blocks a contract with invalid currency precision before review", async () => {
  const fetcher = vi.fn(async (url: string) =>
    Response.json(
      url.includes("/plans")
        ? [
            {
              id: "p",
              active: true,
              name: "Annual",
              currency: "JPY",
              vendor_id: "v",
              default_unit_price: "300",
              pricing_model: "FLAT_RATE",
              billing_frequency: "ANNUAL",
            },
          ]
        : url.includes("/vendors")
          ? [{ id: "v", name: "Archive" }]
          : [],
    ),
  );
  vi.stubGlobal("fetch", fetcher);
  view(<Add />);
  await userEvent.click(screen.getByText("Add subscription"));
  await userEvent.type(
    await screen.findByLabelText("Subscription name"),
    "Test",
  );
  await userEvent.selectOptions(screen.getByLabelText("Vendor"), "Archive");
  await userEvent.selectOptions(screen.getByLabelText("Plan"), "Annual");
  fireEvent.change(screen.getByLabelText(/Unit price/), {
    target: { value: "1.25" },
  });
  await userEvent.click(screen.getByText("Review subscription"));
  expect(await screen.findByText(/valid currency precision/)).toBeVisible();
  expect(screen.queryByText("Confirm subscription")).toBeNull();
});

import { EmployeeForm, Assignments } from "./Employees";
import { Assign, Calculator, InventoryDetail } from "./Licences";
import type { S } from "./api";
const sample = {
  id: "slack",
  name: "Workspace",
  assigned: 16,
  purchased: 20,
  unassigned: 4,
  reserved: 0,
  minimum_seats: 18,
  eligible_seats: 2,
  currency: "AUD",
  eligible_on: "2027-01-04",
} as S["Inventory"];
it("creates a licence recipient without creating a login", async () => {
  const close = vi.fn();
  const fetcher = vi.fn(async () => Response.json([]));
  vi.stubGlobal("fetch", fetcher);
  view(<EmployeeForm close={close} />);
  for (const [name, value] of [
    ["Full name", "Sam Park"],
    ["Work email", "sam@example.com"],
    ["Employee reference", "P01"],
    ["Job title", "Designer"],
  ]) {
    fireEvent.change(await screen.findByLabelText(name), { target: { value } });
  }
  await userEvent.click(screen.getByText("Save employee"));
  await waitFor(() => expect(close).toHaveBeenCalledOnce());
  expect(fetcher).toHaveBeenCalledWith(
    "/api/v1/organizations/one/employees",
    expect.objectContaining({
      method: "POST",
      body: expect.stringContaining("sam@example.com"),
    }),
  );
});
it("requires selection and reports a concurrent capacity conflict", async () => {
  vi.stubGlobal("fetch", async (url: string) =>
    url.includes("/assignments")
      ? Response.json({ detail: "No seats available" }, { status: 409 })
      : Response.json([
          { id: "p", name: "Sam", reference: "P01", start_date: "2025-01-01" },
        ]),
  );
  view(<Assign row={sample} close={vi.fn()} />);
  expect(await screen.findByText("4 of 20 available")).toBeVisible();
  const submit = await screen.findByText("Confirm assignment");
  expect(submit).toBeDisabled();
  await userEvent.selectOptions(screen.getByRole("combobox"), "p");
  await userEvent.click(submit);
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "No seats available",
  );
});
it("uses server estimates and bounds the scenario at the eligible minimum", async () => {
  vi.stubGlobal("fetch", async (url: string) =>
    Response.json({
      current_annual: "3600",
      proposed_annual: "3240",
      annual_difference: "360",
      monthly_difference: url.includes("proposed=18") ? "30" : "15",
    }),
  );
  view(<Calculator row={sample} />);
  expect(await screen.findByText("A$30.00")).toBeVisible();
  const input = screen.getByRole("slider");
  expect(input).toHaveAttribute("min", "18");
  fireEvent.change(input, { target: { value: "19" } });
  expect(await screen.findByText("A$15.00")).toBeVisible();
});
it("keeps missing evidence distinct from inactivity", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json([
      {
        id: "a",
        subscription: "Workspace",
        source: "MANUAL",
        assigned_on: "2026-01-01",
        currency: "JPY",
        monthly_cost: "1250",
        classification: "UNKNOWN",
        current_seat: true,
      },
    ]),
  );
  view(<Assignments path="/employees/p" days="30" />);
  expect(await screen.findByText("Unknown")).toBeVisible();
  expect(screen.getByText(/¥1,250/)).toBeVisible();
  expect(screen.queryByText("Inactive candidate")).toBeNull();
});
it("never requests individual records for a viewer without entitlement", async () => {
  const fetcher = vi.fn(async () => Response.json({ items: [] }));
  vi.stubGlobal("fetch", fetcher);
  view(<InventoryDetail />, "VIEWER");
  expect(
    await screen.findByText("No current per-seat entitlement"),
  ).toBeVisible();
  expect(fetcher).toHaveBeenCalledTimes(1);
  expect(screen.queryByText("Assign licence")).toBeNull();
});

import { Integrations } from "./Integrations";
const directory = {
  id: "connect",
  source: "SYNTHETIC",
  name: "sample-demo",
  status: "DEMO",
  accounts: 16,
  matched: 11,
  unmatched: 5,
  reviews: 7,
  synced_at: "2026-01-01T00:00:00Z",
};
it("keeps configuration with owners and reports missing server settings", async () => {
  vi.stubGlobal("fetch", async (_: string, options: RequestInit) =>
    options.method === "POST"
      ? Response.json(
          { detail: "Set the GitHub App binding." },
          { status: 409 },
        )
      : Response.json([]),
  );
  view(<Integrations />);
  expect(screen.getByRole("status")).toHaveAttribute("aria-busy", "true");
  await userEvent.click(await screen.findByText("Configure GitHub App"));
  expect(await screen.findByRole("alert")).toHaveTextContent("binding");
});
it("labels fictional accounts and hides configuration from administrators", async () => {
  vi.stubGlobal("fetch", async () => Response.json([directory]));
  view(<Integrations />, "ADMIN");
  expect(await screen.findByText("Synthetic demo")).toBeVisible();
  expect(screen.queryByText("Connected")).toBeNull();
  expect(screen.queryByText("Configure GitHub App")).toBeNull();
  expect(screen.getByText("Sync now")).toBeEnabled();
});
it("explains attention and preserves last successful totals", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json([
      {
        ...directory,
        status: "ATTENTION",
        error: "PERMISSIONS",
        attempted_at: directory.synced_at,
      },
    ]),
  );
  view(<Integrations />);
  expect(await screen.findByRole("alert")).toHaveTextContent("Members read");
  expect(screen.getByText("16")).toBeVisible();
});
it("blocks overlapping syncs and offers owners a reconnect action", async () => {
  vi.stubGlobal("fetch", async () =>
    Response.json([
      { ...directory, status: "SYNCHRONIZING" },
      {
        ...directory,
        id: "two",
        source: "GITHUB_MEMBERSHIP",
        status: "DISCONNECTED",
      },
    ]),
  );
  view(<Integrations />);
  expect(await screen.findByText("Working…")).toBeDisabled();
  expect(screen.getByText("Reconnect")).toBeEnabled();
});
