import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  GitBranch,
  RefreshCw,
  ShieldAlert,
  Terminal,
  Upload,
} from "lucide-react";
import { useBoard } from "../../hooks/useBoard.ts";
import { useSession } from "../../app/useSession.ts";
import {
  getAssignmentOutstandingLoad,
  type Assignment,
} from "../../contracts/api.ts";
import type {
  FreshnessResult,
  PlannerEnvelope,
  RedistributionProposal,
} from "../../contracts/planner.ts";
import {
  RVVK_PROPOSAL_FIXTURES,
  RVVK_STALE_FRESHNESS_FIXTURE,
} from "../../contracts/devFixtures.ts";
import {
  buildCliFreshnessCommand,
  buildCliRedistributeCommand,
  getConfiguredLoopbackPlannerUrl,
  isProposalApprovable,
  parseRedistributionProposalJson,
  requestPlannerRedistributionViaAdapter,
  verifyProposalFreshnessAgainstBoard,
} from "../../services/planner.ts";
import { getBoard } from "../../services/api.ts";
import {
  BoardErrorPanel,
  LoadingPanel,
  MutationFeedbackBanner,
} from "../../components/feedback/FeedbackStates.tsx";
import { NeedsReviewBanner, StatusBadge } from "../../components/ui/StatusBadge.tsx";

