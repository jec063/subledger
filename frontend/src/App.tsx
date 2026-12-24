import { useContext, useEffect, useState, useRef, type FormEvent } from "react";
import {
  Navigate,
  NavLink,
  Route,
  Routes,
  useLocation,
  useNavigate,
} from "react-router-dom";
import {
  QueryClient,
  QueryClientProvider,
  useMutation,
  useQueryClient,
  useSuspenseQuery,
} from "@tanstack/react-query";
import {
  Activity,
  Plug,
  Contact,
  Armchair,
  ChartPie,
  ArrowRight,
  Building2,
  CalendarDays,
  Check,
  ChevronsUpDown,
  Layers3,
  LayoutDashboard,
  LogOut,
  Menu,
  Network,
  Settings2,
  Users,
  Waypoints,
  X,
} from "lucide-react";
import {
  all,
  Auth,
  ApiError,
  client,
  canManage,
  Workspace,
  type S,
  type Org,
  type Role,
} from "./api";
import { Brand, Load, Empty, ErrorText } from "./ui";
import { initials, label, today } from "./format";
import { Overview, Renewals } from "./Reports";
import { Subscriptions, Details } from "./Subscriptions";
import { Employees, PersonDetail } from "./Employees";
import { Licences, InventoryDetail } from "./Licences";
import { Integrations } from "./Integrations";
import { Directory, Settings, Team, History } from "./Management";

export function SignIn({
  login,
  message,
}: {
  login: (s: S["Token"]) => void;
  message: string;
}) {
  const [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const code = String(new FormData(event.currentTarget).get("code")).trim();
    if (!code) return setError("Enter your sign-in code.");
    setBusy(true);
    try {
      login(await client()<S["Token"]>("/auth/login", "POST", { code }));
    } catch (e) {
      setError(
        e instanceof ApiError && e.status === 401
          ? "Invalid or expired code. Generate a new code and try again."
          : "Unable to reach SubLedger. Please retry.",
      );
      setBusy(false);
    }
  }
  return (
    <div className="login">
      <section>
        <Brand />
        <form onSubmit={submit}>
          <h1>Sign in to SubLedger</h1>
          <p>Enter your single-use code to open your workspace.</p>
          <label>
            Sign-in code
            <input
              type="password"
              autoComplete="one-time-code"
              placeholder="Paste your code"
              name="code"
              required
            />
          </label>
          {(error || message) && <p role="alert">{error || message}</p>}
          <button className="primary" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
            <ArrowRight />
          </button>
          <details>
            <summary>Generate a local sign-in code</summary>Run in the project
            directory. Codes expire after five minutes.
            <code>
              docker compose exec api python -m app.operator owner@example.com
            </code>
          </details>
        </form>
        <small>Local development · Synthetic data</small>
      </section>
      <aside aria-hidden="true">
        <svg viewBox="0 0 600 560">
          {[0, 1, 2].map((i) => (
            <g transform={"translate(0 " + (250 - i * 110) + ")"} key={i}>
              <path
                d="M56 140 300 16 544 140 300 264Z"
                fill={["#5244df", "#7970f4", "#a8a4ff"][i]}
                stroke="#cbc8ff"
              />
              {Array.from({ length: 10 }, (_, j) => (
                <path
                  key={j}
                  d={"M" + (108 + 20 * j) + " " + (137 - 10 * j) + "l180 92"}
                  stroke="#dddfff"
                  opacity=".55"
                />
              ))}
            </g>
          ))}
        </svg>
      </aside>
    </div>
  );
}

