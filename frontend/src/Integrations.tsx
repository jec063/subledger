import { useContext, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  useMutation,
  useQueryClient,
  useSuspenseQuery,
} from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ShieldCheck,
  RefreshCw,
  Search,
  Link2,
  Unlink,
  ChevronRight,
  Users,
  UserRoundCheck,
  UserRoundSearch,
  ClipboardList,
  AlertCircle,
  FlaskConical,
} from "lucide-react";
import { Auth, type S, useData, useWorkspace } from "./api";
import { Header, Load, Pager, Empty, Dialog, ErrorText } from "./ui";
import { label } from "./format";
import "./integrations.css";

type Connection = S["IntegrationView"];
type Account = S["AccountView"];
type Run = S["RunView"];
const base = "/integrations";
const stamp = (value: string | null) =>
  value
    ? new Date(value).toLocaleString("en-AU", {
        day: "numeric",
        month: "short",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "Never";
const issues: Record<string, string> = {
  PERMISSIONS: "Check that the app has only Members read permission.",
  CREDENTIALS: "Check the key and system clock, then verify again.",
  NOT_FOUND: "Check that the app is still installed for this organization.",
  SUSPENDED: "Ask the organization owner to review the suspended installation.",
  BINDING:
    "Confirm the installation and organization IDs with the server operator.",
  CONFIGURATION: "Check the server configuration and mounted key file.",
  RATE_LIMIT: "GitHub requested a pause. Wait until the retry time.",
  UNAVAILABLE: "The directory service was unavailable. Retry the sync.",
  TIMEOUT: "The request timed out. Retry the sync.",
  PAGINATION: "The directory was incomplete. Retry the full sync.",
  DUPLICATE: "The directory contained duplicate IDs. Retry the full sync.",
  STORAGE: "The import was rolled back. Check database availability.",
  INTERRUPTED: "The operation expired. Start a new sync.",
};
const explain = (error: string) =>
  issues[error] || "Verify the connection and retry the full sync.";
const findings: Record<string, [string, string]> = {
  UNMATCHED: [
    "Unmatched",
    "Confirm who owns the account before mapping it. Some members may be external collaborators.",
  ],
  DEPARTED: [
    "Departed employee",
    "The employee is marked departed but membership was observed. Confirm access needs with the organization owner.",
  ],
  RENAMED: [
    "Username changed",
    "The GitHub ID is unchanged. Review the mapping against the previous username.",
  ],
  NOT_OBSERVED: [
    "Membership change",
    "The latest directory omitted this account. Check visibility and membership before taking action.",
  ],
  RETURNED: [
    "Observed again",
    "The account reappeared after an absence. Review the mapping.",
  ],
};
function GitHubMark() {
  return (
    <svg
      aria-hidden="true"
      className="ghMark"
      viewBox="0 0 24 24"
      fill="currentColor"
    >
      <path d="M12 .4a12 12 0 0 0-3.8 23.4c.6.1.82-.26.82-.58v-2.24c-3.34.72-4.04-1.42-4.04-1.42-.55-1.39-1.34-1.76-1.34-1.76-1.09-.75.08-.74.08-.74 1.21.09 1.85 1.24 1.85 1.24 1.07 1.84 2.81 1.31 3.5 1 .11-.78.42-1.31.76-1.61-2.66-.31-5.47-1.34-5.47-5.94 0-1.31.47-2.39 1.24-3.23-.12-.31-.53-1.53.12-3.19 0 0 1.01-.32 3.3 1.23a11.5 11.5 0 0 1 6 0c2.29-1.55 3.3-1.23 3.3-1.23.65 1.66.24 2.88.12 3.19.77.84 1.24 1.92 1.24 3.23 0 4.61-2.81 5.62-5.49 5.92.43.38.81 1.11.81 2.24v3.31c0 .32.22.69.83.58A12 12 0 0 0 12 .4Z" />
    </svg>
  );
}

function useAction(close?: () => void) {
  const { request } = useContext(Auth),
    cache = useQueryClient(),
    { org } = useWorkspace();
  return useMutation({
    mutationFn: ({
      path,
      body,
      method = "POST",
    }: {
      path: string;
      body?: unknown;
      method?: string;
    }) =>
      request<Run | undefined>(
        "/organizations/" + org.id + base + path,
        method,
        body,
      ),
    onSuccess: async () => {
      await cache.invalidateQueries({ queryKey: [org.id] });
      close?.();
    },
  });
}
export function Integrations() {
  const { id } = useParams(),
    { org, role } = useWorkspace(),
    { request } = useContext(Auth);
  const { data } = useSuspenseQuery({
    queryKey: [org.id, base],
    queryFn: ({ signal }) =>
      request<Connection[]>(
        "/organizations/" + org.id + base,
        "GET",
        undefined,
        signal,
      ),
    refetchInterval: (q) =>
      q.state.data?.some((c) => c.status === "SYNCHRONIZING") ? 3000 : 30000,
  });
  const c = data.find((x) => x.id === id);
  return (
    <div className="intg">
      {id && (
        <Link className="back" to={base}>
          <ArrowLeft />
          Integrations
        </Link>
      )}
      <Header title={id ? "GitHub" : "Integrations"} />
      {id ? (
        c ? (
          <Card key={c.id} c={c} detail />
        ) : (
          <Empty>Integration unavailable in this workspace.</Empty>
        )
      ) : (
        <>
          {data.map((item) => (
            <Card key={item.id} c={item} />
          ))}
          {data.length < 2 && (
            <Setup
              demo={!data.some((x) => x.source === "SYNTHETIC")}
              live={!data.some((x) => x.source === "GITHUB_MEMBERSHIP")}
              owner={role === "OWNER"}
            />
          )}
          <div className="igNote">
            <ShieldCheck />
            Read-only access · Membership alone provides no evidence of paid
            seats or usage.
          </div>
        </>
      )}
    </div>
  );
}
function Setup({
  demo,
  live,
  owner,
}: {
  demo: boolean;
  live: boolean;
  owner: boolean;
}) {
  const action = useAction();
  return (
    <section className="panel pad igSetup">
      <div className="igFlex">
        <GitHubMark />
        <div>
          <h2>GitHub {demo && live ? "" : live ? "App" : "demonstration"}</h2>
          <p>
            {live
              ? "Not configured · Requires a server-side GitHub App binding."
              : "Try a fictional membership directory."}
          </p>
        </div>
      </div>
      {demo && live && (
        <p>
          Import organization members, match accounts to employees and review
          changes between syncs.
        </p>
      )}
      {owner ? (
        <div className="igFlex">
          {demo && (
            <button
              className="primary"
              disabled={action.isPending}
              onClick={() =>
                action.mutate({
                  path: "/github",
                  body: { source: "SYNTHETIC" },
                })
              }
            >
              <FlaskConical />
              Start demo
            </button>
          )}
          {live && (
            <button
              disabled={action.isPending}
              onClick={() =>
                action.mutate({
                  path: "/github",
                  body: { source: "GITHUB_MEMBERSHIP" },
                })
              }
            >
              Configure GitHub App
            </button>
          )}
        </div>
      ) : (
        <p>Only the workspace owner can configure an integration.</p>
      )}
      <ErrorText error={action.error} />
    </section>
  );
}
function Metrics({ c }: { c: Connection }) {
  return (
    <div className="igMetrics">
      {(
        [
          ["Members", c.accounts, Users],
          ["Matched", c.matched, UserRoundCheck],
          ["Unmatched", c.unmatched, UserRoundSearch],
          ["Review items", c.reviews, ClipboardList],
        ] as const
      ).map(([title, count, Icon]) => (
        <div key={title}>
          <span>
            <Icon />
            {title}
          </span>
          <strong>{c.synced_at ? count : "—"}</strong>
        </div>
      ))}
    </div>
  );
}
const tabs = ["Overview", "Accounts", "Review", "Sync history"];
function Card({ c, detail = false }: { c: Connection; detail?: boolean }) {
  const [tab, setTab] = useState("Overview"),
    [confirm, setConfirm] = useState(false);
  const action = useAction(() => setConfirm(false)),
    { role } = useWorkspace();
  const demo = c.source === "SYNTHETIC",
    disconnected = c.status === "DISCONNECTED",
    busy = action.isPending || c.status === "SYNCHRONIZING",
    blocked = !!c.retry_at && Date.parse(c.retry_at) > Date.now();
  const run = (name: string) =>
    action.mutate({ path: "/" + c.id + "/" + name });
  const status = busy
    ? "Synchronizing"
    : c.status === "ATTENTION"
      ? "Requires attention"
      : label(c.status);
  return (
    <section className="igCard">
      <div className="panel">
        <div className="igTop">
          <div className="igFlex">
            <GitHubMark />
            <div>
              <div className="igFlex">
                <h2>
                  {detail ? c.name || "Organization directory" : "GitHub"}
                </h2>
                {demo && (
                  <span className="igTag demo">
                    <FlaskConical />
                    Synthetic demo
                  </span>
                )}
                {status !== "Demo" && (
                  <span className={"igTag " + c.status}>{status}</span>
                )}
              </div>
              <p>
                {!detail && c.name ? c.name + " · " : ""}Organization membership
                · Read only
              </p>
            </div>
          </div>
          {!detail && (
            <Link to={base + "/" + c.id}>
              Manage integration <ChevronRight />
            </Link>
          )}
        </div>
        {!detail && (
          <p className="igIntro">
            Match GitHub members to employees and review changes in external
            access.
          </p>
        )}
        {(!detail || tab === "Overview") && <Metrics c={c} />}
        <div className="igFoot">
          <span>
            Last successful sync <b>{stamp(c.synced_at)}</b>
          </span>
          <div className="igFlex">
            {disconnected ? (
              role === "OWNER" && (
                <button
                  onClick={() =>
                    action.mutate({
                      path: "/github",
                      body: { source: c.source },
                    })
                  }
                >
                  Reconnect
                </button>
              )
            ) : (
              <>
                <button
                  disabled={busy || blocked}
                  onClick={() => run("verify")}
                >
                  <CheckCircle2 />
                  Verify connection
                </button>
                <button
                  className="primary"
                  disabled={busy || blocked}
                  onClick={() => run("sync")}
                >
                  <RefreshCw />
                  {busy ? "Working…" : "Sync now"}
                </button>
              </>
            )}
          </div>
        </div>
      </div>
      <ErrorText error={action.error} />
      {c.error && (
        <div role="alert" className="igWarn">
          <AlertCircle />
          <div>
            <strong>
              {demo ? "Simulated failure" : "Requires attention"} ·{" "}
              {label(c.error)}
            </strong>
            <p>
              {explain(c.error)} {c.retry_at && stamp(c.retry_at)} Previous
              results are preserved. Attempted {stamp(c.attempted_at)}.
            </p>
          </div>
        </div>
      )}
      {!busy && action.data?.status === "SUCCEEDED" && (
        <div role="status" className="igSuccess">
          {demo ? "Demo · " : ""}
          {action.data.kind === "VERIFY"
            ? "Verification passed"
            : "Sync complete · " +
              action.data.added +
              " new · " +
              action.data.updated +
              " updated · " +
              action.data.unchanged +
              " unchanged · " +
              action.data.missing +
              " no longer observed"}
        </div>
      )}
      {c.stale && (
        <div className="igWarn">
          The last successful sync is over 24 hours old. Refresh before
          reviewing accounts.
        </div>
      )}
      {detail && (
        <>
          <div className="igTabs">
            {tabs.map((t) => (
              <button
                key={t}
                aria-pressed={t === tab}
                onClick={() => setTab(t)}
              >
                {t}
              </button>
            ))}
          </div>
          <Load key={tab}>
            {tab === "Overview" ? (
              <>
                <div className="igOverview">
                  <section className="panel pad">
                    <h2>Identity coverage</h2>
                    <p>Observed members with a confirmed employee mapping</p>
                    <strong>
                      {c.accounts
                        ? Math.round((100 * c.matched) / c.accounts) + "%"
                        : "—"}
                    </strong>
                    <div className="igBar">
                      <div
                        style={{
                          width:
                            (c.accounts ? (100 * c.matched) / c.accounts : 0) +
                            "%",
                        }}
                      />
                    </div>
                    <div className="igBetween">
                      <span>{c.matched} matched</span>
                      <span>{c.unmatched} unmatched</span>
                    </div>
                    <button className="text" onClick={() => setTab("Accounts")}>
                      Browse accounts <ArrowRight />
                    </button>
                  </section>
                  <section className="panel pad">
                    <h2>Membership review</h2>
                    <p>
                      Check unmatched identities, renamed accounts and access
                      for departed employees.
                    </p>
                    <div className="igNote">
                      <ShieldCheck />
                      Membership alone does not establish paid usage or an
                      incident.
                    </div>
                    <button className="text" onClick={() => setTab("Review")}>
                      Review findings <ArrowRight />
                    </button>
                  </section>
                </div>
                <div className="igFoot">
                  <span>GitHub organization ID · {c.external_id}</span>
                  <div className="igFlex">
                    {!disconnected && demo && (
                      <button
                        disabled={busy}
                        onClick={() => run("sync?simulate_failure=true")}
                      >
                        Simulate failure
                      </button>
                    )}
                    {!disconnected && role === "OWNER" && (
                      <button
                        className="danger"
                        disabled={busy}
                        onClick={() => setConfirm(true)}
                      >
                        Disconnect
                      </button>
                    )}
                  </div>
                </div>
              </>
            ) : tab === "Sync history" ? (
              <History c={c} />
            ) : (
              <Accounts c={c} review={tab === "Review"} />
            )}
          </Load>
        </>
      )}
      {confirm && (
        <Dialog title="Disconnect GitHub?" close={() => setConfirm(false)}>
          <p>
            Stop synchronization in SubLedger. Retain the directory and history.
            This leaves the GitHub App installed and all memberships unchanged.
          </p>
          <ErrorText error={action.error} />
          <button
            disabled={busy}
            className="danger"
            onClick={() => run("disconnect")}
          >
            Confirm disconnect
          </button>
        </Dialog>
      )}
    </section>
  );
}
function Accounts({ c, review }: { c: Connection; review: boolean }) {
  const [search, searchFor] = useState(""),
    [focus, filter] = useState(review ? "review" : "all"),
    [offset, go] = useState(0),
    [account, choose] = useState<Account>();
  return (
    <section className="panel">
      <div className="igTools">
        <h2>{review ? "Review findings" : "External accounts"}</h2>
        <label className="search">
          <Search />
          <input
            aria-label="Search accounts"
            type="search"
            placeholder="Username or employee"
            maxLength={120}
            value={search}
            onChange={(e) => {
              searchFor(e.target.value);
              go(0);
            }}
          />
        </label>
        {!review && (
          <select
            aria-label="Filter accounts"
            value={focus}
            onChange={(e) => {
              filter(e.target.value);
              go(0);
            }}
          >
            {["all", "matched", "unmatched", "missing", "changed"].map((f) => (
              <option value={f} key={f}>
                {f === "missing" ? "Not observed" : label(f)}
              </option>
            ))}
          </select>
        )}
      </div>
      {review && (
        <p className="igIntro">
          GitHub membership ·{" "}
          {c.source === "SYNTHETIC"
            ? "Synthetic evidence"
            : "Provider evidence"}{" "}
          · {stamp(c.synced_at)}. Confirm each finding before acting.
        </p>
      )}
      <Load>
        <Rows {...{ c, review, search, focus, offset, go, choose }} />
      </Load>
      {account && <Mapping c={c} a={account} close={() => choose(undefined)} />}
    </section>
  );
}
function Rows({
  c,
  review,
  search,
  focus,
  offset,
  go,
  choose,
}: {
  c: Connection;
  review: boolean;
  search: string;
  focus: string;
  offset: number;
  go: (i: number) => void;
  choose: (a: Account) => void;
}) {
  const size = 8;
  const { items, total } = useData<S["DirectoryPage"]>(
    base + "/" + c.id + "/accounts",
    { search, focus, offset, limit: size },
  );
  return (
    <>
      {!items.length ? (
        <Empty>{review ? "No account findings" : "No accounts found"}</Empty>
      ) : (
        !review && (
          <div className="igRow igHead">
            <span>GitHub account</span>
            <span>Employee</span>
            <span>Membership</span>
            <span>Last observed</span>
            <span>Mapping</span>
          </div>
        )
      )}
      {items.map((a) => (
        <div className={review ? "igFinding" : "igRow"} key={a.id}>
          <div>
            <b>{a.login}</b>
            <small>
              {a.account_type} · {a.external_id}
            </small>
          </div>
          {review ? (
            <div>
              <b>
                {findings[a.review!]?.[0]}
                {a.employee ? " · " + a.employee : ""}
              </b>
              <p>
                {findings[a.review!]?.[1]}{" "}
                {a.confirmed_login !== a.login && a.confirmed_login
                  ? "Previously " + a.confirmed_login + "."
                  : ""}
              </p>
              <small>Last seen {stamp(a.last_seen)}</small>
            </div>
          ) : (
            <>
              <div>
                {a.employee || "Unmatched"}
                <small>
                  {a.mapping_source ? label(a.mapping_source) : "No mapping"}
                </small>
              </div>
              <div>
                {a.present ? "Observed" : "Not observed"}
                <small>
                  {a.review ? findings[a.review]?.[0] : label(a.change)}
                </small>
              </div>
              <small>{stamp(a.last_seen)}</small>
            </>
          )}
          {c.status !== "DISCONNECTED" && (a.mapping_id || a.present) ? (
            <button
              aria-label={
                (a.mapping_id ? "Remove mapping for " : "Map ") + a.login
              }
              onClick={() => choose(a)}
            >
              {a.mapping_id ? (
                <>
                  <Unlink />
                  Remove
                </>
              ) : (
                <>
                  <Link2 />
                  Map
                </>
              )}
            </button>
          ) : (
            <span>—</span>
          )}
        </div>
      ))}
      <Pager size={size} offset={offset} more={total > offset + size} go={go} />
    </>
  );
}
function Mapping({
  c,
  a,
  close,
}: {
  c: Connection;
  a: Account;
  close: () => void;
}) {
  const [q, search] = useState(""),
    [person, pick] = useState<S["Person"]>();
  const action = useAction(close),
    path = "/" + c.id + "/mappings";
  return (
    <Dialog
      title={a.mapping_id ? "Remove mapping?" : "Map GitHub account"}
      close={close}
    >
      <div className="igMap">
        <div className="igFlex">
          <GitHubMark />
          <div>
            <b>{a.login}</b>
            <p>
              {c.source === "SYNTHETIC" ? "Synthetic demo" : "GitHub"} · ID{" "}
              {a.external_id}
            </p>
          </div>
        </div>
        {a.mapping_id ? (
          <p>
            Remove the link to {a.employee}. Mapping history is retained and
            GitHub membership is unchanged.
          </p>
        ) : (
          <>
            <label>
              Find employee
              <input
                autoFocus
                type="search"
                maxLength={120}
                placeholder="Name, reference or work email"
                value={q}
                onChange={(e) => {
                  search(e.target.value);
                  pick(undefined);
                }}
              />
            </label>
            <Load>
              <Candidates key={q} q={q} select={pick} id={person?.id} />
            </Load>
            <p>
              {person
                ? "Confirm that " + a.login + " belongs to " + person.name + "."
                : "Select an employee after independently checking account ownership."}{" "}
              This manual link creates no seat or usage record.
            </p>
          </>
        )}
        <ErrorText error={action.error} />
        <button
          className="primary"
          disabled={action.isPending || (!a.mapping_id && !person)}
          onClick={() =>
            action.mutate(
              a.mapping_id
                ? { path: path + "/" + a.mapping_id, method: "DELETE" }
                : {
                    path,
                    body: {
                      account_id: a.id,
                      employee_id: person?.id,
                      expected_login: a.login,
                    },
                  },
            )
          }
        >
          {a.mapping_id ? "Remove mapping" : "Confirm mapping"}
        </button>
      </div>
    </Dialog>
  );
}
function Candidates({
  q,
  select,
  id,
}: {
  q: string;
  select: (p: S["Person"]) => void;
  id?: string;
}) {
  const [offset, go] = useState(0);
  const people = useData<S["Person"][]>("/employees", {
    search: q,
    limit: 5,
    offset,
  });
  return (
    <div className="igChoices">
      {people.length === 0 && <p>No matching employees</p>}
      {people.slice(0, 4).map((p) => (
        <button key={p.id} aria-pressed={p.id === id} onClick={() => select(p)}>
          {p.name}
          <small>
            {p.reference} · {label(p.status)}
          </small>
        </button>
      ))}
      <Pager size={4} more={people.length > 4} offset={offset} go={go} />
    </div>
  );
}
function History({ c }: { c: Connection }) {
  const [offset, go] = useState(0);
  const runs = useData<Run[]>(base + "/" + c.id + "/sync-runs", {
    offset,
    limit: 9,
  });
  return (
    <section className="panel">
      <div className="igTools">
        <h2>Synchronization history</h2>
      </div>
      {!runs.length ? (
        <Empty>No operations yet</Empty>
      ) : (
        runs.slice(0, 8).map((r) => (
          <div key={r.id} className="igRun">
            <div>
              <b>{label(r.kind)}</b>{" "}
              <span className={"igTag " + r.status}>{label(r.status)}</span>
              <small>Started {stamp(r.created_at)}</small>
              <small>
                {r.completed_at
                  ? "Finished " + stamp(r.completed_at)
                  : "In progress"}
              </small>
            </div>
            {r.error ? (
              <p>
                {label(r.error)} · {explain(r.error)}
              </p>
            ) : r.kind === "VERIFY" || r.status === "RUNNING" ? (
              <p>No directory changes</p>
            ) : (
              <div className="igCounts">
                {(
                  [
                    ["Received", r.received],
                    ["New", r.added],
                    ["Updated", r.updated],
                    ["Unchanged", r.unchanged],
                    ["Missing", r.missing],
                  ] as const
                ).map(([k, n]) => (
                  <div key={k}>
                    <small>{k}</small>
                    <b>{n}</b>
                  </div>
                ))}
              </div>
            )}
          </div>
        ))
      )}
      <Pager size={8} offset={offset} more={runs.length > 8} go={go} />
    </section>
  );
}