export function RedistributionPage() {
  const { role, session, runTrackedMutation, dataSourceMode } = useSession();
  const boardQuery = useBoard();

  const [selectedAssignmentId, setSelectedAssignmentId] = useState<string>("");
  const [envelope, setEnvelope] = useState<PlannerEnvelope<RedistributionProposal> | null>(null);
  const [freshness, setFreshness] = useState<FreshnessResult | null>(null);
  const [cliJsonInput, setCliJsonInput] = useState("");
  const [parseError, setParseError] = useState<string | null>(null);
  const [checkingFreshness, setCheckingFreshness] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [commitError, setCommitError] = useState<unknown>(null);
  const [commitSuccess, setCommitSuccess] = useState<string | null>(null);

  if (boardQuery.isLoading) return <LoadingPanel />;
  if (boardQuery.isError || !boardQuery.data) {
    return <BoardErrorPanel error={boardQuery.error} onRetry={() => void boardQuery.refetch()} />;
  }

  const board = boardQuery.data;
  const inTransitAssignments = board.assignments.filter((a) => a.status === "in_transit");
  const reviewAssignments = inTransitAssignments.filter((a) => a.needsReview);
  const activeAssignment =
    inTransitAssignments.find((a) => a.id === selectedAssignmentId) ??
    reviewAssignments[0] ??
    inTransitAssignments[0] ??
    null;

  const loopbackAdapterUrl = getConfiguredLoopbackPlannerUrl();
  const proposal = envelope?.data ?? null;
  const canApprove =
    role === "coordinator" &&
    dataSourceMode === "live" &&
    envelope?.source !== "rvvk_fixture" &&
    proposal?.assignmentId === activeAssignment?.id &&
    !submitting &&
    !checkingFreshness &&
    isProposalApprovable(proposal, freshness);

  function loadFixture(key: keyof typeof RVVK_PROPOSAL_FIXTURES) {
    const fixture = RVVK_PROPOSAL_FIXTURES[key];
    setParseError(null);
    setCommitError(null);
    setCommitSuccess(null);
    setEnvelope({
      data: fixture.proposal,
      source: "rvvk_fixture",
      sourceLabel: `SAMPLE PREVIEW — ${fixture.label}`,
      loadedAt: new Date().toISOString(),
    });
    // Run immediate freshness check against current board snapshot
    setFreshness(verifyProposalFreshnessAgainstBoard(fixture.proposal, board));
  }

  function clearPreview() {
    setEnvelope(null);
    setFreshness(null);
    setCommitSuccess(null);
    setCommitError(null);
  }

  function handleImportCliProposal() {
    clearPreview();
    setParseError(null);
    setCommitError(null);
    setCommitSuccess(null);
    try {
      const parsed = parseRedistributionProposalJson(cliJsonInput);
      setEnvelope({
        data: parsed,
        source: "cli_json_import",
        sourceLabel: "Imported route plan JSON",
        loadedAt: new Date().toISOString(),
      });
      setFreshness(verifyProposalFreshnessAgainstBoard(parsed, board));
    } catch (err) {
      setParseError(err instanceof Error ? err.message : "Failed to parse planner JSON.");
    }
  }

  async function handleQueryLoopbackAdapter() {
    if (!activeAssignment || role !== "coordinator" || dataSourceMode !== "live") return;
    clearPreview();
    setParseError(null);
    setCommitError(null);
    setCommitSuccess(null);
    try {
      const snapshot = await getBoard(session);
      const result = await requestPlannerRedistributionViaAdapter(snapshot, activeAssignment.id);
      setEnvelope(result);
      setFreshness(verifyProposalFreshnessAgainstBoard(result.data, snapshot));
    } catch (err) {
      setParseError(err instanceof Error ? err.message : "Route Planner connection error.");
    }
  }

  async function handleFreshnessCheck() {
    if (!proposal) return;
    setCheckingFreshness(true);
    setCommitError(null);
    try {
      const latestBoard =
        dataSourceMode === "live" ? await getBoard(session) : board;
      const result = verifyProposalFreshnessAgainstBoard(proposal, latestBoard);
      setFreshness(result);
    } catch (err) {
      setCommitError(err);
    } finally {
      setCheckingFreshness(false);
    }
  }

  async function handleApproveAndCommit() {
    if (!canApprove || !proposal?.requestBody) return;
    setSubmitting(true);
    setCommitError(null);
    setCommitSuccess(null);

    try {
      // Mandatory pre-approval freshness re-check against latest coordinator board (Master Brief §16)
      const freshBoard = await getBoard(session);
      const checked = verifyProposalFreshnessAgainstBoard(proposal, freshBoard);
      setFreshness(checked);

      if (!isProposalApprovable(proposal, checked)) {
        setCommitError(
          new Error(
            `Stale snapshot detected before approval: ${checked.reasons.join("; ")}. Recompute proposal and obtain renewed coordinator approval.`,
          ),
        );
        return;
      }

      const { data } = await runTrackedMutation<Assignment>({
        label: `Approve redistribution for ${proposal.assignmentId}`,
        method: "POST",
        path: `/assignments/${encodeURIComponent(proposal.assignmentId)}/reallocate`,
        payload: proposal.requestBody,
      });

      setCommitSuccess(
        `Saved new route for ${data.id} (v${data.version}${data.needsReview ? ", still flagged for review" : ", review cleared"}). Stops: ${data.stops
          .map((s) => `${s.requestId}: ${s.quantity}`)
          .join(", ")}.`,
      );
      setEnvelope(null);
      setFreshness(null);
    } catch (err) {
      setCommitError(err);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div style={{ display: "grid", gap: 20 }}>
      <div>
        <p className="wr-eyebrow">Planner & Coordinator Approval</p>
        <h1 style={{ margin: "6px 0 4px", fontSize: "clamp(24px, 3vw, 30px)" }}>
          Redistribution Review Centre
        </h1>
        <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 14 }}>
          The Route Planner only suggests a new plan (<strong>Preview — nothing changed yet</strong>).
          Nothing changes until a Coordinator approves it after checking the latest board.
        </p>
      </div>

      {role !== "coordinator" && (
        <div className="wr-banner wr-banner-warn" role="alert">
          <div style={{ display: "flex", gap: 10 }}>
            <ShieldAlert size={18} aria-hidden="true" />
            <span>
              Approving a new route requires the <strong>Coordinator</strong> role. Switch to{" "}
              <strong>Coordinator</strong> in the top bar to review the full board and approve changes.
            </span>
          </div>
        </div>
      )}

      <MutationFeedbackBanner
        error={commitError}
        successMessage={commitSuccess}
        onClear={() => {
          setCommitError(null);
          setCommitSuccess(null);
        }}
      />

      {/* Review Queue Selector */}
      <section className="wr-panel" aria-label="In-transit assignments eligible for redistribution">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, marginBottom: 12 }}>
          <div>
            <p className="wr-eyebrow">Active In-Transit Assignments</p>
            <h2 style={{ margin: "4px 0 0", fontSize: 18 }}>
              Review Queue ({reviewAssignments.length} flagged · {inTransitAssignments.length} in transit)
            </h2>
          </div>
          {inTransitAssignments.length > 0 && (
            <select
              aria-label="Select in-transit assignment"
              className="wr-select"
              style={{ width: "auto", minWidth: 240 }}
              value={activeAssignment?.id ?? ""}
              onChange={(e) => { clearPreview(); setSelectedAssignmentId(e.target.value); }}
            >
              {inTransitAssignments.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.id} · load {getAssignmentOutstandingLoad(a)} · v{a.version}
                  {a.needsReview ? " · NEEDS REVIEW" : ""}
                </option>
              ))}
            </select>
          )}
        </div>

        {activeAssignment ? (
          <div style={{ display: "grid", gap: 10 }}>
            {activeAssignment.needsReview && <NeedsReviewBanner assignmentId={activeAssignment.id} />}
            <div style={{ fontSize: 13, color: "#cbd5e1" }}>
              Assignment <strong className="mono">{activeAssignment.id}</strong> (Bundle{" "}
              <code className="mono">{activeAssignment.bundleId}</code>, v{activeAssignment.version}) ·
              Outstanding load: <strong className="mono">{getAssignmentOutstandingLoad(activeAssignment)}</strong> ·
              Current stops:{" "}
              {activeAssignment.stops
                .map((s) => `${s.requestId} (${s.quantity - s.delivered} outstanding / ${s.delivered} delivered)`)
                .join(" · ")}
            </div>
          </div>
        ) : (
          <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 13 }}>
            No trips are on the road right now. You can still preview sample route plans below.
          </p>
        )}
      </section>

      {/* Planner Transport Panel */}
      <section className="wr-panel" aria-label="Route planner and proposal input">
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
          <Terminal size={18} style={{ color: "var(--wr-ice-cyan)" }} aria-hidden="true" />
          <div>
            <p className="wr-eyebrow">Route Planner</p>
            <h2 style={{ margin: "2px 0 0", fontSize: 18 }}>Load Suggested Plan for Review</h2>
          </div>
        </div>

        <div className="wr-banner wr-banner-info" style={{ marginBottom: 14 }}>
          <div>
            <strong>Planner status:</strong>{" "}
            {loopbackAdapterUrl ? (
              <>
                Built-in Route Planner is connected and ready. Click{" "}
                <strong>Generate route preview</strong> below — nothing changes until you approve.
              </>
            ) : (
              <>
                The automatic Route Planner isn&apos;t connected in this session. You can import a
                saved plan (advanced) or explore the sample scenarios below.
              </>
            )}
          </div>
        </div>

        <div style={{ display: "grid", gap: 12 }}>
          {loopbackAdapterUrl && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
              <button
                type="button"
                className="wr-btn wr-btn-primary"
                disabled={!activeAssignment || role !== "coordinator" || dataSourceMode !== "live" || submitting}
                onClick={() => void handleQueryLoopbackAdapter()}
              >
                <GitBranch size={15} aria-hidden="true" />
                Generate route preview
              </button>
            </div>
          )}

          <details>
            <summary style={{ cursor: "pointer", fontSize: 13, color: "var(--wr-ice-cyan)", fontWeight: 600 }}>
              Import a saved plan manually (advanced)
            </summary>
            <div style={{ display: "grid", gap: 12, marginTop: 10 }}>
              <div style={{ background: "#081525", border: "1px solid var(--wr-line)", borderRadius: 8, padding: 12 }}>
                <p className="wr-eyebrow" style={{ marginBottom: 6 }}>
                  Local planner helper commands
                </p>
                <div className="mono" style={{ fontSize: 12, color: "var(--wr-ice-cyan)", display: "grid", gap: 4 }}>
                  <code>{buildCliRedistributeCommand(activeAssignment?.id ?? "AS1")}</code>
                  <code style={{ color: "var(--wr-muted)" }}>{buildCliFreshnessCommand()}</code>
                </div>
              </div>

              <div>
                <label htmlFor="cli-proposal-json" className="wr-label">
                  Paste saved route plan JSON
                </label>
                <textarea
                  id="cli-proposal-json"
                  className="wr-textarea"
                  placeholder='{"assignmentId":"...","status":"READY","requestBody":{...},"captured":{...}}'
                  value={cliJsonInput}
                  onChange={(e) => { clearPreview(); setCliJsonInput(e.target.value); }}
                />
              </div>

              {parseError && (
                <div className="wr-banner wr-banner-error" role="alert">
                  <span>{parseError}</span>
                </div>
              )}

              <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
                <button type="button" className="wr-btn wr-btn-secondary" onClick={handleImportCliProposal}>
                  <Upload size={15} aria-hidden="true" />
                  Validate & Load Plan
                </button>
              </div>
            </div>
          </details>

          <div style={{ borderTop: "1px solid var(--wr-line)", paddingTop: 12 }}>
            <p className="wr-eyebrow" style={{ marginBottom: 8 }}>
              Sample Scenarios (Preview Only — Does Not Change Live Data)
            </p>
            <div style={{ display: "flex", flexWrap: "wrap", gap: 8 }}>
              <button type="button" className="wr-btn wr-btn-secondary" onClick={() => loadFixture("ready_20_30")}>
                Sample: Ready Split (A:20 / B:30)
              </button>
              <button type="button" className="wr-btn wr-btn-secondary" onClick={() => loadFixture("insufficient_capacity")}>
                Sample: Not Enough Space (20 short)
              </button>
              <button type="button" className="wr-btn wr-btn-secondary" onClick={() => loadFixture("limit_exceeded")}>
                Sample: Too Many Stops (&gt;30)
              </button>
              <button type="button" className="wr-btn wr-btn-secondary" onClick={() => loadFixture("removed_destination")}>
                Sample: Removed Stop (A→0, B→50)
              </button>
              <button
                type="button"
                className="wr-btn wr-btn-ghost"
                onClick={() => {
                  loadFixture("ready_20_30");
                  setFreshness(RVVK_STALE_FRESHNESS_FIXTURE);
                }}
              >
                Sample: Outdated Plan
              </button>
            </div>
          </div>
        </div>
      </section>

      {/* Proposal Review Surface */}
      {proposal && (
        <section
          className="wr-panel-elevated"
          aria-label="Redistribution proposal preview"
          style={{ display: "grid", gap: 16 }}
        >
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", flexWrap: "wrap", gap: 12 }}>
            <div>
              <p className="wr-eyebrow" style={{ color: "var(--wr-warm-amber)" }}>
                Preview — nothing changed yet · {envelope?.sourceLabel}
              </p>
              <h2 style={{ margin: "4px 0 0", fontSize: 20 }}>
                Proposal for Assignment <span className="mono">{proposal.assignmentId}</span>
              </h2>
            </div>

            <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
              <StatusBadge
                tone={
                  proposal.status === "READY"
                    ? "success"
                    : proposal.status === "INSUFFICIENT_CAPACITY" || proposal.status === "LIMIT_EXCEEDED"
                      ? "error"
                      : "warn"
                }
                label={
                  proposal.status === "READY"
                    ? "Ready to approve"
                    : proposal.status === "INSUFFICIENT_CAPACITY"
                      ? "Not enough space"
                      : proposal.status === "LIMIT_EXCEEDED"
                        ? "Too many stops"
                        : proposal.status
                }
              />
              {freshness && (
                <StatusBadge
                  tone={freshness.status === "FRESH" ? "success" : "warn"}
                  label={
                    freshness.status === "FRESH"
                      ? "Up to date"
                      : freshness.status === "STALE_SNAPSHOT"
                        ? "Outdated plan"
                        : "Invalid plan"
                  }
                />
              )}
            </div>
          </div>

          {/* Explicit Status Explanations */}
          {proposal.status === "INSUFFICIENT_CAPACITY" && (
            <div className="wr-banner wr-banner-error" role="alert">
              <div>
                <strong>Cannot approve — Not enough shelter capacity (short by {proposal.shortage} units)</strong>
                <p style={{ margin: "4px 0 0" }}>
                  Only {proposal.load - proposal.shortage} of {proposal.load} remaining units can
                  be placed. Approval is turned off so no items are ever dropped silently.
                </p>
              </div>
            </div>
          )}

          {proposal.status === "LIMIT_EXCEEDED" && (
            <div className="wr-banner wr-banner-error" role="alert">
              <div>
                <strong>Cannot approve — Too many delivery stops (limit is 30)</strong>
                <p style={{ margin: "4px 0 0" }}>
                  Shelters have enough room (shortage = {proposal.shortage}), but this plan touches
                  more than 30 stops in one update. Please resolve it manually; approval is turned off.
                </p>
              </div>
            </div>
          )}

          {proposal.status === "READY" && proposal.noop && (
            <div className="wr-banner wr-banner-info">
              <span>
                <strong>No-op plan:</strong> Current route already fits shelter targets. No backend
                write is necessary.
              </span>
            </div>
          )}

          {freshness?.status === "INVALID_PROPOSAL" && (
            <div role="alert" className="wr-banner wr-banner-warn">{freshness.reasons.join(" ")}</div>
          )}
          {freshness && freshness.status === "STALE_SNAPSHOT" && (
            <div className="wr-banner wr-banner-warn" role="alert">
              <div>
                <strong>Outdated plan — generate a fresh preview before approving</strong>
                <ul style={{ margin: "6px 0 0", paddingLeft: 18 }}>
                  {freshness.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              </div>
            </div>
          )}

          {freshness && freshness.advisory.length > 0 && (
            <div className="wr-banner wr-banner-warn">
              <div style={{ display: "flex", gap: 8 }}>
                <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                <div>
                  <strong>Removed-Destination Freshness Advisory:</strong>{" "}
                  {freshness.advisory.join(" ")}
                </div>
              </div>
            </div>
          )}

          {/* Before vs After Visual Route Branching (PDF Visual Reference 02) */}
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(280px, 1fr))", gap: 14 }}>
            <div className="wr-panel" style={{ background: "#081626" }}>
              <p className="wr-eyebrow">Current Committed Route</p>
              <h3 style={{ margin: "6px 0 10px", fontSize: 16 }}>
                Load {proposal.load} outstanding
              </h3>
              <svg
                viewBox="0 0 320 110"
                role="img"
                aria-label="Current committed route topology before redistribution"
                style={{ width: "100%", height: 105, marginBottom: 10, display: "block" }}
              >
                <circle cx="38" cy="55" r="11" fill="#FFAD55" />
                <text x="38" y="84" textAnchor="middle" fill="#9AAABD" fontSize="10">
                  IN TRANSIT
                </text>
                {[
                  ...proposal.stops
                    .filter((s) => s.previousOutstanding > 0)
                    .map((s) => ({ id: s.requestId, qty: s.previousOutstanding, removed: false })),
                  ...proposal.removed.map((r) => ({ id: r.requestId, qty: r.previousOutstanding, removed: true })),
                ]
                  .slice(0, 4)
                  .map((item, idx, arr) => {
                    const y = arr.length === 1 ? 55 : 22 + (idx * 66) / Math.max(1, arr.length - 1);
                    return (
                      <g key={`svg-prev-${item.id}`}>
                        <line
                          x1="49"
                          y1="55"
                          x2="215"
                          y2={y}
                          stroke={item.removed ? "#FFAD55" : "#69DDF5"}
                          strokeWidth="2.5"
                          strokeDasharray={item.removed ? "5 4" : undefined}
                        />
                        <circle
                          cx="224"
                          cy={y}
                          r="9"
                          fill="#142C46"
                          stroke={item.removed ? "#FFAD55" : "#69DDF5"}
                          strokeWidth="2"
                        />
                        <text x="240" y={y + 4} fill="#F1F5F9" fontSize="11" fontFamily="monospace">
                          {item.id} / {item.qty}
                        </text>
                      </g>
                    );
                  })}
              </svg>
              <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: "#cbd5e1", display: "grid", gap: 6 }}>
                {proposal.stops
                  .filter((s) => s.previousOutstanding > 0)
                  .map((s) => (
                    <li key={`prev-${s.requestId}`}>
                      <code className="mono">{s.requestId}</code>: {s.previousOutstanding} outstanding
                    </li>
                  ))}
                {proposal.removed.map((rem) => (
                  <li key={`rem-${rem.requestId}`} style={{ color: "#ffd099" }}>
                    <code className="mono">{rem.requestId}</code>: {rem.previousOutstanding} outstanding (to be removed · v{rem.version})
                  </li>
                ))}
              </ul>
            </div>

            <div className="wr-panel" style={{ background: "#081626", borderColor: "rgba(105, 221, 245, 0.4)" }}>
              <p className="wr-eyebrow" style={{ color: "var(--wr-ice-cyan)" }}>
                Proposed Route Preview
              </p>
              <h3 style={{ margin: "6px 0 10px", fontSize: 16 }}>
                {proposal.stops.length} stop(s) · Shortage {proposal.shortage}
              </h3>
              <svg
                viewBox="0 0 320 110"
                role="img"
                aria-label="Proposed route branching preview after redistribution"
                style={{ width: "100%", height: 105, marginBottom: 10, display: "block" }}
              >
                <circle cx="38" cy="55" r="11" fill="#FFAD55" />
                <text x="38" y="84" textAnchor="middle" fill="#69DDF5" fontSize="10">
                  SPLIT ({proposal.load - proposal.shortage})
                </text>
                {proposal.stops.slice(0, 4).map((stop, idx, arr) => {
                  const y = arr.length === 1 ? 55 : 22 + (idx * 66) / Math.max(1, arr.length - 1);
                  const stroke = stop.retained ? "#69DDF5" : "#FFAD55";
                  return (
                    <g key={`svg-next-${stop.requestId}`}>
                      <line x1="49" y1="55" x2="215" y2={y} stroke={stroke} strokeWidth="2.8" />
                      <circle cx="224" cy={y} r="9" fill="#142C46" stroke={stroke} strokeWidth="2.2" />
                      <text x="240" y={y + 4} fill="#F1F5F9" fontSize="11" fontFamily="monospace">
                        {stop.requestId} / {stop.quantity}
                      </text>
                    </g>
                  );
                })}
              </svg>
              <ul style={{ margin: 0, paddingLeft: 18, fontSize: 13, color: "#cbd5e1", display: "grid", gap: 6 }}>
                {proposal.stops.map((s) => (
                  <li key={`next-${s.requestId}`}>
                    <strong className="mono" style={{ color: "var(--wr-warm-amber)" }}>
                      {s.requestId}
                    </strong>
                    : <strong>{s.quantity}</strong> units{" "}
                    <span style={{ color: "var(--wr-muted)" }}>
                      ({s.retained ? "retained" : "new stop"} · v{s.expectedRequestVersion})
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </div>

          {/* Allocation Table & Explanations */}
          <div className="wr-table-wrap" tabIndex={0}>
            <table className="wr-table">
              <thead>
                <tr>
                  <th>Request</th>
                  <th>Prev Outstanding</th>
                  <th>Capacity</th>
                  <th>Proposed Qty</th>
                  <th>Expected Ver</th>
                  <th>Rationale</th>
                </tr>
              </thead>
              <tbody>
                {proposal.stops.map((stop) => (
                  <tr key={stop.requestId}>
                    <td className="mono" style={{ fontWeight: 600 }}>{stop.requestId}</td>
                    <td className="mono">{stop.previousOutstanding}</td>
                    <td className="mono">{stop.capacity}</td>
                    <td className="mono" style={{ fontWeight: 700, color: "var(--wr-warm-amber)" }}>
                      {stop.quantity}
                    </td>
                    <td className="mono">v{stop.expectedRequestVersion}</td>
                    <td style={{ fontSize: 12, color: "#cbd5e1" }}>{stop.rationale}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {proposal.reasons.length > 0 && (
            <div style={{ fontSize: 13, color: "#cbd5e1" }}>
              <strong>Planner explanation:</strong> {proposal.reasons.join(" · ")}
            </div>
          )}

          <div className="mono" style={{ fontSize: 11, color: "var(--wr-muted)", wordBreak: "break-all" }}>
            inputFingerprint: {proposal.inputFingerprint} · intentFingerprint:{" "}
            {proposal.intentFingerprint ?? "none"}
          </div>

          {/* Action Bar: Freshness Check & Explicit Coordinator Approval */}
          <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "center", borderTop: "1px solid var(--wr-line)", paddingTop: 14 }}>
            <button
              type="button"
              className="wr-btn wr-btn-secondary"
              disabled={checkingFreshness}
              onClick={() => void handleFreshnessCheck()}
            >
              <RefreshCw
                size={15}
                className={checkingFreshness ? "animate-spin" : undefined}
                aria-hidden="true"
              />
              {checkingFreshness ? "Checking freshness..." : "Verify Freshness Against Board"}
            </button>

            {proposal.status === "READY" && proposal.requestBody && !proposal.noop ? (
              <button
                type="button"
                className="wr-btn wr-btn-primary"
                disabled={!canApprove}
                onClick={() => void handleApproveAndCommit()}
              >
                <CheckCircle2 size={16} aria-hidden="true" />
                {submitting
                  ? "Committing approved route..."
                  : "Approve & Commit Reallocation"}
              </button>
            ) : (
              <span style={{ fontSize: 13, color: "var(--wr-muted)" }}>
                Approve button unavailable: proposal must be <code className="mono">READY</code>{" "}
                with zero shortage, a valid <code className="mono">requestBody</code>, and a{" "}
                <code className="mono">FRESH</code> snapshot.
              </span>
            )}
          </div>
        </section>
      )}
    </div>
  );
}