export function App() {
  const [auth, set] = useState<S["Token"]>(),
    [message, show] = useState("");
  const navigate = useNavigate();
  const current = useRef(auth);
  current.current = auth;
  const [cache] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { retry: false, staleTime: 30000 } },
      }),
  );
  function clear(reason: string) {
    cache.clear();
    show(reason);
    set(undefined);
  }
  useEffect(() => {
    if (!auth) return;
    const timer = setTimeout(
      () => {
        cache.clear();
        show("Your session expired. Sign in again.");
        set(undefined);
      },
      Math.max(0, Date.parse(auth.expires_at) - Date.now()),
    );
    return () => clearTimeout(timer);
  }, [auth, cache]);
  if (!auth)
    return (
      <SignIn
        login={(s) => {
          navigate("/", { replace: true });
          set(s);
        }}
        message={message}
      />
    );
  const request = client(auth.access_token, () => {
    if (current.current === auth) clear("Your session expired. Sign in again.");
  });
  return (
    <QueryClientProvider client={cache}>
      <Auth.Provider
        value={{
          request,
          logout: () => {
            void client(auth.access_token)("/auth/logout", "POST").catch(() =>
              show("Signed out locally. Server logout could not be confirmed."),
            );
            clear("");
          },
        }}
      >
        <Load>
          <Identity />
        </Load>
      </Auth.Provider>
    </QueryClientProvider>
  );
}
function Inbox() {
  const { request } = useContext(Auth);
  const cache = useQueryClient();
  const { data } = useSuspenseQuery({
    queryKey: ["identity", "invitations"],
    queryFn: ({ signal }) =>
      all<S["InviteOut"]>(request, "/me/invitations", {}, signal),
  });
  const action = useMutation({
    mutationFn: (id: string) =>
      request("/me/invitations/" + id + "/accept", "POST"),
    onSuccess: () => cache.invalidateQueries({ queryKey: ["identity"] }),
  });
  if (!data.length) return null;
  return (
    <section className="panel pad mb-4">
      <h2>Pending invitations</h2>
      {data.map((i) => (
        <div className="plan between" key={i.id}>
          <span>
            Organization {i.organization_id.slice(0, 8)} · {label(i.role)}
          </span>
          <button
            disabled={action.isPending}
            onClick={() => action.mutate(i.id)}
          >
            Accept invitation
          </button>
        </div>
      ))}
      <ErrorText error={action.error} />
    </section>
  );
}
function Identity() {
  const { request, logout } = useContext(Auth);
  const [chosen, choose] = useState("");
  const navigate = useNavigate();
  const {
    data: [me, orgs, roles],
  } = useSuspenseQuery({
    queryKey: ["identity"],
    queryFn: ({ signal }) =>
      Promise.all([
        request<S["Account"]>("/me", "GET", undefined, signal),
        all<Org>(request, "/organizations", {}, signal),
        all<S["OwnRole"]>(request, "/me/memberships", {}, signal),
      ]),
  });
  const available = orgs.filter((o) =>
    roles.some((r) => r.organization_id === o.id),
  );
  const org = available.find((o) => o.id === chosen) || available[0];
  if (!org)
    return (
      <div className="noorg">
        <Brand />
        <Empty>
          <h1>No workspace yet</h1>
          <Inbox />
          For access, ask an owner to invite {me.email}.
          <button onClick={logout}>Sign out</button>
        </Empty>
      </div>
    );
  const role = roles.find((r) => r.organization_id === org.id)!.role;
  return (
    <Shell
      key={org.id + role}
      {...{ org, role, me }}
      orgs={available}
      change={(id) => {
        choose(id);
        navigate("/");
      }}
    />
  );
}
const nav = [
  ["/", "Overview", LayoutDashboard],
  ["/subscriptions", "Subscriptions", Layers3],
  ["/licences", "Licences", Armchair],
  ["/optimization", "Optimization", ChartPie],
  ["/renewals", "Renewals", CalendarDays],
  ["/vendors", "Vendors", Building2],
  ["/departments", "Departments", Network],
  ["/employees", "Employees", Contact],
  ["/team", "Team", Users],
  ["/integrations", "Integrations", Plug],
  ["/activity", "Activity", Activity],
  ["/settings", "Settings", Settings2],
] as const;
function Shell({
  org,
  role,
  me,
  orgs,
  change,
}: {
  org: Org;
  role: Role;
  me: S["Account"];
  orgs: Org[];
  change: (id: string) => void;
}) {
  const { logout } = useContext(Auth);
  const admin = canManage(role),
    location = useLocation();
  const [reference, setReference] = useState<string>(
    () => import.meta.env.VITE_REFERENCE_DATE || "",
  );
  const [code, setCode] = useState(org.default_currency as string),
    [days, setDays] = useState(30);
  const [switching, toggle] = useState(false),
    [notice, notify] = useState("");
  const drawer = useRef<HTMLDialogElement>(null);
  const day = reference || today(org.timezone);
  useEffect(() => {
    if (notice) {
      const t = setTimeout(() => notify(""), 2600);
      return () => clearTimeout(t);
    }
  }, [notice]);
  useEffect(() => {
    document.title =
      (nav.find(
        (n) => n[0] !== "/" && location.pathname.startsWith(n[0]),
      )?.[1] || "Overview") + " · SubLedger";
    window.scrollTo(0, 0);
  }, [location.pathname]);
  const sidebar = (
    <div
      className="sidebar"
      onKeyDown={(e) => {
        if (e.key === "Escape") toggle(false);
      }}
    >
      <div className="between">
        <Brand />
        <button
          className="icon mobile"
          aria-label="Close navigation"
          onClick={() => drawer.current?.open && drawer.current.close()}
        >
          <X />
        </button>
      </div>
      <div
        className="org-picker"
        onBlur={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget)) toggle(false);
        }}
      >
        <button
          aria-label="Switch organization"
          aria-expanded={switching}
          onClick={() => toggle(!switching)}
        >
          <span className="orgmark">
            <Waypoints />
          </span>
          <span>{org.name}</span>
          <ChevronsUpDown />
        </button>
        {switching && (
          <div className="orgmenu">
            <small>Workspaces</small>
            {orgs.map((o) => (
              <button
                key={o.id}
                onClick={() => {
                  toggle(false);
                  if (drawer.current?.open) drawer.current.close();
                  if (o.id !== org.id) change(o.id);
                }}
              >
                {o.name}
                {o.id === org.id && <Check />}
              </button>
            ))}
          </div>
        )}
      </div>
      <nav>
        {nav.slice(0, admin ? nav.length : 7).map(([to, title, Icon], i) => (
          <div key={to}>
            {(i === 0 || i === 7) && (
              <small>{i ? "Administration" : "Workspace"}</small>
            )}
            <NavLink
              end={to === "/"}
              to={to}
              onClick={() => drawer.current?.open && drawer.current.close()}
            >
              <Icon />
              {title}
            </NavLink>
          </div>
        ))}
      </nav>
      <div className="profile">
        <span className="avatar">{initials(me.display_name)}</span>
        <div>
          <strong>{me.display_name}</strong>
          <span>{label(role)}</span>
        </div>
        <button
          className="icon"
          aria-label="Sign out"
          title="Sign out"
          onClick={logout}
        >
          <LogOut />
        </button>
      </div>
    </div>
  );
  return (
    <Workspace.Provider
      value={{
        org,
        role,
        day,
        reference,
        setReference,
        code,
        setCode,
        days,
        setDays,
        notify,
      }}
    >
      <aside className="rail">{sidebar}</aside>
      <div className="top mobile">
        <button
          className="icon"
          aria-label="Open navigation"
          onClick={() => drawer.current?.showModal()}
        >
          <Menu />
        </button>
        <Brand />
      </div>
      <dialog className="drawer" ref={drawer} aria-label="Navigation">
        {sidebar}
      </dialog>
      <main>
        <Load>
          <Inbox />
        </Load>
        <Load key={location.pathname}>
          <Routes>
            <Route path="/" element={<Overview />} />
            <Route path="/subscriptions" element={<Subscriptions />} />
            <Route path="/subscriptions/:id" element={<Details />} />
            <Route path="/licences" element={<Licences />} />
            <Route path="/licences/:id" element={<InventoryDetail />} />
            <Route path="/optimization" element={<Licences opt />} />
            <Route path="/renewals" element={<Renewals />} />
            <Route path="/vendors" element={<Directory vendor />} />
            <Route path="/departments" element={<Directory vendor={false} />} />
            {admin && (
              <>
                <Route path="/employees" element={<Employees />} />
                <Route path="/employees/:id" element={<PersonDetail />} />
                <Route path="/team" element={<Team />} />
                <Route path="/integrations/:id?" element={<Integrations />} />
                <Route path="/activity" element={<History />} />
                <Route path="/settings" element={<Settings />} />
              </>
            )}
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </Load>
      </main>
      {notice && (
        <div role="status" className="toast">
          <Check />
          {notice}
        </div>
      )}
    </Workspace.Provider>
  );
}
