import { Guide } from "../../app/Guide";
import { publicDemo } from "../../app/walkthrough";
import { useState } from "react";
import { NavLink, Outlet, Link } from "react-router-dom";
import {
  Boxes,
  ClipboardList,
  Compass,
  FlaskConical,
  GitBranch,
  HeartHandshake,
  LayoutDashboard,
  Menu,
  RefreshCw,
  ShieldCheck,
  Snowflake,
  X,
} from "lucide-react";
import { useSession } from "../../app/useSession.ts";
import { useBoard } from "../../hooks/useBoard.ts";
import {
  LOCAL_DEMO_IDENTITIES,
  type LocalDemoUserId,
} from "../../services/auth.ts";
import type { UserRole } from "../../contracts/api.ts";
import { RoleBadge, StatusBadge, TimestampLabel } from "../ui/StatusBadge.tsx";
import { FixtureModeBanner } from "../feedback/FeedbackStates.tsx";
import { UncertainAttemptsBar } from "../feedback/UncertainAttemptsBar.tsx";

export function MissionControlShell() {
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [tokenDraft, setTokenDraft] = useState("");
  const [roleDraft, setRoleDraft] = useState<UserRole>("coordinator");
  const {
    session,
    role,
    dataSourceMode,
    setDataSourceMode,
    switchLocalIdentity,
    setProductionToken,
    announcement,
  } = useSession();

  const boardQuery = useBoard();
  const reviewCount =
    boardQuery.data?.assignments.filter((a) => a.needsReview).length ?? 0;

  const navItems = [
    { to: "/app", label: "Overview", icon: LayoutDashboard, end: true, badge: 0 },
    { to: "/app/inventory", label: "Inventory & Donations", icon: Boxes, end: false, badge: 0 },
    { to: "/app/assignments", label: "Assignments", icon: ClipboardList, end: false, badge: 0 },
    {
      to: "/app/redistribution",
      label: "Redistribution",
      icon: GitBranch,
      end: false,
      badge: role === "coordinator" ? reviewCount : 0,
    },
    { to: "/app/shelters", label: "Shelters & Receipts", icon: HeartHandshake, end: false, badge: 0 },
    { to: "/app/demo", label: "Demo Evidence", icon: FlaskConical, end: false, badge: 0 },
  ];

  const lastUpdatedIso =
    boardQuery.dataUpdatedAt > 0
      ? new Date(boardQuery.dataUpdatedAt).toISOString()
      : null;

  const connectionTone =
    dataSourceMode !== "live"
      ? "warn"
      : boardQuery.isError
        ? "error"
        : boardQuery.isSuccess
          ? "success"
          : "info";

  const connectionLabel =
    dataSourceMode !== "live"
      ? "Sample Preview"
      : boardQuery.isError
        ? "API Offline"
        : boardQuery.isFetching
          ? "Refreshing"
          : boardQuery.isSuccess
            ? "Connected"
            : "Connecting";

  return (
    <div className="wr-shell">
      <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); document.getElementById("main-content")?.focus(); }}>
        Skip to operational workspace
      </a>

      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {announcement}
      </div>

      <div
        className={`wr-backdrop ${drawerOpen ? "open" : ""}`}
        onClick={() => setDrawerOpen(false)}
        aria-hidden="true"
      />

      <aside className={`wr-sidebar ${drawerOpen ? "open" : ""}`} aria-label="Mission Control navigation">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
          <Link to="/" className="wr-brand" style={{ flex: 1 }}>
            <Snowflake size={22} aria-hidden="true" />
            <span>
              <strong>WARMROUTE</strong>
              <small>RELIEF COMMAND</small>
            </span>
          </Link>
          <button
            type="button"
            className="wr-btn wr-btn-ghost wr-menu-btn"
            aria-label="Close navigation menu"
            onClick={() => setDrawerOpen(false)}
            style={{ padding: "0 10px" }}
          >
            <X size={18} />
          </button>
        </div>

        <p className="wr-eyebrow" style={{ paddingLeft: 10 }}>
          Workspace
        </p>

        <nav className="wr-nav">
          {navItems.map(({ to, label, icon: Icon, end, badge }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              onClick={() => setDrawerOpen(false)}
            >
              <Icon size={18} aria-hidden="true" />
              <span>{label}</span>
              {badge > 0 && <span className="wr-nav-badge">{badge}</span>}
            </NavLink>
          ))}
        </nav>

        <div style={{ marginTop: 8 }}>
          <Link to="/" className="wr-btn wr-btn-ghost" style={{ width: "100%", fontSize: 13 }}>
            <Compass size={16} aria-hidden="true" />
            View 3D Winter Story
          </Link>
        </div>

        <div className="wr-sidebar-footer">
          <div style={{ display: "flex", alignItems: "center", gap: 6, color: "var(--wr-snow)" }}>
            <ShieldCheck size={14} style={{ color: "var(--wr-ice-cyan)" }} aria-hidden="true" />
            <span>{publicDemo ? "BROWSER SIMULATION" : session.mode === "local" ? "LOCAL DEMO MODE" : "SIGNED-IN MODE"}</span>
          </div>
          <p style={{ margin: 0, lineHeight: 1.5 }}>
            {"Choose a role to see its workspace."}
          </p>
          <p style={{ margin: 0, fontStyle: "italic", color: "#cbd5e1" }}>
            Every blanket. Every mile. Every life matters.
          </p>
        </div>
      </aside>

      <div className="wr-main">
        <header className="wr-topbar">
          <div className="wr-topbar-left">
            <button
              type="button"
              className="wr-btn wr-btn-secondary wr-menu-btn"
              aria-label="Open navigation menu"
              aria-expanded={drawerOpen}
              onClick={() => setDrawerOpen((prev) => !prev)}
            >
              <Menu size={18} />
            </button>
            <RoleBadge role={role} />
            <StatusBadge tone={connectionTone} label={connectionLabel} />
            <TimestampLabel iso={lastUpdatedIso} />
          </div>

          <div className="wr-topbar-right">
            {session.mode === "local" ? (
              <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", maxWidth: "100%" }}>
                <label htmlFor="demo-identity-select" className="wr-eyebrow">
                  Demo user
                </label>
                <select
                  id="demo-identity-select"
                  className="wr-select"
                  style={{ width: "auto", maxWidth: "100%" }}
                  value={session.localIdentity.id}
                  onChange={(e) => void switchLocalIdentity(e.target.value as LocalDemoUserId)}
                >
                  {LOCAL_DEMO_IDENTITIES.map((entry) => (
                    <option key={entry.id} value={entry.id}>
                      {entry.label}
                    </option>
                  ))}
                </select>
              </div>
            ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void setProductionToken(tokenDraft.trim() || null, roleDraft);
                }}
                style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}
              >
                <select
                  aria-label="Workspace role view"
                  className="wr-select"
                  style={{ width: "auto" }}
                  value={roleDraft}
                  onChange={(e) => setRoleDraft(e.target.value as UserRole)}
                >
                  <option value="coordinator">Coordinator view</option>
                  <option value="volunteer">Volunteer view</option>
                  <option value="shelter_manager">Shelter Manager view</option>
                </select>
                <input
                  type="password"
                  aria-label="Cognito access token"
                  placeholder="Cognito access JWT (in-memory)"
                  className="wr-input"
                  style={{ width: 220 }}
                  value={tokenDraft}
                  onChange={(e) => setTokenDraft(e.target.value)}
                />
                <button type="submit" className="wr-btn wr-btn-secondary">
                  Apply token
                </button>
              </form>
            )}

            {!publicDemo && <> <select
              aria-label="Data source mode"
              className="wr-select"
              style={{ width: "auto" }}
              value={dataSourceMode}
              onChange={(e) =>
                setDataSourceMode(e.target.value as "live" | "seed_fixture" | "review_fixture")
              }
            >
              <option value="live">Live Data</option>
              <option value="seed_fixture">Sample: Fresh Start (50 available)</option>
              <option value="review_fixture">Sample: Needs Review</option>
            </select>

            <button
              type="button"
              className="wr-btn wr-btn-secondary"
              onClick={() => void boardQuery.refetch()}
              disabled={boardQuery.isFetching}
              aria-label="Refresh board data"
            >
              <RefreshCw
                size={15}
                className={boardQuery.isFetching ? "animate-spin" : undefined}
                aria-hidden="true"
              />
              Refresh
            </button> </>}
          </div>
        </header>

        <main id="main-content" tabIndex={-1} className="wr-content">
          {publicDemo ? <Guide /> : <FixtureModeBanner />}
          <UncertainAttemptsBar />
          <Outlet />
        </main>

        <nav className="wr-bottom-nav" aria-label="Mobile quick navigation">
          {(role === "volunteer"
            ? [
                { to: "/app", label: "Home", icon: LayoutDashboard, end: true },
                { to: "/app/assignments", label: "Runs", icon: ClipboardList, end: false },
                { to: "/app/inventory", label: "Bundles", icon: Boxes, end: false },
                { to: "/app/demo", label: "Demo", icon: FlaskConical, end: false },
              ]
            : role === "shelter_manager"
              ? [
                  { to: "/app", label: "Home", icon: LayoutDashboard, end: true },
                  { to: "/app/shelters", label: "Shelters", icon: HeartHandshake, end: false },
                  { to: "/app/assignments", label: "Incoming", icon: ClipboardList, end: false },
                  { to: "/app/demo", label: "Demo", icon: FlaskConical, end: false },
                ]
              : [
                  { to: "/app", label: "Overview", icon: LayoutDashboard, end: true },
                  { to: "/app/inventory", label: "Inventory", icon: Boxes, end: false },
                  { to: "/app/redistribution", label: "Review", icon: GitBranch, end: false },
                  { to: "/app/demo", label: "Demo", icon: FlaskConical, end: false },
                ]
          ).map(({ to, label, icon: Icon, end }) => (
            <NavLink key={`mob-${to}`} to={to} end={end}>
              <Icon size={18} aria-hidden="true" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
      </div>
    </div>
  );
}
