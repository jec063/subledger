import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Plus, Search, Pencil, ChevronRight, Mail } from "lucide-react";
import {
  canEditVendor,
  canManage,
  useData,
  useList,
  useWorkspace,
  useWrite,
  type S,
} from "./api";
import {
  Badge,
  Choice,
  Dialog,
  Empty,
  ErrorText,
  Header,
  Pager,
  VendorIcon,
} from "./ui";
import { codes, label, money } from "./format";
import { frequencies } from "./Subscriptions";

type Change = {
  title: string;
  path: string;
  method?: string;
  fields: ReactNode;
  button?: string;
};
function Editor({ change, close }: { change: Change; close: () => void }) {
  const write = useWrite(close);
  const [review, set] = useState<Record<string, unknown>>();
  return (
    <Dialog title={change.title} close={close}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          const body: Record<string, unknown> = Object.fromEntries(
            new FormData(e.currentTarget),
          );
          for (const k in body) if (body[k] === "") body[k] = null;
          if (body.active) body.active = body.active === "true";
          if (change.path.startsWith("/plans") && !review) {
            set(body);
            return;
          }
          write.mutate({
            path: change.path,
            method: change.method,
            body: change.method === "DELETE" ? undefined : review || body,
          });
        }}
      >
        <div className="formFields" hidden={!!review}>
          {change.fields}
        </div>
        {review && (
          <p>
            Save {String(review.name)} at {String(review.default_unit_price)}?
            Existing contracts keep their agreed prices.
          </p>
        )}
        <ErrorText error={write.error} />
        <div className="actions">
          <button type="button" onClick={close}>
            Cancel
          </button>
          <button
            disabled={write.isPending}
            className={change.method === "DELETE" ? "danger" : "primary"}
          >
            {change.button ||
              (change.path.startsWith("/plans") && !review
                ? "Review plan"
                : "Save changes")}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
