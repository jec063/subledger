import { useState, type FormEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Plus, Search, ChevronRight } from "lucide-react";
import { useData, useList, useWorkspace, useWrite, type S } from "./api";
import {
  Header,
  Dialog,
  Empty,
  ErrorText,
  Choice,
  Pager,
  VendorIcon,
  Load,
} from "./ui";
import { dateText, label, money } from "./format";
import { Assign, Threshold } from "./Licences";

type Person = S["Person"];
type Seat = S["Seat"];
export type Close = { close: () => void };
export function EmployeeForm({ row, close }: { row?: Person } & Close) {
  const teams = useList<"DepartmentOut">("/departments");
  const { day } = useWorkspace();
  const write = useWrite(close);
  function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const body = Object.fromEntries(new FormData(e.currentTarget));
    write.mutate({
      path: "/employees" + (row ? "/" + row.id : ""),
      method: row ? "PATCH" : "POST",
      body: { ...body, department_id: body.department_id || null },
    });
  }
  return (
    <form onSubmit={save}>
      <label>
        Full name
        <input name="name" required maxLength={120} defaultValue={row?.name} />
      </label>
      <label>
        Work email
        <input
          name="work_email"
          type="email"
          required
          defaultValue={row?.work_email}
        />
      </label>
      <div className="pair">
        <label>
          Employee reference
          <input
            name="reference"
            required
            maxLength={120}
            defaultValue={row?.reference}
          />
        </label>
        <label>
          Job title
          <input
            name="job_title"
            required
            maxLength={120}
            defaultValue={row?.job_title}
          />
        </label>
      </div>
      <label>
        Department
        <select name="department_id" defaultValue={row?.department_id || ""}>
          <option value="">Unallocated</option>
          {teams.map((d) => (
            <option key={d.id} value={d.id}>
              {d.name}
            </option>
          ))}
        </select>
      </label>
      {!row && (
        <label>
          Start date
          <input name="start_date" type="date" required defaultValue={day} />
        </label>
      )}
      {!row?.end_date && (
        <label>
          Employment status
          <select name="status" defaultValue={row?.status}>
            <option value="ACTIVE">Active</option>
            <option value="ON_LEAVE">On leave</option>
          </select>
        </label>
      )}
      <ErrorText error={write.error} />
      <button className="primary" disabled={write.isPending}>
        Save employee
      </button>
    </form>
  );
}

