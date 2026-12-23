import { lazy, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Plus, ArrowLeft, Search, ChevronRight, Pencil } from "lucide-react";
import {
  canManage,
  useData,
  useList,
  useWorkspace,
  useWrite,
  type Contract,
  type S,
} from "./api";
import {
  Load,
  Badge,
  Choice,
  Dialog,
  Empty,
  ErrorText,
  Header,
  Pager,
  VendorIcon,
} from "./ui";
import { codes, dateText, label, money, today } from "./format";

const Editor = lazy(() => import("./Editor"));
export const frequencies = ["MONTHLY", "QUARTERLY", "SEMIANNUAL", "ANNUAL"];
const statuses = [
  "ACTIVE",
  "SCHEDULED",
  "CANCELLATION_SCHEDULED",
  "CANCELLED",
  "EXPIRED",
];
export function Add() {
  const { role } = useWorkspace();
  const [open, set] = useState(false);
  return canManage(role) ? (
    <>
      <button className="primary" onClick={() => set(true)}>
        <Plus />
        Add subscription
      </button>
      {open && (
        <Dialog title="Add subscription" close={() => set(false)}>
          <Editor close={() => set(false)} />
        </Dialog>
      )}
    </>
  ) : null;
}
function SearchBox({
  initial,
  change,
}: {
  initial: string;
  change: (q: string) => void;
}) {
  const [q, set] = useState(initial);
  useEffect(() => set(initial), [initial]);
  useEffect(() => {
    if (q !== initial) {
      const id = setTimeout(() => change(q), 300);
      return () => clearTimeout(id);
    }
  }, [q, initial, change]);
  return (
    <label className="search">
      <Search />
      <input
        type="search"
        maxLength={120}
        aria-label="Search subscriptions"
        placeholder="Search subscriptions"
        value={q}
        onChange={(e) => set(e.target.value)}
      />
    </label>
  );
}
export function Subscriptions() {
  const vendors = useList<"VendorOut">("/vendors"),
    depts = useList<"DepartmentOut">("/departments");
  const [params, set] = useSearchParams();
  function apply(k: string, val: string) {
    const next = new URLSearchParams(params);
    next.delete("offset");
    if (val) next.set(k, val);
    else next.delete(k);
    set(next, { replace: true });
  }
  const filters: [string, string, string[][]][] = [
    ["vendor_id", "Vendors", vendors.map((v) => [v.id, v.name])],
    ["department_id", "Departments", depts.map((d) => [d.id, d.name])],
    ["status", "Statuses", statuses.map((s) => [s, label(s)])],
    ["billing_frequency", "Billing", frequencies.map((s) => [s, label(s)])],
    ["currency", "Currencies", codes.map((c) => [c, c])],
    [
      "renew_within",
      "Renewals",
      [7, 30, 90].map((n) => [String(n), "Next " + n + " days"]),
    ],
  ];
  const search = params.get("search") || "";
  const page = Number(params.get("offset")) / 10;
  const offset = Number.isSafeInteger(page) && page > 0 ? page * 10 : 0;
  const clear = () => set({});
  const filtered = !!search || filters.some(([k]) => params.has(k));
  return (
    <>
      <Header title="Subscriptions" report>
        <Add />
      </Header>
      <section className="panel tablebox">
        <div className="filters">
          <SearchBox initial={search} change={(q) => apply("search", q)} />
          {filters.map(([key, title, values]) => (
            <Choice
              key={key}
              title={title}
              value={params.get(key) || ""}
              options={[
                ["", title],
                ...values.map(([k, v]): [string, string] => [k, v]),
              ]}
              onChange={(v) => apply(key, v)}
            />
          ))}
          <button
            className="text"
            disabled={!filtered && !offset}
            onClick={clear}
          >
            Clear filters
          </button>
        </div>
        <Load>
          <Results
            {...{ vendors, depts, filtered, offset, clear }}
            go={(n) => apply("offset", n ? String(n) : "")}
            query={Object.fromEntries(params)}
          />
        </Load>
      </section>
    </>
  );
}
function Results({
  vendors,
  depts,
  filtered,
  offset,
  clear,
  go,
  query,
}: {
  vendors: S["VendorOut"][];
  depts: S["DepartmentOut"][];
  filtered: boolean;
  offset: number;
  clear: () => void;
  go: (n: number) => void;
  query: Record<string, string>;
}) {
  const { day } = useWorkspace();
  const rows = useData<Contract[]>("/subscriptions", {
    ...query,
    as_of: day,
    limit: 11,
    offset,
  });
  return (
    <>
      {!rows.length ? (
        <Empty>
          {filtered || offset ? (
            <>
              <h2>No matching subscriptions</h2>
              <button onClick={clear}>Clear filters</button>
            </>
          ) : (
            <h2>No subscriptions yet</h2>
          )}
        </Empty>
      ) : (
        <div className="scroll">
          <table className="contracts">
            <thead>
              <tr>
                {[
                  "Subscription",
                  "Department",
                  "Status",
                  "Seats",
                  "Billing",
                  "Monthly equiv.",
                  "Next renewal",
                  "",
                ].map((t, i) => (
                  <th className={i === 5 ? "num" : ""} key={t}>
                    {t}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 10).map((r) => {
                const vendor =
                  vendors.find((v) => v.id === r.vendor_id)?.name || "Vendor";
                return (
                  <tr key={r.id}>
                    <td>
                      <Link className="entity" to={"/subscriptions/" + r.id}>
                        <VendorIcon name={vendor} />
                        <span>
                          {r.name}
                          <small>{vendor}</small>
                        </span>
                      </Link>
                    </td>
                    <td>
                      {depts.find((d) => d.id === r.department_id)?.name ||
                        "Unallocated"}
                    </td>
                    <td>
                      <Badge value={r.status} />
                    </td>
                    <td>{r.pricing_model === "PER_SEAT" ? r.quantity : "—"}</td>
                    <td>{label(r.billing_frequency)}</td>
                    <td className="num">
                      <strong>{money(r.monthly_equivalent, r.currency)}</strong>
                    </td>
                    <td>{dateText(r.next_renewal)}</td>
                    <td>
                      <Link
                        to={"/subscriptions/" + r.id}
                        aria-label={"Details for " + r.name}
                      >
                        <ChevronRight />
                      </Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      <Pager offset={offset} size={10} more={rows.length > 10} go={go} />
    </>
  );
}
export function Details() {
  const { id } = useParams(),
    { day, role, org } = useWorkspace();
  const row = useData<Contract>("/subscriptions/" + id, { as_of: day });
  const plan = useData<S["PlanOut"]>("/plans/" + row.plan_id);
  const vendor = useData<S["VendorOut"]>("/vendors/" + row.vendor_id);
  const departments = useList<"DepartmentOut">("/departments");
  const [mode, set] = useState("");
  const close = () => set("");
  const now = today(org.timezone);
  const closed = !!(
    (row.cancellation_effective_date &&
      row.cancellation_effective_date <= now) ||
    (row.end_date && row.end_date <= now)
  );
  const cost = (v: string) => money(v, row.currency);
  const attrs = {
    Vendor: vendor.name,
    Plan: plan.name,
    Department:
      departments.find((d) => d.id === row.department_id)?.name ||
      "Unallocated",
    "Pricing model": label(row.pricing_model),
    "Contracted unit price": cost(row.unit_price),
    "Purchased seats":
      row.pricing_model === "FLAT_RATE" ? "Not applicable" : row.quantity,
    "Billing frequency": label(row.billing_frequency),
    Currency: row.currency,
    "Start date": dateText(row.start_date),
    "End date (exclusive)": dateText(row.end_date),
    "Auto-renewal": row.auto_renew ? "Enabled" : "Disabled",
    "Next renewal": dateText(row.next_renewal),
  };
  return (
    <>
      <Link className="back" to="/subscriptions">
        <ArrowLeft />
        Subscriptions
      </Link>
      <Header title={row.name} report>
        {canManage(role) &&
          !closed &&
          (row.cancellation_effective_date ? (
            <button onClick={() => set("Withdraw cancellation")}>
              Withdraw cancellation
            </button>
          ) : (
            <>
              <button
                className="danger"
                onClick={() => set("Cancel subscription")}
              >
                Cancel subscription
              </button>
              <button
                className="primary"
                onClick={() => set("Edit subscription")}
              >
                <Pencil />
                Edit subscription
              </button>
            </>
          ))}
      </Header>
      <div className="panel pad">
        <div className="between">
          <h2>Contract terms</h2>
          {row.pricing_model === "PER_SEAT" && (
            <Link className="text" to={"/licences/" + row.id}>
              Licence assignments <ChevronRight />
            </Link>
          )}
          <Badge value={row.status} />
        </div>
        {row.cancellation_effective_date && (
          <p className="warning">
            Cancellation effective {dateText(row.cancellation_effective_date)} ·
            Service and recurring costs stop on this date.
          </p>
        )}
        <div className="strip">
          {[
            ["Period charge", row.period_amount],
            ["Monthly equivalent", row.monthly_equivalent],
            ["Annualized cost", row.annualized_cost],
          ].map(([k, v]) => (
            <div key={k}>
              <small>{k}</small>
              <h2>{cost(v)}</h2>
            </div>
          ))}
        </div>
        <dl>
          {Object.entries(attrs).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </div>
      {mode && (
        <Dialog title={mode} close={close}>
          {mode.startsWith("Edit") ? (
            <Editor row={row} close={close} />
          ) : (
            <Cancellation row={row} close={close} />
          )}
        </Dialog>
      )}
    </>
  );
}
export function Cancellation({
  row,
  close,
}: {
  row: Contract;
  close: () => void;
}) {
  const [date, set] = useState("");
  const { org } = useWorkspace();
  const write = useWrite(close);
  const withdraw = !!row.cancellation_effective_date;
  const now = today(org.timezone);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        write.mutate({
          path: "/subscriptions/" + row.id + (withdraw ? "/resume" : "/cancel"),
          body: withdraw ? undefined : { effective_date: date || null },
        });
      }}
    >
      {withdraw ? (
        <p>
          Keep {row.name} in service under its existing contract terms? The
          scheduled cancellation will be removed.
        </p>
      ) : (
        <>
          <label>
            Effective date
            <input
              type="date"
              min={now}
              value={date}
              onChange={(e) => set(e.target.value)}
            />
          </label>
          <p>
            Leave blank for immediate cancellation. Service, recurring costs and
            projections stop on {dateText(date || now)}. The record is retained.
            Completed cancellations cannot be reversed.
          </p>
        </>
      )}
      <ErrorText error={write.error} />
      <div className="actions">
        <button type="button" onClick={close}>
          Go back
        </button>
        <button
          className={withdraw ? "primary" : "danger"}
          disabled={write.isPending}
        >
          {withdraw ? "Confirm withdrawal" : "Confirm cancellation"}
        </button>
      </div>
    </form>
  );
}