function Options({
  name,
  title,
  values,
  value,
}: {
  name: string;
  title: string;
  values: string[];
  value?: string;
}) {
  return (
    <label>
      {title}
      <select name={name} defaultValue={value}>
        {values.map((v) => (
          <option key={v} value={v}>
            {codes.includes(v) ? v : label(v)}
          </option>
        ))}
      </select>
    </label>
  );
}
function Plans({
  vendor,
  close,
}: {
  vendor: S["VendorOut"];
  close: () => void;
}) {
  const plans = useList<"PlanOut">("/plans", { vendor_id: vendor.id });
  const { role } = useWorkspace();
  const [change, set] = useState<Change>();
  function edit(plan?: S["PlanOut"]) {
    set({
      title: plan ? "Edit plan" : "Add plan",
      path: "/plans" + (plan ? "/" + plan.id : ""),
      method: plan ? "PATCH" : "POST",
      fields: (
        <>
          <label>
            Plan name
            <input name="name" required defaultValue={plan?.name} />
          </label>
          {!plan && (
            <>
              <input type="hidden" name="vendor_id" value={vendor.id} />
              <Options
                name="pricing_model"
                title="Pricing"
                values={["PER_SEAT", "FLAT_RATE"]}
              />
              <Options
                name="billing_frequency"
                title="Frequency"
                values={frequencies}
              />
              <Options title="Currency" name="currency" values={codes} />
            </>
          )}
          <label>
            Default unit price {plan?.currency}
            <input
              inputMode="decimal"
              required
              name="default_unit_price"
              defaultValue={plan?.default_unit_price}
            />
          </label>
          <label>
            Availability
            <select name="active" defaultValue={String(plan?.active ?? true)}>
              <option value="true">Active</option>
              <option value="false">Inactive</option>
            </select>
          </label>
        </>
      ),
    });
  }
  if (change) return <Editor change={change} close={() => set(undefined)} />;
  return (
    <Dialog title={vendor.name + " plans"} close={close}>
      {plans.map((p) => (
        <div key={p.id} className="between plan">
          <div>
            <strong>
              {p.name} · {p.active ? "Active" : "Inactive"}
            </strong>
            <p>
              {money(p.default_unit_price, p.currency)} ·{" "}
              {label(p.billing_frequency)} · {label(p.pricing_model)}
            </p>
          </div>
          {canManage(role) && <button onClick={() => edit(p)}>Edit</button>}
        </div>
      ))}
      {!plans.length && <Empty>No plans yet</Empty>}
      {canManage(role) && (
        <button className="primary" onClick={() => edit()}>
          <Plus />
          Add plan
        </button>
      )}
    </Dialog>
  );
}
export function Directory({ vendor }: { vendor: boolean }) {
  const { role, day } = useWorkspace();
  const kind = vendor ? "Vendor" : "Department",
    path = "/" + kind.toLowerCase() + "s";
  const rows = useList<"VendorOut" | "DepartmentOut">(path);
  const totals = useList<"Group">("/analytics/spend-by-" + kind.toLowerCase(), {
    as_of: day,
  });
  const [q, search] = useState(""),
    [change, set] = useState<Change>(),
    [plans, show] = useState<S["VendorOut"]>();
  const can = vendor ? canEditVendor(role) : canManage(role);
  function edit(row?: S["VendorOut"] | S["DepartmentOut"]) {
    set({
      title: (row ? "Edit " : "Add ") + kind.toLowerCase(),
      path: path + (row ? "/" + row.id : ""),
      method: row ? "PATCH" : "POST",
      fields: (
        <>
          <label>
            Name
            <input
              name="name"
              maxLength={120}
              required
              defaultValue={row?.name}
            />
          </label>
          {vendor ? (
            <>
              <label>
                Category
                <input
                  name="category"
                  defaultValue={
                    row && "category" in row ? row.category || "" : ""
                  }
                />
              </label>
              <label>
                Website
                <input
                  type="url"
                  name="website"
                  defaultValue={
                    row && "website" in row ? row.website || "" : ""
                  }
                />
              </label>
            </>
          ) : (
            <label>
              Description
              <input
                name="description"
                defaultValue={
                  row && "description" in row ? row.description || "" : ""
                }
              />
            </label>
          )}
        </>
      ),
    });
  }
  const filtered = rows.filter((r) =>
    r.name.toLowerCase().includes(q.toLowerCase()),
  );
  return (
    <>
      <Header title={kind + "s"} report>
        {can && (
          <button className="primary" onClick={() => edit()}>
            <Plus />
            Add {kind.toLowerCase()}
          </button>
        )}
      </Header>
      <section className="panel tablebox">
        <div className="filters">
          <label className="search">
            <Search />
            <input
              type="search"
              aria-label={"Search " + kind}
              placeholder={"Search " + kind.toLowerCase() + "s"}
              value={q}
              onChange={(e) => search(e.target.value)}
            />
          </label>
        </div>
        {filtered.length ? (
          <div className="scroll">
            <table>
              <thead>
                <tr>
                  <th>{kind}</th>
                  <th>{vendor ? "Category" : "Description"}</th>
                  <th className="num">Monthly equivalent</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {filtered.map((r) => {
                  const amounts = totals.filter((t) => t.id === r.id);
                  return (
                    <tr key={r.id}>
                      <td>
                        <div className="entity">
                          {vendor && <VendorIcon name={r.name} />}
                          <span>
                            <Link
                              to={
                                "/subscriptions?" +
                                kind.toLowerCase() +
                                "_id=" +
                                r.id
                              }
                            >
                              {r.name}
                            </Link>
                            {"website" in r && r.website && (
                              <a
                                href={r.website}
                                target="_blank"
                                rel="noreferrer"
                              >
                                <small>{r.website}</small>
                              </a>
                            )}
                          </span>
                        </div>
                      </td>
                      <td>
                        {("category" in r ? r.category : r.description) || "—"}
                      </td>
                      <td className="num">
                        {amounts.length
                          ? amounts.map((a) => (
                              <div key={a.currency}>
                                {money(a.monthly_equivalent, a.currency)}{" "}
                                <small>{a.currency}</small>
                              </div>
                            ))
                          : "—"}
                      </td>
                      <td>
                        <div className="actions">
                          {"category" in r && (
                            <button onClick={() => show(r)}>Plans</button>
                          )}
                          {can && (
                            <button
                              className="icon"
                              aria-label={"Edit " + r.name}
                              onClick={() => edit(r)}
                            >
                              <Pencil />
                            </button>
                          )}
                          <Link
                            to={
                              "/subscriptions?" +
                              kind.toLowerCase() +
                              "_id=" +
                              r.id
                            }
                            aria-label={r.name + " subscriptions"}
                          >
                            <ChevronRight />
                          </Link>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>{q ? "No matches" : "No records yet"}</Empty>
        )}
      </section>
      {change && <Editor change={change} close={() => set(undefined)} />}
      {plans && <Plans vendor={plans} close={() => show(undefined)} />}
    </>
  );
}
export function Team() {
  const { role } = useWorkspace();
  const team = useList<"TeamMember">("/members"),
    pending = useList<"InviteOut">("/invitations");
  const [change, set] = useState<Change>();
  const roles =
    role === "OWNER" ? ["MEMBER", "VIEWER", "ADMIN"] : ["MEMBER", "VIEWER"];
  return (
    <>
      <Header title="Team">
        <button
          className="primary"
          onClick={() =>
            set({
              title: "Invite user",
              path: "/invitations",
              button: "Send invitation",
              fields: (
                <>
                  <label>
                    Account email
                    <input type="email" required name="email" />
                  </label>
                  <Options title="Role" name="role" values={roles} />
                  <small>
                    Delivered to an existing account’s invitation inbox.
                  </small>
                </>
              ),
            })
          }
        >
          <Mail />
          Invite user
        </button>
      </Header>
      <section className="panel pad">
        <h2>Members</h2>
        {team.map((m) => (
          <div className="between plan" key={m.id}>
            <strong>{m.display_name}</strong>
            <div className="actions">
              <Badge value={m.role} />
              {roles.includes(m.role) && (
                <>
                  <button
                    onClick={() =>
                      set({
                        title: "Change role for " + m.display_name,
                        method: "PATCH",
                        path: "/members/" + m.id,
                        fields: (
                          <Options
                            title="Role"
                            name="role"
                            values={roles}
                            value={m.role}
                          />
                        ),
                      })
                    }
                  >
                    Change role
                  </button>
                  <button
                    className="danger"
                    onClick={() =>
                      set({
                        title: "Remove member",
                        method: "DELETE",
                        path: "/members/" + m.id,
                        button: "Remove",
                        fields: (
                          <p>
                            Remove {m.display_name} from this organization? They
                            will lose access immediately.
                          </p>
                        ),
                      })
                    }
                  >
                    Remove
                  </button>
                </>
              )}
            </div>
          </div>
        ))}
      </section>
      <section className="panel pad mt-5">
        <h2>Pending invitations</h2>
        {!pending.length && <Empty>No pending invitations</Empty>}
        {pending.map((i) => (
          <div className="between plan" key={i.id}>
            <span>
              Recipient {i.recipient_id.slice(0, 8)} · {label(i.role)} · Expires{" "}
              {new Date(i.expires_at).toLocaleDateString("en-AU")}
            </span>
            {roles.includes(i.role) && (
              <button
                onClick={() =>
                  set({
                    title: "Revoke invitation",
                    method: "DELETE",
                    path: "/invitations/" + i.id,
                    button: "Revoke",
                    fields: <p>This invitation will no longer work.</p>,
                  })
                }
              >
                Revoke
              </button>
            )}
          </div>
        ))}
      </section>
      {change && <Editor change={change} close={() => set(undefined)} />}
    </>
  );
}
export function History() {
  const [offset, go] = useState(0),
    [type, set] = useState(""),
    [action, filter] = useState("");
  const rows = useData<S["EventOut"][]>("/audit-events", {
    resource_type: type,
    action,
    offset,
    limit: 11,
  });
  const team = useList<"TeamMember">("/members");
  return (
    <>
      <Header title="Activity">
        <form
          className="inline"
          onSubmit={(e) => {
            e.preventDefault();
            filter(String(new FormData(e.currentTarget).get("action")).trim());
            go(0);
          }}
        >
          <input
            name="action"
            placeholder="Exact action"
            aria-label="Exact action"
          />
          <button>Filter</button>
        </form>
        <Choice
          title="Resource"
          options={[
            ["", "All resources"],
            ...[
              "organization",
              "department",
              "vendor",
              "plan",
              "subscription",
              "employee",
              "assignment",
              "observation",
              "invitation",
              "membership",
            ].map((t): [string, string] => [t, label(t)]),
          ]}
          value={type}
          onChange={(v) => {
            set(v);
            go(0);
          }}
        />
      </Header>
      <section className="panel pad">
        <h2>Audit history</h2>
        {!rows.length && <Empty>No events to display</Empty>}
        {rows.slice(0, 10).map((e) => (
          <div key={e.id} className="plan">
            <div className="between">
              <strong title={e.action}>
                {label(e.action.replace(".", " "))}
              </strong>
              <small>{new Date(e.created_at).toLocaleString("en-AU")}</small>
            </div>
            <p>
              {team.find((m) => m.user_id === e.actor_user_id)?.display_name ||
                e.actor_user_id}{" "}
              · {label(e.resource_type)} {e.resource_id.slice(0, 8)}
            </p>
            {e.changes && Object.keys(e.changes).length > 0 && (
              <details>
                <summary>View changes</summary>
                {Object.entries(e.changes).map(([key, values]) => (
                  <p key={key}>
                    {label(key)}: {values.before ?? "—"} → {values.after ?? "—"}
                  </p>
                ))}
              </details>
            )}
          </div>
        ))}
        <Pager offset={offset} size={10} more={rows.length > 10} go={go} />
      </section>
    </>
  );
}
export function Settings() {
  const { org } = useWorkspace(),
    write = useWrite();
  return (
    <>
      <Header title="Settings" />
      <form
        className="panel pad settings"
        onSubmit={(e) => {
          e.preventDefault();
          write.mutate({
            path: "",
            method: "PATCH",
            body: Object.fromEntries(new FormData(e.currentTarget)),
          });
        }}
      >
        <h2>Organization settings</h2>
        <label>
          Organization name
          <input name="name" required defaultValue={org.name} />
        </label>
        <Options
          title="Default currency"
          name="default_currency"
          values={codes}
          value={org.default_currency}
        />
        <label>
          Time zone
          <input
            required
            name="timezone"
            defaultValue={org.timezone}
            list="zones"
          />
        </label>
        <datalist id="zones">
          {Intl.supportedValuesOf("timeZone").map((z) => (
            <option key={z}>{z}</option>
          ))}
        </datalist>
        <ErrorText error={write.error} />
        <button className="primary" disabled={write.isPending}>
          Save settings
        </button>
      </form>
    </>
  );
}
