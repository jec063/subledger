import { Snapshot } from "./Licences";
import { lazy, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  CalendarClock,
  ChevronRight,
  Layers3,
  Wallet,
  ChartNoAxesCombined,
} from "lucide-react";
import Decimal from "decimal.js";
import { useData, useList, useWorkspace, type S } from "./api";
import { Currency, Empty, Header, VendorIcon, WindowPicker } from "./ui";
import { addDays, dateText, distance, label, money } from "./format";
import { Add } from "./Subscriptions";

const Departments = lazy(() => import("./DepartmentsChart"));
type Group = S["Group"];
export function Overview() {
  const { day, days, code } = useWorkspace();
  const data = useData<S["Summary"]>("/analytics/summary", {
    as_of: day,
    days,
  });
  const total = data.totals_by_currency.find((r) => r.currency === code);
  const due = data.renewals_by_currency.find((r) => r.currency === code);
  const metrics = [
    {
      icon: Wallet,
      name: "Monthly equivalent",
      amount: total ? money(total.monthly_equivalent, code) : "—",
      note: code + " · Recurring spend",
    },
    {
      icon: ChartNoAxesCombined,
      name: "Annualized cost",
      amount: total ? money(total.annualized_cost, code) : "—",
      note: code + " · Current run rate",
    },
    {
      icon: Layers3,
      name: "Active subscriptions",
      amount: data.active_count,
      note: data.total_count + " total · " + data.purchased_seats + " seats",
    },
    {
      icon: CalendarClock,
      name: "Upcoming renewals",
      amount: data.upcoming_renewal_count,
      note: money(due?.amount || "0", code) + " due in " + code,
    },
  ];
  return (
    <>
      <Header title="Overview" report>
        <Currency />
        <WindowPicker />
        <Add />
      </Header>
      {!data.total_count ? (
        <Empty>
          <h2>No subscriptions yet</h2>Financial reports will appear after the
          first contract is added.
        </Empty>
      ) : (
        <>
          <div className="metrics">
            {metrics.map(({ icon: Icon, name, amount, note }, i) => (
              <article className="panel metric" key={name}>
                <div>
                  <i className={"tint t" + i}>
                    <Icon />
                  </i>
                  {name}
                </div>
                <strong>{amount}</strong>
                <span>{note}</span>
              </article>
            ))}
          </div>
          <div className="scope">
            <span>Counts include all currencies</span>
            <Link to="/subscriptions?status=CANCELLATION_SCHEDULED">
              {data.scheduled_cancellation_count} scheduled{" "}
              {data.scheduled_cancellation_count === 1
                ? "cancellation"
                : "cancellations"}{" "}
              <ChevronRight />
            </Link>
          </div>
          {total ? (
            <div className="charts">
              <VendorChart
                rows={data.by_vendor.filter((r) => r.currency === code)}
              />
              <Departments
                rows={data.by_department.filter((r) => r.currency === code)}
                total={total}
              />
            </div>
          ) : (
            <Empty>
              No active contracts in {code}. Choose another currency.
            </Empty>
          )}
          <Snapshot />
          <Preview />
        </>
      )}
    </>
  );
}
function VendorChart({ rows }: { rows: Group[] }) {
  const { code } = useWorkspace();
  const [annual, set] = useState(false),
    [expanded, expand] = useState(false);
  const key = annual ? "annualized_cost" : "monthly_equivalent";
  return (
    <section className="panel chart">
      <div className="between">
        <h2>Spend by vendor</h2>
        <div className="toggle">
          {["Monthly", "Annual"].map((v, i) => (
            <button
              key={v}
              aria-pressed={annual === !!i}
              onClick={() => set(!!i)}
            >
              {v}
            </button>
          ))}
        </div>
      </div>
      <div className="bars">
        {rows.slice(0, expanded ? undefined : 6).map((r) => {
          const val = money(r[key], code);
          const width = Number(rows[0].annualized_cost)
            ? new Decimal(r.annualized_cost)
                .div(rows[0].annualized_cost)
                .times(100)
                .toNumber()
            : 0;
          return (
            <Link
              key={r.id}
              className="bar"
              to={"/subscriptions?vendor_id=" + r.id + "&currency=" + code}
              title={r.name + " · " + val}
            >
              <span>{r.name}</span>
              <div>
                <i style={{ width: width + "%" }} />
              </div>
              <strong>{val}</strong>
            </Link>
          );
        })}
      </div>
      {rows.length > 6 && (
        <button className="text" onClick={() => expand(!expanded)}>
          {expanded ? "Show fewer" : "Show all " + rows.length + " vendors"}{" "}
          <ArrowRight />
        </button>
      )}
    </section>
  );
}
function Preview() {
  const { day, days } = useWorkspace();
  const rows = useData<S["Renewal"][]>("/renewals", {
    as_of: day,
    days,
    limit: 5,
  });
  return <RenewalTable compact rows={rows} />;
}
export function RenewalTable({
  rows,
  compact = false,
}: {
  rows: S["Renewal"][];
  compact?: boolean;
}) {
  const vendors = useList<"VendorOut">("/vendors");
  const { day } = useWorkspace();
  return (
    <section className="panel tablebox">
      <div className="between pad">
        <h2>{compact ? "Upcoming renewals" : "Renewal schedule"}</h2>
        {compact ? (
          <Link className="text" to="/renewals">
            View all <ArrowRight />
          </Link>
        ) : (
          <small>Projected charges</small>
        )}
      </div>
      {!rows.length ? (
        <Empty>No renewals in this window.</Empty>
      ) : (
        <div className="scroll">
          <table className="renewals">
            <thead>
              <tr>
                <th>Subscription</th>
                <th>Billing</th>
                <th>Renewal date</th>
                <th>Time remaining</th>
                <th className="num">Expected charge</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const vendor =
                  vendors.find((v) => v.id === r.vendor_id)?.name || "Vendor";
                const n = distance(day, r.renewal_date);
                return (
                  <tr key={r.subscription_id + r.renewal_date}>
                    <td>
                      <Link
                        className="entity"
                        to={"/subscriptions/" + r.subscription_id}
                      >
                        <VendorIcon name={vendor} />
                        <span>
                          {r.name}
                          <small>{vendor}</small>
                        </span>
                      </Link>
                    </td>
                    <td>{label(r.billing_frequency)}</td>
                    <td>
                      {dateText(r.renewal_date)}
                      {!compact && (
                        <small className="block">
                          {n === 0
                            ? "On reference date"
                            : n <= 7
                              ? "Next 7 days"
                              : r.renewal_date.slice(0, 7) === day.slice(0, 7)
                                ? "Later this month"
                                : "Later"}
                        </small>
                      )}
                    </td>
                    <td>
                      <span className={"badge " + (n <= 7 ? "soon" : "")}>
                        {n === 0
                          ? "On reference date"
                          : n === 1
                            ? "1 day"
                            : n + " days"}
                      </span>
                    </td>
                    <td className="num">
                      <strong>{money(r.amount, r.currency)}</strong>{" "}
                      <small>{r.currency}</small>
                    </td>
                    <td>
                      <Link
                        aria-label={"View " + r.name}
                        to={"/subscriptions/" + r.subscription_id}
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
    </section>
  );
}
export function Renewals() {
  const { days, setDays, day, code } = useWorkspace();
  const [end, setEnd] = useState(""),
    [filter, setFilter] = useState(false);
  const valid = end && distance(day, end) >= 0 && distance(day, end) < 366;
  return (
    <>
      <Header title="Renewals" report>
        <Currency />
      </Header>
      <div className="panel pad between controls">
        <div className="toggle">
          {[7, 30, 90].map((n) => (
            <button
              key={n}
              aria-pressed={!end && days === n}
              onClick={() => {
                setDays(n);
                setEnd("");
              }}
            >
              {n} days
            </button>
          ))}
        </div>
        <label className="inline">
          Through{" "}
          <input
            type="date"
            min={day}
            max={addDays(day, 365)}
            value={end || addDays(day, days - 1)}
            onChange={(e) => setEnd(e.target.value)}
          />
        </label>
        <label className="inline">
          <input
            type="checkbox"
            checked={filter}
            onChange={(e) => setFilter(e.target.checked)}
          />
          {code} only
        </label>
      </div>
      {end && !valid ? (
        <p role="alert">
          Select an end date within 366 days of the reference date.
        </p>
      ) : (
        <Schedule end={end} filter={filter} />
      )}
    </>
  );
}
function Schedule({ end, filter }: { end: string; filter: boolean }) {
  const { day, days, code } = useWorkspace();
  const query = end
    ? { as_of: day, until: addDays(end, 1) }
    : { as_of: day, days };
  const data = useData<S["Summary"]>("/analytics/summary", query);
  const rows = useList<"Renewal">("/renewals", query).filter(
    (r) => !filter || r.currency === code,
  );
  return (
    <>
      <div className="strip">
        <div>
          <small>{filter ? code : "All currencies"} · Occurrences</small>
          <h2>{rows.length}</h2>
        </div>
        {data.renewals_by_currency
          .filter((r) => !filter || r.currency === code)
          .map((r) => (
            <div key={r.currency}>
              <small>{r.currency} · Expected</small>
              <h2>{money(r.amount, r.currency)}</h2>
            </div>
          ))}
      </div>
      <RenewalTable rows={rows} />
    </>
  );
}
