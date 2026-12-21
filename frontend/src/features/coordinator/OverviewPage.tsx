import { Link } from "react-router-dom";
import {
  AlertTriangle,
  ArrowRight,
  Boxes,
  ClipboardList,
  GitBranch,
  HeartHandshake,
  Truck,
} from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useBoard } from "../../hooks/useBoard.ts";
import { useSession } from "../../app/useSession.ts";
import {
  getAssignmentOutstandingLoad,
  getRequestRemainingNeed,
  type InventorySummary,
} from "../../contracts/api.ts";
import { BoardErrorPanel, LoadingPanel } from "../../components/feedback/FeedbackStates.tsx";
import { NeedsReviewBanner, StatusBadge } from "../../components/ui/StatusBadge.tsx";

function InventoryBreakdownRow({ summary }: { summary: InventorySummary }) {
  const total =
    summary.available + summary.reserved + summary.inTransit + summary.delivered;

  return (
    <div style={{ display: "grid", gap: 10 }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
        <h2 style={{ margin: 0, fontSize: 15, textTransform: "capitalize" }}>
          {summary.item}s
        </h2>
        <span className="mono" style={{ fontSize: 12, color: "var(--wr-muted)" }}>
          Conserved total: {total}
        </span>
      </div>
      <div className="wr-metric-grid">
        <article className="wr-metric-card">
          <span className="wr-eyebrow">Available</span>
          <strong className="wr-metric-value" style={{ color: "var(--wr-ice-cyan)" }}>
            {summary.available}
          </strong>
          <small style={{ color: "var(--wr-muted)", fontSize: 12 }}>Ready to claim</small>
        </article>
        <article className="wr-metric-card">
          <span className="wr-eyebrow">Reserved</span>
          <strong className="wr-metric-value">{summary.reserved}</strong>
          <small style={{ color: "var(--wr-muted)", fontSize: 12 }}>Claimed, awaiting pickup</small>
        </article>
        <article className="wr-metric-card">
          <span className="wr-eyebrow">In Transit</span>
          <strong className="wr-metric-value" style={{ color: "var(--wr-warm-amber)" }}>
            {summary.inTransit}
          </strong>
          <small style={{ color: "var(--wr-muted)", fontSize: 12 }}>Outstanding on road</small>
        </article>
        <article className="wr-metric-card">
          <span className="wr-eyebrow">Delivered</span>
          <strong className="wr-metric-value" style={{ color: "var(--wr-success)" }}>
            {summary.delivered}
          </strong>
          <small style={{ color: "var(--wr-muted)", fontSize: 12 }}>Shelter-confirmed receipts</small>
        </article>
      </div>
    </div>
  );
}

export function OverviewPage() {
  const { role, session, receiptHistory } = useSession();
  const boardQuery = useBoard();

  if (boardQuery.isLoading) {
    return <LoadingPanel />;
  }
  if (boardQuery.isError || !boardQuery.data) {
    return <BoardErrorPanel error={boardQuery.error} onRetry={() => void boardQuery.refetch()} />;
  }

  const board = boardQuery.data;
  const reviewQueue = board.assignments.filter((a) => a.needsReview);
  const collectionPoints = board.places.filter((p) => p.role === "collection");
  const shelters = board.places.filter((p) => p.role === "shelter");

  const chartData = board.inventory.map((inv) => ({
    name: inv.item === "blanket" ? "Blankets" : "Jackets",
    Available: inv.available,
    Reserved: inv.reserved,
    "In Transit": inv.inTransit,
    Delivered: inv.delivered,
  }));

  const demandChartData = board.requests.map((req) => ({
    name: req.id,
    Target: req.target,
    Allocated: req.allocated,
    Delivered: req.delivered,
  }));

  const roleHeading =
    role === "coordinator"
      ? "Relief Network Command Centre"
      : role === "volunteer"
        ? `Volunteer Mission Deck (${session.localIdentity.subject})`
        : `Shelter Operations (${session.localIdentity.shelterIds.join(", ") || "Scoped"})`;

  return (
    <div style={{ display: "grid", gap: 20 }}>
      <div style={{ display: "flex", flexWrap: "wrap", justifyContent: "space-between", alignItems: "flex-end", gap: 14 }}>
        <div>
          <p className="wr-eyebrow">Mission Control / {role.replace("_", " ")}</p>
          <h1 style={{ margin: "6px 0 4px", fontSize: "clamp(24px, 3vw, 32px)" }}>
            {roleHeading}
          </h1>
          <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 14 }}>
            Authoritative board scoped by server identity. No fabricated stock, routes, or history.
          </p>
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          {role === "coordinator" && (
            <Link to="/app/inventory" className="wr-btn wr-btn-primary">
              <Boxes size={16} aria-hidden="true" />
              Register donation
            </Link>
          )}
          {role === "volunteer" && (
            <Link to="/app/assignments" className="wr-btn wr-btn-primary">
              <ClipboardList size={16} aria-hidden="true" />
              Claim & manage runs
            </Link>
          )}
          {role === "shelter_manager" && (
            <Link to="/app/shelters" className="wr-btn wr-btn-primary">
              <HeartHandshake size={16} aria-hidden="true" />
              Manage requests & receipts
            </Link>
          )}
        </div>
      </div>

      {/* Prominent Review Alerts */}
      {reviewQueue.length > 0 && (
        <section aria-label="Routes requiring review" style={{ display: "grid", gap: 10 }}>
          {reviewQueue.map((assignment) => (
            <div key={assignment.id} style={{ display: "grid", gap: 8 }}>
              <NeedsReviewBanner assignmentId={assignment.id} />
              {role === "coordinator" && (
                <div>
                  <Link to="/app/redistribution" className="wr-btn wr-btn-primary">
                    <GitBranch size={15} aria-hidden="true" />
                    Open Redistribution Review for {assignment.id}
                    <ArrowRight size={15} aria-hidden="true" />
                  </Link>
                </div>
              )}
            </div>
          ))}
        </section>
      )}

      {/* Separate Inventory Totals per Item */}
      <section aria-label="Authoritative inventory summary" style={{ display: "grid", gap: 16 }}>
        {board.inventory.length === 0 ? (
          <div className="wr-panel">
            <p style={{ margin: 0, color: "var(--wr-muted)" }}>
              No inventory summaries returned for this scope.
            </p>
          </div>
        ) : (
          board.inventory.map((summary) => (
            <InventoryBreakdownRow key={summary.item} summary={summary} />
          ))
        )}
      </section>

      {/* Visual Network + Review / Attention Queue */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 310px), 1fr))", gap: 16 }}>
        <section className="wr-panel" aria-label="Abstract relief network">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
            <div>
              <p className="wr-eyebrow">Abstract Network Topology</p>
              <h2 style={{ margin: "4px 0 0", fontSize: 18 }}>Collection to Shelter Flow</h2>
            </div>
            <StatusBadge tone="info" label={`${board.assignments.length} active run(s)`} />
          </div>

          <svg
            viewBox="0 0 460 190"
            role="img"
            aria-label="Abstract operational network connecting collection points and shelters"
            style={{
              width: "100%",
              height: 190,
              background: "#081626",
              borderRadius: 10,
              border: "1px solid var(--wr-line)",
            }}
          >
            {/* Route lines */}
            {shelters.map((shelter, idx) => {
              const y = shelters.length === 1 ? 95 : 52 + idx * 86;
              const activeStop = board.assignments.some((a) =>
                a.stops.some((s) =>
                  board.requests.some((r) => r.id === s.requestId && r.shelterId === shelter.id),
                ),
              );
              const needsRev = board.assignments.some(
                (a) =>
                  a.needsReview &&
                  a.stops.some((s) =>
                    board.requests.some((r) => r.id === s.requestId && r.shelterId === shelter.id),
                  ),
              );
              return (
                <g key={shelter.id}>
                  <line
                    x1="100"
                    y1="95"
                    x2="350"
                    y2={y}
                    stroke={needsRev ? "#FFAD55" : activeStop ? "#69DDF5" : "#2A4058"}
                    strokeWidth={activeStop ? 3 : 1.5}
                    strokeDasharray={needsRev ? "6 4" : undefined}
                  />
                  <circle
                    cx="350"
                    cy={y}
                    r="16"
                    fill="#142C46"
                    stroke={needsRev ? "#FFAD55" : "#69DDF5"}
                    strokeWidth="2"
                  />
                  <text x="350" y={y + 4} textAnchor="middle" fill="#F1F5F9" fontSize="11" fontWeight="700">
                    {shelter.id}
                  </text>
                  <text x="350" y={y + 30} textAnchor="middle" fill="#9AAABD" fontSize="10">
                    {shelter.name}
                  </text>
                </g>
              );
            })}

            {/* Collection Depot */}
            <circle cx="100" cy="95" r="20" fill="#142C46" stroke="#FFAD55" strokeWidth="2.5" />
            <text x="100" y="99" textAnchor="middle" fill="#F1F5F9" fontSize="12" fontWeight="700">
              {collectionPoints[0]?.id ?? "DEPOT"}
            </text>
            <text x="100" y="132" textAnchor="middle" fill="#9AAABD" fontSize="10">
              {collectionPoints[0]?.name ?? "Scoped view"}
            </text>

            {/* Transit Midpoint Marker */}
            {board.assignments.some((a) => a.status === "in_transit") && (
              <g>
                <circle cx="220" cy="95" r="10" fill="#FFAD55" />
                <text x="220" y="75" textAnchor="middle" fill="#FFAD55" fontSize="10" fontWeight="700">
                  IN TRANSIT
                </text>
              </g>
            )}
          </svg>
          <p style={{ margin: "10px 0 0", fontSize: 12, color: "var(--wr-muted)" }}>
            Abstract topology only — OpenAPI <code className="mono">Place</code> exposes{" "}
            <code className="mono">id</code>, <code className="mono">name</code>, and{" "}
            <code className="mono">role</code> (no real GPS coordinates).
          </p>
        </section>

        <section className="wr-panel" aria-label="Attention queue and active assignments">
          <p className="wr-eyebrow">Operational Attention Queue</p>
          <h2 style={{ margin: "4px 0 14px", fontSize: 18 }}>
            Active Assignments ({board.assignments.length})
          </h2>

          {board.assignments.length === 0 ? (
            <div style={{ padding: "24px 12px", textAlign: "center", color: "var(--wr-muted)" }}>
              <Truck size={26} style={{ margin: "0 auto 8px", opacity: 0.7 }} aria-hidden="true" />
              <p style={{ margin: 0, fontWeight: 600, color: "var(--wr-snow)" }}>
                No active assignments in this scope
              </p>
              <p style={{ margin: "6px 0 0", fontSize: 13 }}>
                {role === "volunteer"
                  ? "Claim an available whole bundle in Assignments to begin a delivery run."
                  : "Assignments appear here after a volunteer claims an available bundle."}
              </p>
            </div>
          ) : (
            <div style={{ display: "grid", gap: 10 }}>
              {board.assignments.map((assignment) => {
                const outstanding = getAssignmentOutstandingLoad(assignment);
                return (
                  <article
                    key={assignment.id}
                    className="wr-panel-elevated"
                    style={{ padding: 14, display: "grid", gap: 8 }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <strong className="mono">{assignment.id}</strong>
                      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                        <StatusBadge
                          tone={assignment.status === "in_transit" ? "info" : "neutral"}
                          label={assignment.status.replace("_", " ")}
                        />
                        {assignment.needsReview && (
                          <StatusBadge tone="warn" label="Needs review" />
                        )}
                      </div>
                    </div>
                    <div style={{ fontSize: 13, color: "#cbd5e1" }}>
                      Bundle <code className="mono">{assignment.bundleId}</code> · Volunteer{" "}
                      <code className="mono">{assignment.volunteerId}</code> · Outstanding{" "}
                      <strong className="mono">{outstanding}</strong> · v{assignment.version}
                    </div>
                    <div style={{ fontSize: 12, color: "var(--wr-muted)" }}>
                      Stops:{" "}
                      {assignment.stops
                        .map((s) => `${s.requestId} (${s.delivered}/${s.quantity} delivered)`)
                        .join(" · ")}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>
      </div>

      {/* Recharts Analytics (Authoritative Snapshot Only — No Invented History) */}
      <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 310px), 1fr))", gap: 16 }}>
        <section className="wr-panel" aria-label="Inventory distribution chart">
          <p className="wr-eyebrow">Live Snapshot Analytics</p>
          <h2 style={{ margin: "4px 0 14px", fontSize: 18 }}>Inventory State by Item</h2>
          <div style={{ width: "100%", height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={chartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#243a52" />
                <XAxis dataKey="name" stroke="#9AAABD" fontSize={12} />
                <YAxis stroke="#9AAABD" fontSize={12} allowDecimals={false} />
                <Tooltip
                  contentStyle={{
                    backgroundColor: "#0B192C",
                    border: "1px solid #2A4058",
                    borderRadius: 8,
                    color: "#F1F5F9",
                  }}
                />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="Available" fill="#69DDF5" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Reserved" fill="#4E8CC4" radius={[4, 4, 0, 0]} />
                <Bar dataKey="In Transit" fill="#FFAD55" radius={[4, 4, 0, 0]} />
                <Bar dataKey="Delivered" fill="#35C58B" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        <section className="wr-panel" aria-label="Shelter demand chart">
          <p className="wr-eyebrow">Shelter Demand Coverage</p>
          <h2 style={{ margin: "4px 0 14px", fontSize: 18 }}>Target vs Allocated vs Delivered</h2>
          {demandChartData.length === 0 ? (
            <p style={{ color: "var(--wr-muted)", fontSize: 13 }}>
              No shelter requests visible in this role scope.
            </p>
          ) : (
            <div style={{ width: "100%", height: 220 }}>
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={demandChartData} margin={{ top: 8, right: 12, left: -12, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#243a52" />
                  <XAxis dataKey="name" stroke="#9AAABD" fontSize={12} />
                  <YAxis stroke="#9AAABD" fontSize={12} allowDecimals={false} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#0B192C",
                      border: "1px solid #2A4058",
                      borderRadius: 8,
                      color: "#F1F5F9",
                    }}
                  />
                  <Legend wrapperStyle={{ fontSize: 12 }} />
                  <Bar dataKey="Target" fill="#9AAABD" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Allocated" fill="#FFAD55" radius={[4, 4, 0, 0]} />
                  <Bar dataKey="Delivered" fill="#35C58B" radius={[4, 4, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </section>
      </div>

      {/* Shelter Requests Snapshot & Over-Allocation Check */}
      <section className="wr-panel" aria-label="Scoped shelter requests">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12, flexWrap: "wrap", gap: 8 }}>
          <div>
            <p className="wr-eyebrow">Demand Snapshot</p>
            <h2 style={{ margin: "4px 0 0", fontSize: 18 }}>Shelter Requests ({board.requests.length})</h2>
          </div>
          {receiptHistory.length > 0 && (
            <StatusBadge
              tone="success"
              label={`${receiptHistory.length} receipt confirmation(s) saved`}
            />
          )}
        </div>

        {board.requests.length === 0 ? (
          <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 13 }}>
            No requests returned for the current identity.
          </p>
        ) : (
          <div className="wr-table-wrap" tabIndex={0}>
            <table className="wr-table">
              <thead>
                <tr>
                  <th>Request ID</th>
                  <th>Shelter</th>
                  <th>Item</th>
                  <th>Target</th>
                  <th>Allocated</th>
                  <th>Delivered</th>
                  <th>Open Need</th>
                  <th>Urgency</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {board.requests.map((req) => {
                  const overAllocated = req.allocated + req.delivered > req.target;
                  const remaining = getRequestRemainingNeed(req);
                  return (
                    <tr key={req.id}>
                      <td className="mono">{req.id} <span style={{ color: "var(--wr-muted)" }}>v{req.version}</span></td>
                      <td className="mono">{req.shelterId}</td>
                      <td style={{ textTransform: "capitalize" }}>{req.item}</td>
                      <td className="mono">{req.target}</td>
                      <td className="mono">{req.allocated}</td>
                      <td className="mono">{req.delivered}</td>
                      <td className="mono">{remaining}</td>
                      <td>
                        <StatusBadge
                          tone={req.urgency === "critical" ? "error" : req.urgency === "high" ? "warn" : "neutral"}
                          label={req.urgency}
                        />
                      </td>
                      <td>
                        {overAllocated ? (
                          <span style={{ display: "inline-flex", alignItems: "center", gap: 6, color: "#ffd099", fontSize: 12, fontWeight: 600 }}>
                            <AlertTriangle size={14} aria-hidden="true" />
                            Over-allocated (+{req.allocated + req.delivered - req.target})
                          </span>
                        ) : remaining === 0 ? (
                          <StatusBadge tone="success" label="Covered" />
                        ) : (
                          <StatusBadge tone="info" label="Open need" />
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