export function Employees() {
  const teams = useList<"DepartmentOut">("/departments");
  const [open, set] = useState(false),
    [offset, go] = useState(0),
    [filters, change] = useState<Record<string, string>>({});
  function apply(key: string, value: string) {
    go(0);
    change({ ...filters, [key]: value });
  }
  return (
    <>
      <Header title="Employees" report>
        <button className="primary" onClick={() => set(true)}>
          <Plus />
          Add employee
        </button>
      </Header>
      <p className="explain">
        Employees receive software licences. Manage SubLedger access under{" "}
        <Link className="text" to="/team">
          Team
        </Link>
        .
      </p>
      <section className="panel tablebox">
        <div className="filters">
          <label className="search">
            <Search />
            <input
              type="search"
              aria-label="Find employee"
              placeholder="Name, email or reference"
              maxLength={120}
              value={filters.search || ""}
              onChange={(e) => apply("search", e.target.value)}
            />
          </label>
          <Choice
            title="Department"
            value={filters.department_id || ""}
            options={[
              ["", "All departments"],
              ...teams.map((d): [string, string] => [d.id, d.name]),
            ]}
            onChange={(v) => apply("department_id", v)}
          />
          <Choice
            title="Employment status"
            value={filters.status || ""}
            options={[
              ["", "All statuses"],
              ["ACTIVE", "Active"],
              ["ON_LEAVE", "On leave"],
              ["DEPARTED", "Departed"],
            ]}
            onChange={(v) => apply("status", v)}
          />
          <button
            className="text"
            onClick={() => {
              go(0);
              change({});
            }}
          >
            Clear filters
          </button>
        </div>
        <Load>
          <Directory {...{ teams, filters, offset, go }} />
        </Load>
      </section>
      {open && (
        <Dialog title="Add employee" close={() => set(false)}>
          <EmployeeForm close={() => set(false)} />
        </Dialog>
      )}
    </>
  );
}
function Directory({
  teams,
  filters,
  offset,
  go,
}: {
  teams: S["DepartmentOut"][];
  filters: Record<string, string>;
  offset: number;
  go: (n: number) => void;
}) {
  const { day } = useWorkspace();
  const rows = useData<Person[]>("/employees", {
    as_of: day,
    ...filters,
    offset,
    limit: 11,
  });
  return (
    <>
      {!rows.length ? (
        <Empty>No employees to show</Empty>
      ) : (
        <div className="scroll">
          <table className="roster">
            <thead>
              <tr>
                {[
                  "Employee",
                  "Department",
                  "Status",
                  "Licences",
                  "Monthly cost",
                  "",
                ].map((x) => (
                  <th key={x} className={x === "Monthly cost" ? "num" : ""}>
                    {x}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.slice(0, 10).map((e) => (
                <tr key={e.id}>
                  <td>
                    <Link className="entity" to={"/employees/" + e.id}>
                      <VendorIcon name={e.name} />
                      <span>
                        {e.name}
                        <small>{e.job_title}</small>
                      </span>
                    </Link>
                  </td>
                  <td>
                    {teams.find((d) => d.id === e.department_id)?.name ||
                      "Unallocated"}
                  </td>
                  <td>
                    <span className={"badge " + e.status}>
                      {label(e.status)}
                    </span>
                  </td>
                  <td>{e.assigned}</td>
                  <td className="num">
                    {Object.entries(e.monthly_cost).map(([code, v]) => (
                      <div key={code}>{money(v, code)}</div>
                    ))}
                    {!e.assigned && "—"}
                  </td>
                  <td>
                    <Link
                      aria-label={"Open " + e.name}
                      to={"/employees/" + e.id}
                    >
                      <ChevronRight />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <Pager offset={offset} size={10} more={rows.length > 10} go={go} />
    </>
  );
}

export function PersonDetail() {
  const { id } = useParams(),
    { day } = useWorkspace();
  const e = useData<Person>("/employees/" + id, { as_of: day });
  const teams = useList<"DepartmentOut">("/departments");
  const [mode, set] = useState(""),
    [days, period] = useState("30");
  const close = () => set("");
  return (
    <>
      <Link className="back" to="/employees">
        <ArrowLeft />
        Employees
      </Link>
      <Header title={e.name} report>
        <button onClick={() => set("Edit employee")}>Edit employee</button>
        {!e.end_date && (
          <>
            <button className="danger" onClick={() => set("Offboard employee")}>
              Offboard
            </button>
            <button className="primary" onClick={() => set("Assign licence")}>
              <Plus />
              Assign licence
            </button>
          </>
        )}
      </Header>
      <div className="panel pad">
        <div className="between">
          <h2>
            {e.job_title} ·{" "}
            {teams.find((t) => t.id === e.department_id)?.name || "Unallocated"}
          </h2>
          <span className={"badge " + e.status}>{label(e.status)}</span>
        </div>
        <dl>
          {Object.entries({
            "Work email": e.work_email,
            Reference: e.reference,
            Started: dateText(e.start_date),
            Departed: dateText(e.end_date),
            "Current licences": e.assigned,
            "Monthly cost":
              Object.entries(e.monthly_cost)
                .map(([c, v]) => money(v, c))
                .join(" · ") || "—",
          }).map(([k, v]) => (
            <div key={k}>
              <dt>{k}</dt>
              <dd>{v}</dd>
            </div>
          ))}
        </dl>
      </div>
      <div className="between mt-5">
        <h2>Software access</h2>
        <Threshold days={days} change={period} />
      </div>
      <Assignments path={"/employees/" + e.id} days={days} />
      {mode && (
        <Dialog title={mode} close={close}>
          {mode === "Edit employee" ? (
            <EmployeeForm row={e} close={close} />
          ) : mode === "Assign licence" ? (
            <Assign employee={e} close={close} />
          ) : (
            <Departure employee={e} close={close} />
          )}
        </Dialog>
      )}
    </>
  );
}

function Departure({ employee, close }: { employee: Person } & Close) {
  const { day } = useWorkspace(),
    [offset, go] = useState(0);
  const rows = useData<Seat[]>("/employees/" + employee.id + "/assignments", {
    as_of: day,
    limit: 11,
    offset,
  });
  const [ids, set] = useState<string[]>([]),
    [all, toggle] = useState(false);
  const write = useWrite(close);
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        write.mutate({
          path: "/employees/" + employee.id + "/offboard",
          body: {
            effective_on: day,
            revoke_all: all,
            revoke_ids: all ? [] : ids,
          },
        });
      }}
    >
      <p>
        Mark <strong>{employee.name}</strong> as departed on {dateText(day)}.
        Choose which internal allocations to release.
      </p>
      <label className="inline">
        <input
          type="checkbox"
          checked={all}
          onChange={(e) => toggle(e.target.checked)}
        />
        Release all open assignments, including future bookings
      </label>
      {rows.slice(0, 10).map((r) => (
        <label className="inline" key={r.id}>
          <input
            type="checkbox"
            checked={all || ids.includes(r.id)}
            disabled={all}
            onChange={(e) =>
              set(
                e.target.checked
                  ? [...ids, r.id]
                  : ids.filter((id) => id !== r.id),
              )
            }
          />
          {r.subscription} · {money(r.monthly_cost, r.currency)}/mo · Assigned
        </label>
      ))}
      {!rows.length && <small>No current licences</small>}
      <Pager offset={offset} size={10} more={rows.length > 10} go={go} />
      <p className="warning">
        External accounts remain unchanged. Unreleased licences stay assigned
        for review.
      </p>
      <ErrorText error={write.error} />
      <button disabled={write.isPending} className="danger">
        Confirm departure · {all ? "Release all" : "Release " + ids.length}
      </button>
    </form>
  );
}

export function Assignments({ path, days }: { path: string; days: string }) {
  const [history, toggle] = useState(false);
  return (
    <section className="panel pad mt-4">
      <div className="between">
        <h2>Assignments</h2>
        <label className="inline">
          <input
            type="checkbox"
            checked={history}
            onChange={(e) => {
              toggle(e.target.checked);
            }}
          />
          Include history
        </label>
      </div>
      <Load>
        <SeatRows
          key={String(history) + path}
          path={path}
          days={days}
          history={history}
        />
      </Load>
    </section>
  );
}
function SeatRows({
  path,
  days,
  history,
}: {
  path: string;
  days: string;
  history: boolean;
}) {
  const [offset, go] = useState(0),
    [item, select] = useState<Seat>();
  const { day } = useWorkspace();
  const rows = useData<Seat[]>(path + "/assignments", {
    as_of: day,
    days,
    history: String(history),
    offset,
    limit: 11,
  });
  const close = () => select(undefined);
  const write = useWrite(close);
  return (
    <>
      {" "}
      {!rows.length && <Empty>No assignments</Empty>}
      {rows.slice(0, 10).map((r) => (
        <div key={r.id} className="plan between">
          <div>
            <Link
              className="text"
              to={
                path.startsWith("/employees")
                  ? "/subscriptions/" + r.subscription_id
                  : "/employees/" + r.employee_id
              }
            >
              {path.startsWith("/employees") ? r.subscription : r.employee}
            </Link>
            <p>
              {r.source === "SYNTHETIC" ? "Synthetic" : "Manual"} · Assigned{" "}
              {dateText(r.assigned_on)}
              {r.revoked_on
                ? " · Released " + dateText(r.revoked_on)
                : ""} · {money(r.monthly_cost, r.currency)}/mo
            </p>
            {r.observed_on && (
              <small>
                {label(r.evidence_source!)} evidence ·{" "}
                {dateText(r.coverage_start)} – {dateText(r.coverage_end)} ·
                Observed {dateText(r.observed_on)} · Last activity{" "}
                {dateText(r.last_activity)}
              </small>
            )}
          </div>
          <div className="actions">
            <span className={"badge " + r.classification}>
              {r.classification ? label(r.classification) : "Closed"}
            </span>
            {r.current_seat && !r.revoked_on && (
              <button className="danger" onClick={() => select(r)}>
                Revoke
              </button>
            )}
          </div>
        </div>
      ))}
      <Pager offset={offset} size={10} more={rows.length > 10} go={go} />
      {item && (
        <Dialog title="Revoke assignment" close={close}>
          <p>
            Release {item.employee}’s {item.subscription} seat on{" "}
            {dateText(day)}? External access remains unchanged.
          </p>
          <ErrorText error={write.error} />
          <button
            disabled={write.isPending}
            className="danger mt-4"
            onClick={() =>
              write.mutate({
                path: "/assignments/" + item.id + "/revoke",
                body: { effective_on: day },
              })
            }
          >
            Confirm revocation
          </button>
        </Dialog>
      )}
    </>
  );
}
