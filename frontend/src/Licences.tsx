import { useState, type ComponentType } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowRight,
  ArrowLeft,
  Plus,
  ScanLine,
  ChartPie,
  UserRoundCheck,
  Armchair,
  Scale,
} from "lucide-react";
import {
  canManage,
  useData,
  useList,
  useWorkspace,
  useWrite,
  type S,
} from "./api";
import {
  Choice,
  Header,
  VendorIcon,
  Empty,
  Dialog,
  Load,
  ErrorText,
  Pager,
  Currency,
} from "./ui";
import { dateText, money, codes } from "./format";
import { Assignments, type Close } from "./Employees";
type Row = S["Inventory"];
const endpoint = "/analytics/licence-utilization";
export const pct = (value?: string | null) =>
  value == null ? "—" : value.replace(/\.0$/, "") + "%";
export function Threshold({
  days,
  change,
}: {
  days: string;
  change: (v: string) => void;
}) {
  return (
    <Choice
      title="Inactivity threshold"
      value={days}
      onChange={change}
      options={["30", "60", "90"].map((v) => [v, v + " days"])}
    />
  );
}
export function Meter({ row }: { row: S["Counts"] }) {
  return (
    <div className="seatmeter">
      <div>
        <i style={{ width: pct(row.utilization) }} />
      </div>
      <strong>{pct(row.utilization)}</strong>
    </div>
  );
}
export function Snapshot() {
  const { day, code } = useWorkspace();
  const { totals: t, amounts } = useData<S["Report"]>(endpoint, {
    as_of: day,
    limit: 1,
  });
  const value = amounts.find((x) => x.currency === code);
  if (!t.purchased) return null;
  return (
    <Link className="panel snapshot" to="/optimization">
      <div className="inline">
        <i className="tint">
          <ChartPie />
        </i>
        <div>
          <h3>Licence allocation</h3>
          <small>
            {t.assigned} of {t.purchased} assigned · All currencies
          </small>
        </div>
      </div>
      <Meter row={t} />
      <div>
        <strong>{value ? money(value.unassigned_monthly, code) : "—"}</strong>
        <small>Unassigned / mo · {code}</small>
      </div>
      <div>
        <strong>{t.review}</strong>
        <small>Assigned for review</small>
      </div>
      <span className="inline text">
        Optimization <ArrowRight />
      </span>
    </Link>
  );
}

