"use client";
import Link from "next/link";
import {
  useEffect,
  useState,
  useSyncExternalStore,
  type FormEvent,
} from "react";
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  BarChart3,
  CalendarDays,
  CarFront,
  CheckCheck,
  ChevronRight,
  ClipboardList,
  Clock3,
  Eye,
  EyeOff,
  FilePlus2,
  Files,
  Fingerprint,
  FlaskConical,
  LayoutDashboard,
  LogOut,
  Menu,
  PanelLeftClose,
  RefreshCw,
  UsersRound,
  Wallet,
  X,
  type LucideIcon,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Accounts } from "./accounts";
import { CaseDesk, Claims, SubmitClaim } from "./cases";
import {
  ApiError,
  api,
  Brand,
  dateLabel,
  Empty,
  Field,
  Jump,
  Panel,
  roles,
  Status,
  words,
  type Dashboard,
  type Role,
  type User,
} from "./shared";

const nav: Record<Role, [string, LucideIcon][]> = {
  admin: [
    ["Overview", LayoutDashboard],
    ["Claims", Files],
    ["Accounts", UsersRound],
    ["Analytics", BarChart3],
    ["Evaluation", FlaskConical],
    ["Audit log", Fingerprint],
  ],
  investigator: [
    ["Overview", LayoutDashboard],
    ["Claims", Files],
    ["Customers", UsersRound],
    ["Analytics", BarChart3],
  ],
  customer: [
    ["Overview", LayoutDashboard],
    ["Claims", Files],
    ["New claim", FilePlus2],
  ],
};
const pct = (n: number | null) => (n == null ? "—" : Math.round(n * 100) + "%");
type DemoAccount = { role: string; username: string; password: string };
function Login({ done, demos }: { done: () => void; demos: DemoAccount[] }) {
  const [role, setRole] = useState(demos[0]?.role || "");
  const [identifier, setIdentifier] = useState(demos[0]?.username || "");
  const [password, setPassword] = useState(demos[0]?.password || "");
  const [show, setShow] = useState(false),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api<User>(
        "/login",
        "POST",
        Object.fromEntries(new FormData(e.currentTarget)),
      );
      done();
    } catch (err) {
      setError(
        err instanceof ApiError && err.status === 401
          ? "The username or password is incorrect."
          : (err as Error).message,
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="cs-login">
      <section className="cs-login-art">
        <Brand />
        <div className="cs-login-caption">
          <span className="cs-overline">
            <i /> Motor insurance
          </span>
          <h1>
            Your claims,{" "}
            <br />
            in one place.
          </h1>
          <p>Submit evidence, track a claim and find your decision.</p>
        </div>
      </section>
      <section className="cs-login-form">
        <div>
          <span className="cs-overline">Account access</span>
          <h2>Welcome back.</h2>
          <p>Sign in to your ClaimShield workspace.</p>
          <form className="cs-form" onSubmit={submit}>
            {demos.length > 0 && (
              <Field name="Hackathon demo access">
                <select value={role} onChange={e => {
                  const account = demos.find(d => d.role === e.target.value);
                  setRole(e.target.value);
                  setIdentifier(account?.username || "");
                  setPassword(account?.password || "");
                  setError("");
                }}>
                  {demos.map(d => <option key={d.role} value={d.role}>{d.role === "admin" ? "Administrator" : d.role === "investigator" ? "Investigator" : "Customer"}</option>)}
                  <option value="">My own account</option>
                </select>
              </Field>
            )}
            <Field name="Username or email">
              <input
                name="identifier"
                value={identifier} onChange={e => setIdentifier(e.target.value)}
                autoComplete="username"
                required
                autoFocus
                placeholder="Enter your username or email"
              />
            </Field>
            <Field name="Password">
              <span className="cs-pass">
                <input
                  name="password"
                  value={password} onChange={e => setPassword(e.target.value)}
                  type={show ? "text" : "password"}
                  required
                  autoComplete="current-password"
                  placeholder="Enter your password"
                />
                <button
                  type="button"
                  aria-label={show ? "Hide password" : "Show password"}
                  onClick={() => setShow((v) => !v)}
                >
                  {show ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </span>
            </Field>
            {error && (
              <p role="alert" className="cs-error">
                {error}
              </p>
            )}
            <Button className="cs-primary" type="submit" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
              <ArrowRight size={17} />
            </Button>
          </form>
          <div className="cs-login-help">
            Need access? Contact your investigator or administrator.
          </div>
        </div>
      </section>
    </main>
  );
}
function Stat({
  name,
  value,
  icon: Icon,
  tone,
}: {
  name: string;
  value: string | number;
  icon: LucideIcon;
  tone: string;
}) {
  return (
    <div className="cs-stat">
      <span className={"cs-ico " + tone}>
        <Icon size={18} />
      </span>
      <strong>{value}</strong>
      <small>{name}</small>
    </div>
  );
}
function Stats({ d }: { d: Dashboard }) {
  const m = d.analytics;
  return (
    <div className="cs-stats">
      <Stat
        name={
          d.user.role === "investigator" ? "Assigned claims" : "Total claims"
        }
        value={d.claims.length}
        icon={Files}
        tone="blue"
      />
      <Stat
        name={m ? "Open reviews" : "Documents needed"}
        value={
          m
            ? Object.values(m.review_workload).reduce((a, b) => a + b, 0)
            : d.claims.filter((c) => c.status === "missing").length
        }
        icon={ClipboardList}
        tone="amber"
      />
      <Stat
        name={m ? "Auto-processing rate" : "Approved claims"}
        value={
          m
            ? pct(m.route_rates.automatic)
            : d.claims.filter((c) => c.status === "covered").length
        }
        icon={CheckCheck}
        tone="green"
      />
      <Stat
        name={m ? "Mean processing time" : "In progress"}
        value={
          m
            ? m.average_processing_ms == null
              ? "—"
              : (m.average_processing_ms / 1000).toFixed(1) + " s"
            : d.claims.filter((c) =>
                ["queued", "running", "investigation"].includes(c.status),
              ).length
        }
        icon={Clock3}
        tone="purple"
      />
    </div>
  );
}
function Analytics({ d }: { d: Dashboard }) {
  const m = d.analytics!;
  const series = Object.entries(m.daily_first_completions).sort().slice(-14);
  const peak = Math.max(1, ...series.map((v) => v[1]));
  const usages = Object.entries(m.model_usage).flatMap(([agent, models]) =>
    Object.entries(models).flatMap(([model, ops]) =>
      Object.entries(ops).map(([op, u]) => ({ agent, model, op, ...u })),
    ),
  );
  return (
    <div className="cs-stack">
      <Stats d={d} />
      <div className="cs-split">
        <Panel title="Daily claim completions">
          {series.length ? (
            <div className="cs-bars">
              {series.map(([day, n]) => (
                <div key={day}>
                  <b>{n}</b>
                  <i style={{ height: (100 * n) / peak + "px" }} />
                  <small>{day.slice(5)}</small>
                </div>
              ))}
            </div>
          ) : (
            <Empty>Completed claims will populate this chart.</Empty>
          )}
        </Panel>
        <Panel title="Review workload">
          {Object.entries(m.review_workload).length ? (
            Object.entries(m.review_workload).map(([k, n]) => (
              <div className="cs-row" key={k}>
                {words(k)} priority <strong>{n}</strong>
              </div>
            ))
          ) : (
            <Empty>No outstanding reviews.</Empty>
          )}
          {d.user.role === "admin" &&
            d.accounts
              ?.filter((a) => a.role === "investigator")
              .map((a) => (
                <div className="cs-row" key={a.username}>
                  {a.username}
                  <strong>
                    {
                      d.claims.filter((c) => c.investigator === a.username)
                        .length
                    }{" "}
                    assigned
                  </strong>
                </div>
              ))}
        </Panel>
      </div>
      <Panel title="Decision distribution">
        {Object.entries(m.decision_distribution).map(([k, n]) => (
          <div className="cs-row" key={k}>
            {words(k)}
            <b>{n}</b>
          </div>
        ))}
        {!m.processed_claims && <Empty>Awaiting the first decision.</Empty>}
      </Panel>
      <Panel
        title="Model usage"
        side={
          <Link className="cs-link" href="/analytics">
            Detailed analytics ↗
          </Link>
        }
      >
        <div className="cs-row">
          <span>
            <Wallet size={15} /> Estimated processing cost
          </span>
          <strong>
            {m.estimated_processing_usd == null
              ? "Unknown"
              : new Intl.NumberFormat("en", {
                  style: "currency",
                  currency: "USD",
                  maximumFractionDigits: 6,
                }).format(Number(m.estimated_processing_usd))}
          </strong>
        </div>
        <div className="cs-row">
          p95 processing latency
          <strong>
            {m.p95_processing_ms == null
              ? "—"
              : (m.p95_processing_ms / 1000).toFixed(2) + " s"}
          </strong>
        </div>
        {usages.length > 0 && (
          <div className="cs-tablewrap">
            <table>
              <thead>
                <tr>
                  {[
                    "Agent / model",
                    "Operation",
                    "Calls",
                    "Input tokens¹",
                    "Output tokens¹",
                    "Failures",
                  ].map((h) => (
                    <th key={h}>{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {usages.map((u) => (
                  <tr key={u.agent + u.model + u.op}>
                    <td>
                      {u.model}
                      <small>{u.agent}</small>
                    </td>
                    <td>{u.op}</td>
                    <td>{u.invocations}</td>
                    <td>{u.input_tokens_reported}</td>
                    <td>{u.output_tokens_reported}</td>
                    <td>{u.failures}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <small>¹ Totals reported by the provider.</small>
          </div>
        )}
      </Panel>
    </div>
  );
}
type Evaluation = {
  mode: string;
  cases: number;
  abstained: number;
  f1: number;
  precision: number;
  recall: number;
  p95: number;
  accuracy: number;
};
function EvaluationView() {
  const [rows, set] = useState<Evaluation[] | null>(null),
    [error, fail] = useState("");
  useEffect(() => {
    api<Evaluation[]>("/evaluation")
      .then(set)
      .catch((e) => fail(e.message));
  }, []);
  return (
    <Panel title="Provider availability study">
      <p>
        Recorded Phase 6 synthetic benchmark. Both runs use the same held-out
        scenarios.
      </p>
      {rows?.length ? (
        <div className="cs-tablewrap">
          <table>
            <thead>
              <tr>
                {[
                  "Provider mode",
                  "Cases",
                  "Abstentions",
                  "Precision",
                  "Recall",
                  "F1",
                  "Decision accuracy",
                ].map((x) => (
                  <th key={x}>{x}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.mode}>
                  <td>
                    {r.mode === "provider"
                      ? "Gemini enabled"
                      : "Offline fallback"}
                  </td>
                  <td>{r.cases}</td>
                  <td>{r.abstained}</td>
                  <td>{pct(r.precision)}</td>
                  <td>{pct(r.recall)}</td>
                  <td>{r.f1.toFixed(3)}</td>
                  <td>{pct(r.accuracy)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <Empty>
          {error || (!rows ? "Loading results…" : "No benchmark published.")}
        </Empty>
      )}
    </Panel>
  );
}
function Overview({ d, go }: { d: Dashboard; go: (s: string) => void }) {
  const role = d.user.role,
    action =
      role === "customer"
        ? "New claim"
        : role === "admin"
          ? "Accounts"
          : "Claims";
  const recent = [...d.claims]
    .sort((a, b) => (b.created || "").localeCompare(a.created || ""))
    .slice(0, 5);
  return (
    <div className="cs-stack">
      <div className="cs-hero">
        <div>
          <span className="cs-overline">
            <i /> Motor insurance
          </span>
          <h2>
            {role === "customer"
              ? "Your motor claims"
              : role === "admin"
                ? "Operations overview"
                : "Investigation desk"}
          </h2>
          <p>
            {role === "customer"
              ? "Report an incident and follow its progress."
              : role === "admin"
                ? "Manage access, assignments and claim performance."
                : "Review assigned claims and the evidence behind each decision."}
          </p>
          <button onClick={() => go(action)}>
            {role === "admin"
              ? "Manage accounts"
              : role === "investigator"
                ? "Open claim register"
                : "Submit a claim"}
            <ArrowUpRight size={15} />
          </button>
        </div>
      </div>
      <Stats d={d} />
      <div className="cs-split">
        <Panel
          title="Recent claims"
          side={<Jump onClick={() => go("Claims")}>View all</Jump>}
        >
          {recent.length ? (
            recent.map((c) => (
              <button
                className="cs-person"
                key={c.id}
                onClick={() => go("case/" + c.id)}
              >
                <span className="cs-ico blue">
                  <CarFront size={17} />
                </span>
                <span>
                  <strong>{c.title}</strong>
                  <small>{c.id}</small>
                </span>
                <Status value={c.status} />
              </button>
            ))
          ) : (
            <Empty>Your claim register is empty.</Empty>
          )}
        </Panel>
        <Panel title={role === "admin" ? "Management tools" : "Quick access"}>
          {role === "admin" && <Link className="cs-tool" href="/intake"><FilePlus2 size={18}/><strong>New claim intake</strong><ChevronRight size={16}/></Link>}
          {role !== "customer" && (
            <Link className="cs-tool" href="/review-queue">
              <ClipboardList size={18} />
              <strong>Review queue</strong>
              <ChevronRight size={16} />
            </Link>
          )}
          {nav[role].slice(1, 4).map(([name, Icon]) => (
            <button key={name} className="cs-tool" onClick={() => go(name)}>
              <Icon size={18} />
              <strong>{name}</strong>
              <ChevronRight size={16} />
            </button>
          ))}
        </Panel>
      </div>
    </div>
  );
}
function subscribeToView(notify: () => void) {
  window.addEventListener("hashchange", notify);
  window.addEventListener("popstate", notify);
  return () => {
    window.removeEventListener("hashchange", notify);
    window.removeEventListener("popstate", notify);
  };
}
function currentView() {
  try {
    return decodeURIComponent(window.location.hash.slice(1)) || "Overview";
  } catch {
    return "Overview";
  }
}
export function Workspace({ demos = [] }: { demos?: DemoAccount[] }) {
  const view = useSyncExternalStore(
    subscribeToView,
    currentView,
    () => "Overview",
  );
  const [d, set] = useState<Dashboard | null>(null),
    [loading, load] = useState(true),
    [error, fail] = useState(""),
    [drawer, setDrawer] = useState(false);
  function refresh() {
    return api<Dashboard>("/dashboard")
      .then(
        (value) => {
          set(value);
          fail("");
        },
        (e: Error) => {
          if (e instanceof ApiError && e.status === 401) {
            set(null);
            fail("");
          } else fail(e.message);
        },
      )
      .finally(() => load(false));
  }
  useEffect(() => {
    void refresh();
    const expired = () => set(null);
    window.addEventListener("portal-expired", expired);
    return () => window.removeEventListener("portal-expired", expired);
  }, []);
  const go = (s: string) => {
    window.history.pushState(null, "", "#" + encodeURIComponent(s));
    window.dispatchEvent(new Event("hashchange"));
    setDrawer(false);
  };
  if (loading)
    return (
      <main className="cs-loading">
        <Brand />
        <p role="status">Opening workspace…</p>
      </main>
    );
  if (!d && error)
    return (
      <main className="cs-loading">
        <Brand />
        <p role="alert">{error}</p>
        <button onClick={refresh}>Retry connection</button>
      </main>
    );
  if (!d)
    return (
      <Login demos={demos}
        done={() => {
          go("Overview");
          void refresh();
        }}
      />
    );
  const role = d.user.role,
    links = nav[role],
    active = view.startsWith("case/")
      ? "Claims"
      : links.some((v) => v[0] === view)
        ? view
        : "Overview";
  return (
    <div className="cs-app">
      <a
        className="cs-skip"
        href="#workspace-main"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById("workspace-main")?.focus();
        }}
      >
        Skip to content
      </a>
      {drawer && (
        <button
          className="cs-scrim"
          aria-label="Close navigation"
          onClick={() => setDrawer(false)}
        />
      )}
      <aside className={"cs-sidebar " + (drawer ? "cs-open" : "")}>
        <Brand />
        <button
          className="cs-close"
          onClick={() => setDrawer(false)}
          aria-label="Close menu"
        >
          <X />
        </button>
        <div className="cs-worklabel">
          <span className="cs-overline">Workspace</span>
          <b>{roles[role]} portal</b>
        </div>
        <nav aria-label="Workspace">
          {links.map(([name, Icon]) => (
            <button
              key={name}
              className={name === active ? "selected" : ""}
              aria-current={name === active ? "page" : undefined}
              onClick={() => go(name)}
            >
              <Icon size={18} />
              {name}
            </button>
          ))}
        </nav>
        <div className="cs-profile">
          <span className="cs-avatar">
            {d.user.username.slice(0, 2).toUpperCase()}
          </span>
          <span>
            <b>{d.user.username}</b>
            <small>{role === "admin" ? "Administrator" : role}</small>
          </span>
          <button
            aria-label="Sign out"
            onClick={async () => {
              try {
                await api("/logout", "POST");
                set(null);
                go("Overview");
              } catch (e) {
                fail((e as Error).message);
              }
            }}
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>
      <div className="cs-content">
        <header className="cs-top">
          <button
            className="cs-mobile"
            onClick={() => setDrawer(true)}
            aria-label="Open menu"
          >
            <Menu />
          </button>
          <span>
            <PanelLeftClose size={16} />
            {roles[role]}
            <ChevronRight size={13} />
            <b>{active}</b>
          </span>
          <span>
            <CalendarDays size={15} />
            {dateLabel(new Date().toISOString())}
          </span>
        </header>
        <main tabIndex={-1} id="workspace-main" className="cs-main">
          {error && (
            <p role="alert" className="cs-error">
              {error}
            </p>
          )}
          {!view.startsWith("case/") && (
            <div className="cs-pagehead">
              <div>
                <small className="cs-overline">
                  ClaimShield / {roles[role]}
                </small>
                <h1>{active === "Overview" ? "Dashboard" : active}</h1>
              </div>
              <button className="cs-refresh" onClick={refresh}>
                <RefreshCw size={15} /> Refresh
              </button>
            </div>
          )}
          {view.startsWith("case/") ? (
            <CaseDesk
              key={view}
              id={view.slice(5)}
              d={d}
              back={() => go("Claims")}
              reload={refresh}
            />
          ) : active === "Overview" ? (
            <Overview d={d} go={go} />
          ) : active === "Claims" ? (
            <Claims rows={d.claims} open={(id) => go("case/" + id)} />
          ) : active === "New claim" ? (
            <SubmitClaim
              onDone={(id) => {
                void refresh();
                go("case/" + id);
              }}
            />
          ) : active === "Analytics" ? (
            <Analytics d={d} />
          ) : active === "Evaluation" ? (
            <EvaluationView />
          ) : active === "Audit log" ? (
            <Panel title="Recent account and claim activity">
              {d.audit?.map((r, i) => (
                <div className="cs-row" key={i}>
                  <span>
                    <Activity size={15} />
                    {words(r.action)}
                    <small>
                      {r.actor} · {r.subject}
                    </small>
                  </span>
                  <time>{new Date(r.at).toLocaleString()}</time>
                </div>
              ))}
            </Panel>
          ) : (
            <Accounts d={d} reload={refresh} />
          )}
        </main>
      </div>
    </div>
  );
}