export function Licences({ opt = false }: { opt?: boolean }) {
  const { day, role, code } = useWorkspace();
  const [days, change] = useState("30"),
    [offset, go] = useState(0),
    [filters, set] = useState<Record<string, string>>({});
  const vendors = useList<"VendorOut">("/vendors"),
    teams = useList<"DepartmentOut">("/departments");
  const pick = (key: string, title: string, values: string[][]) => (
    <Choice
      title={title}
      options={[
        ["", title],
        ...values.map(([id, name]): [string, string] => [id, name]),
      ]}
      value={filters[key] || ""}
      onChange={(v) => {
        go(0);
        set({ ...filters, [key]: v });
      }}
    />
  );
  const args = {
    ...filters,
    focus: filters.focus || (opt ? "opportunities" : ""),
    currency: opt ? code : filters.currency,
    offset,
    limit: 8,
    as_of: day,
    days,
  };
  const {
    totals: t,
    items,
    count,
    amounts,
  } = useData<S["Report"]>(endpoint, args);
  const [scenario, open] = useState<Row>();
  const admin = canManage(role);
  const a = amounts[0];
  return (
    <>
      <Header title={opt ? "Optimization" : "Licences"} report>
        {opt && <Currency />}
        <Threshold
          days={days}
          change={(v) => {
            change(v);
            go(0);
          }}
        />
      </Header>
      <div className="switchline">
        <div className="toggle">
          <Link aria-current={!opt ? "page" : undefined} to="/licences">
            Seat inventory
          </Link>
          <Link aria-current={opt ? "page" : undefined} to="/optimization">
            Optimization
          </Link>
        </div>
        <small>
          {opt
            ? "Review estimates only · No external changes"
            : "Usage evidence · " + days + " days ending " + dateText(day)}
        </small>
      </div>
      {opt ? (
        <div className="valuation">
          {[
            [
              "Unassigned cost",
              a?.unassigned_monthly,
              a?.unassigned_annual,
              "Open seats",
            ],
            [
              "Assigned for review",
              a?.review_monthly,
              a?.review_annual,
              "Inactivity or departure",
            ],
            [
              "Estimated reduction",
              a?.eligible_monthly,
              a?.eligible_annual,
              "Eligible open seats at renewal",
            ],
          ].map(([k, m, y, info]) => (
            <div
              className="panel"
              data-large={m && money(m, code).length > 12 ? true : undefined}
              key={k}
            >
              <h3>{k}</h3>
              <strong>
                {m ? money(m, code) : "—"} <small>/ mo</small>
              </strong>
              <p>{y ? money(y, code) : "—"} annually</p>
              <small>{info}</small>
            </div>
          ))}
        </div>
      ) : (
        <div className="inventory panel">
          {[
            [Armchair, "Purchased", t.purchased],
            [UserRoundCheck, "Assigned", t.assigned],
            [ScanLine, "Unassigned", t.unassigned],
            [ChartPie, "Allocation", pct(t.utilization)],
            [Scale, "Evidence coverage", pct(t.coverage)],
          ].map(([Icon, k, n], i) => {
            const Symbol = Icon as ComponentType;
            return (
              <div key={i}>
                <span>
                  <Symbol />
                  {String(k)}
                </span>
                <strong>{String(n)}</strong>
              </div>
            );
          })}
        </div>
      )}
      {opt ? (
        <p className="note5">
          Only open seats with confirmed terms qualify. The estimate is part of
          unassigned cost.
        </p>
      ) : (
        <div className="signals">
          {[
            [t.recent, "Recently active"],
            [t.inactive, "Inactive candidates"],
            [t.departed, "Departed"],
            [t.unknown, "Unknown"],
            [t.stale, "Stale evidence"],
            [t.new, "New"],
          ].map(([n, k], i) => (
            <span key={k}>
              <i className={"dot5 d" + i} />
              {k} <b>{n}</b>
            </span>
          ))}
        </div>
      )}
      {opt && (
        <div className="oppkey">
          <span>
            <i className="dot5" />
            Other assigned
          </span>
          <span>
            <i className="dot5 d1" />
            For review
          </span>
          <span>
            <i className="dot5 d3" />
            Open
          </span>
        </div>
      )}
      <section className="panel tablebox">
        <div className="filters">
          {pick(
            "vendor_id",
            "All vendors",
            vendors.map((x) => [x.id, x.name]),
          )}
          {pick(
            "department_id",
            "All departments",
            teams.map((x) => [x.id, x.name]),
          )}
          {!opt &&
            pick(
              "currency",
              "All currencies",
              codes.map((c) => [c, c]),
            )}
          {pick("focus", opt ? "All opportunities" : "All licences", [
            ["unassigned", "Unassigned seats"],
            ["review", "Assigned for review"],
            ["missing", "Evidence gaps"],
            ...(opt ? [] : [["complete", "Full evidence"]]),
            ["renewing", "Renewing within 30 days"],
          ])}
          <button
            className="text"
            onClick={() => {
              set({});
              go(0);
            }}
          >
            Reset
          </button>
        </div>
        {!items.length ? (
          <Empty>No matching contracts</Empty>
        ) : opt ? (
          <div>
            {items.map((r) => (
              <div className="opportunity" key={r.id}>
                <div>
                  <Link className="entity" to={"/licences/" + r.id}>
                    <VendorIcon name={r.vendor} />
                    <span>
                      {r.name}
                      <small>Renewal · {dateText(r.next_renewal)}</small>
                    </span>
                  </Link>
                  <p className="reason5">{r.action}</p>
                </div>
                <div>
                  <strong>
                    {r.unassigned} open · {r.review} for review
                  </strong>
                  <div className="segments5" aria-hidden="true">
                    <i
                      style={{
                        width:
                          ((r.assigned - r.review) * 100) / r.purchased + "%",
                      }}
                    />
                    <i
                      style={{ width: (r.review * 100) / r.purchased + "%" }}
                    />
                  </div>
                  <small>
                    {r.departed} departed · {r.inactive} inactive ·{" "}
                    {r.assigned - r.usable} without usable evidence
                  </small>
                  <small>
                    {r.restriction} · Minimum {r.minimum_seats ?? "unknown"}
                  </small>
                </div>
                <div
                  className={"value5 " + (r.eligible_seats ? "eligible5" : "")}
                >
                  <small>Eligible · {r.eligible_seats} seats</small>
                  <strong>
                    {money(r.amounts.eligible_monthly, code)} / mo
                  </strong>
                  <small>
                    {money(r.amounts.eligible_annual, code)} annually
                  </small>
                </div>
                {admin && r.eligible_seats ? (
                  <button className="outline5" onClick={() => open(r)}>
                    Scenario
                  </button>
                ) : (
                  <Link className="text" to={"/licences/" + r.id}>
                    Review <ArrowRight />
                  </Link>
                )}
                <details>
                  <summary>Cost breakdown</summary>Unassigned ·{" "}
                  {money(r.amounts.unassigned_monthly, code)} monthly ·{" "}
                  {money(r.amounts.unassigned_annual, code)} annually
                  <br />
                  Assigned for review · {money(
                    r.amounts.review_monthly,
                    code,
                  )}{" "}
                  monthly · {money(r.amounts.review_annual, code)} annually
                </details>
              </div>
            ))}
          </div>
        ) : (
          <div className="scroll">
            <table className="lictable">
              <thead>
                <tr>
                  {[
                    "Subscription",
                    "Assigned",
                    "Open",
                    "Allocation",
                    "Evidence",
                    "Unassigned / mo",
                    "Renewal",
                    "",
                  ].map((k) => (
                    <th
                      key={k}
                      className={k.startsWith("Unassigned") ? "num" : ""}
                    >
                      {k}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id}>
                    <td>
                      <Link className="entity" to={"/licences/" + r.id}>
                        <VendorIcon name={r.vendor} />
                        <span>
                          {r.name}
                          <small>{r.vendor}</small>
                        </span>
                      </Link>
                    </td>
                    <td>
                      {r.assigned} / {r.purchased}
                    </td>
                    <td>{r.unassigned}</td>
                    <td>
                      <Meter row={r} />
                    </td>
                    <td>
                      <span
                        className={
                          "badge " + (r.coverage === "100.0" ? "ACTIVE" : "")
                        }
                      >
                        {pct(r.coverage)}
                      </span>
                    </td>
                    <td className="num">
                      {money(r.amounts.unassigned_monthly, r.currency)}
                    </td>
                    <td>{dateText(r.next_renewal)}</td>
                    <td>
                      <Link className="text" to={"/licences/" + r.id}>
                        {admin ? "Manage" : "View"}
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <Pager size={8} offset={offset} more={count > offset + 8} go={go} />
      </section>
      <p className="note5">
        Coverage counts recently active and sufficiently evidenced inactive
        seats among all assignments. Missing information does not establish
        inactivity. Departments refer to the contract owner.
      </p>
      {scenario && (
        <Dialog title="Reduction scenario" close={() => open(undefined)}>
          <Calculator row={scenario} />
        </Dialog>
      )}
    </>
  );
}

export function Calculator({ row: r }: { row: Row }) {
  const floor = r.purchased - r.eligible_seats;
  const [n, set] = useState(floor);
  return (
    <>
      <h3>{r.name}</h3>
      <p>
        {r.assigned} assigned · {r.reserved} reserved · {r.purchased} purchased
        · Minimum {r.minimum_seats}
      </p>
      <label className="slider">
        Proposed quantity · {n}
        <input
          type="range"
          min={floor}
          max={r.purchased}
          value={n}
          onChange={(e) => set(+e.target.value)}
        />
      </label>
      <Load>
        <Estimate row={r} n={n} />
      </Load>
      <small>
        Earliest eligible renewal · {dateText(r.eligible_on)}. Preview only. No
        contract or provider changes.
      </small>
    </>
  );
}
function Estimate({ row, n }: { row: Row; n: number }) {
  const { day } = useWorkspace();
  const s = useData<S["Scenario"]>("/subscriptions/" + row.id + "/scenario", {
    as_of: day,
    proposed: n,
  });
  return (
    <dl className="estimate">
      {Object.entries({
        "Current annual cost": s.current_annual,
        "Proposed annual cost": s.proposed_annual,
        "Annual reduction": s.annual_difference,
        "Monthly equivalent": s.monthly_difference,
      }).map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{money(v, row.currency)}</dd>
        </div>
      ))}
    </dl>
  );
}

export function InventoryDetail() {
  const { id } = useParams(),
    { day, role } = useWorkspace();
  const [mode, set] = useState(""),
    [days, change] = useState("30");
  const close = () => set("");
  const r = useData<S["Report"]>(endpoint, {
    subscription_id: id,
    as_of: day,
    days,
  }).items[0];
  const admin = canManage(role);
  return (
    <>
      <Link className="back" to="/licences">
        <ArrowLeft />
        Licences
      </Link>
      <Header title={r?.name || "Licence history"} report>
        <Threshold days={days} change={change} />
        {admin && r && (
          <>
            <button onClick={() => set("Seat terms")}>Seat terms</button>
            <button
              className="primary"
              disabled={r.unassigned <= r.reserved}
              onClick={() => set("Assign licence")}
            >
              <Plus />
              {r.unassigned > r.reserved ? "Assign licence" : "Fully allocated"}
            </button>
          </>
        )}
      </Header>
      {r ? (
        <section className="panel pad">
          <div className="between">
            <h2>
              {r.assigned} of {r.purchased} assigned ·{" "}
              {Math.max(0, r.unassigned - r.reserved)} available
            </h2>
            <Meter row={r} />
          </div>
          <dl>
            {Object.entries({
              "Recent activity": r.recent,
              "Evidence coverage": pct(r.coverage),
              "Inactive candidates": r.inactive,
              "Departed employees": r.departed,
              "Unassigned / mo": money(
                r.amounts.unassigned_monthly,
                r.currency,
              ),
              "Reduction terms":
                r.restriction + " · Minimum " + (r.minimum_seats ?? "unknown"),
            }).map(([k, v]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd>{v}</dd>
              </div>
            ))}
          </dl>
          <Link className="text mt-4" to={"/subscriptions/" + r.id}>
            Contract details <ArrowRight />
          </Link>
        </section>
      ) : (
        <Empty>No current per-seat entitlement</Empty>
      )}
      {admin && (
        <Assignments key={id} path={"/subscriptions/" + id} days={days} />
      )}
      {mode && r && (
        <Dialog title={mode} close={close}>
          {mode === "Seat terms" ? (
            <Terms row={r} close={close} />
          ) : (
            <Assign row={r} close={close} />
          )}
        </Dialog>
      )}
    </>
  );
}
function Terms({ row, close }: { row: Row } & Close) {
  const write = useWrite(close);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        write.mutate({
          path: "/subscriptions/" + row.id + "/seat-terms",
          method: "PATCH",
          body: {
            minimum_seats: Number(f.get("minimum")) || null,
            reduction_policy: f.get("policy"),
          },
        });
      }}
    >
      <p>
        Record verified contract terms for {row.name}. This updates estimates
        only.
      </p>
      <label>
        Minimum seats
        <input
          name="minimum"
          type="number"
          min="1"
          max={row.purchased}
          defaultValue={row.minimum_seats ?? ""}
        />
      </label>
      <label>
        Reduction eligibility
        <select name="policy" defaultValue={row.reduction_policy}>
          <option value="UNKNOWN">Unknown</option>
          <option value="RENEWAL">At renewal</option>
          <option value="BLOCKED">Restricted</option>
        </select>
      </label>
      <ErrorText error={write.error} />
      <button className="primary" disabled={write.isPending}>
        Confirm terms
      </button>
    </form>
  );
}
export function Assign({
  row,
  employee,
  close,
}: { row?: Row; employee?: S["Person"] } & Close) {
  const { day } = useWorkspace();
  const [search, set] = useState(""),
    [offset, go] = useState(0);
  return (
    <>
      <p>
        {row?.name || employee?.name} · {dateText(day)}
      </p>
      {row && (
        <div className="capacity5">
          <strong>
            {Math.max(0, row.unassigned - row.reserved)} of {row.purchased}{" "}
            available
          </strong>
          <Meter row={row} />
        </div>
      )}
      {row && (
        <label className="slider">
          Find employee
          <input
            value={search}
            maxLength={120}
            onChange={(e) => {
              go(0);
              set(e.target.value);
            }}
            placeholder="Name or email"
          />
        </label>
      )}
      <Load>
        <Picker
          key={search + offset}
          {...{ row, employee, close, search, offset, go }}
        />
      </Load>
    </>
  );
}
function Picker({
  row,
  employee,
  close,
  search,
  offset,
  go,
}: {
  row?: Row;
  employee?: S["Person"];
  search: string;
  offset: number;
  go: (v: number) => void;
} & Close) {
  const { day } = useWorkspace();
  const [selected, set] = useState("");
  const write = useWrite(close);
  const result = useData<S["Person"][] | S["Report"]>(
    row ? "/employees" : endpoint,
    {
      search,
      available_for: row?.id,
      as_of: day,
      limit: 11,
      offset,
      focus: row ? undefined : "unassigned",
    },
  );
  const choices = Array.isArray(result)
    ? result.map((e) => ({
        id: e.id,
        title: e.name + " · " + e.reference,
        disabled: !!e.end_date || e.start_date > day,
      }))
    : result.items.map((r) => ({
        id: r.id,
        title:
          r.name +
          " · " +
          Math.max(0, r.unassigned - r.reserved) +
          " available",
        disabled: r.unassigned <= r.reserved,
      }));
  return (
    <>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          write.mutate({
            path: "/subscriptions/" + (row?.id || selected) + "/assignments",
            body: { employee_id: employee?.id || selected, effective_on: day },
          });
        }}
      >
        <label>
          {row ? "Employee" : "Subscription"}
          <select
            required
            value={selected}
            onChange={(e) => set(e.target.value)}
          >
            <option value="">Choose {row ? "employee" : "subscription"}</option>
            {choices.slice(0, 10).map((c) => (
              <option key={c.id} value={c.id} disabled={c.disabled}>
                {c.title}
              </option>
            ))}
          </select>
        </label>
        <small>Records one internal seat. No external access is granted.</small>
        <ErrorText error={write.error} />
        <button className="primary" disabled={!selected || write.isPending}>
          Confirm assignment
        </button>
      </form>
      <Pager size={10} offset={offset} more={choices.length > 10} go={go} />
    </>
  );
}
