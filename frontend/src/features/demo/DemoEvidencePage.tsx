import { useState } from "react";
import {
  CheckCircle2,
  Cpu,
  FlaskConical,
  Play,
  RotateCcw,
  ShieldCheck,
  Zap,
} from "lucide-react";
import { useBoard } from "../../hooks/useBoard.ts";
import { useSession } from "../../app/SessionContext.tsx";
import {
  executeIdempotentMutation,
  runSimultaneousClaimRace,
  type ClaimRaceParticipantResult,
} from "../../services/api.ts";
import { getDemoIdentity, type AuthSession } from "../../services/auth.ts";
import { createIdempotencyKey } from "../../services/idempotency.ts";
import type { ReceiveResult } from "../../contracts/api.ts";
import { BoardErrorPanel, LoadingPanel } from "../../components/feedback/FeedbackStates.tsx";
import { StatusBadge } from "../../components/ui/StatusBadge.tsx";

const EXPECTED_CONSERVATION_STAGES = [
  { stage: "1. Donation Registration", available: 50, reserved: 0, inTransit: 0, delivered: 0 },
  { stage: "2. Atomic Claim (Winner)", available: 0, reserved: 50, inTransit: 0, delivered: 0 },
  { stage: "3. Volunteer Pickup", available: 0, reserved: 0, inTransit: 50, delivered: 0 },
  { stage: "4. Demand Drop & Reallocation (A:20 / B:30)", available: 0, reserved: 0, inTransit: 50, delivered: 0 },
  { stage: "5. Shelter A Receipt (20)", available: 0, reserved: 0, inTransit: 30, delivered: 20 },
  { stage: "6. Shelter B Receipt (30)", available: 0, reserved: 0, inTransit: 0, delivered: 50 },
] as const;

export function DemoEvidencePage() {
  const { session, dataSourceMode, receiptHistory, incrementReceiptReplay, attempts } = useSession();
  const boardQuery = useBoard();

  const [raceBundleId, setRaceBundleId] = useState("");
  const [raceRequestId, setRaceRequestId] = useState("");
  const [racing, setRacing] = useState(false);
  const [raceResults, setRaceResults] = useState<
    [ClaimRaceParticipantResult, ClaimRaceParticipantResult] | null
  >(null);

  const [replayStatus, setReplayStatus] = useState<string | null>(null);
  const [replayingId, setReplayingId] = useState<string | null>(null);

  if (boardQuery.isLoading) return <LoadingPanel />;
  if (boardQuery.isError || !boardQuery.data) {
    return <BoardErrorPanel error={boardQuery.error} onRetry={() => void boardQuery.refetch()} />;
  }

  const board = boardQuery.data;
  const availableBundles = board.bundles.filter((b) => b.status === "available");
  const selectedBundle =
    availableBundles.find((b) => b.id === raceBundleId) ?? availableBundles[0] ?? null;
  const compatibleRequests = selectedBundle
    ? board.requests.filter(
        (r) =>
          r.item === selectedBundle.item &&
          r.target - r.delivered - r.allocated >= selectedBundle.quantity,
      )
    : [];
  const selectedRequest =
    compatibleRequests.find((r) => r.id === raceRequestId) ?? compatibleRequests[0] ?? null;

  async function handleRunClaimRace() {
    if (!selectedBundle || !selectedRequest || racing || session.mode !== "local") return;
    setRacing(true);
    setRaceResults(null);
    const sessionA: AuthSession = {
      ...session,
      localIdentity: getDemoIdentity("demo-volunteer-1"),
    };
    const sessionB: AuthSession = {
      ...session,
      localIdentity: getDemoIdentity("demo-volunteer-2"),
    };
    try {
      const results = await runSimultaneousClaimRace({
        sessionA,
        sessionB,
        bundleId: selectedBundle.id,
        payload: {
          requestId: selectedRequest.id,
          expectedBundleVersion: selectedBundle.version,
          expectedRequestVersion: selectedRequest.version,
        },
        keyA: createIdempotencyKey("race-v1"),
        keyB: createIdempotencyKey("race-v2"),
      });
      setRaceResults(results);
      await boardQuery.refetch();
    } finally {
      setRacing(false);
    }
  }

  async function handleReplayReceipt(receiptId: string) {
    const entry = receiptHistory.find((r) => r.receipt.id === receiptId);
    if (!entry || replayingId) return;
    setReplayingId(receiptId);
    setReplayStatus(null);
    try {
      const replaySession: AuthSession =
        session.mode === "local"
          ? {
              ...session,
              localIdentity: getDemoIdentity(
                entry.identityId as
                  | "demo-coordinator"
                  | "demo-volunteer-1"
                  | "demo-volunteer-2"
                  | "demo-manager-a"
                  | "demo-manager-b",
              ),
            }
          : session;

      const replayed = await executeIdempotentMutation<ReceiveResult>({
        session: replaySession,
        method: "POST",
        path: `/assignments/${encodeURIComponent(entry.assignmentId)}/receive`,
        payload: entry.payload,
        idempotencyKey: entry.idempotencyKey,
      });

      incrementReceiptReplay(entry.receipt.id);
      const sameReceipt = replayed.receipt.id === entry.receipt.id;
      setReplayStatus(
        sameReceipt
          ? `Idempotent replay verified: backend returned the exact original receipt ${replayed.receipt.id} (quantity ${replayed.receipt.quantity}) with zero duplication.`
          : `Unexpected receipt ID returned: ${replayed.receipt.id}`,
      );
      await boardQuery.refetch();
    } catch (err) {
      setReplayStatus(
        `Replay failed: ${err instanceof Error ? err.message : "unknown error"}`,
      );
    } finally {
      setReplayingId(null);
    }
  }

  const blanketInv = board.inventory.find((i) => i.item === "blanket");

  return (
    <div style={{ display: "grid", gap: 20 }}>
      <div>
        <p className="wr-eyebrow">AWS Hard-Part Verification</p>
        <h1 style={{ margin: "6px 0 4px", fontSize: "clamp(24px, 3vw, 30px)" }}>
          Demo Evidence & Architecture Console
        </h1>
        <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 14 }}>
          Live verification tools for simultaneous atomic claims, inventory conservation, idempotent
          receipt replay, and honest cloud vs local architecture boundaries.
        </p>
      </div>

      {/* Demo A: Simultaneous Volunteer Claim Race */}
      <section className="wr-panel" aria-label="Simultaneous volunteer claim race">
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
          <Zap size={18} style={{ color: "var(--wr-warm-amber)" }} aria-hidden="true" />
          <div>
            <p className="wr-eyebrow">Demo A · Concurrent Claim Mutual Exclusion</p>
            <h2 style={{ margin: "2px 0 0", fontSize: 18 }}>
              Simultaneous Volunteer Claim Runner (demo-volunteer-1 vs demo-volunteer-2)
            </h2>
          </div>
        </div>

        <p style={{ margin: "0 0 14px", fontSize: 13, color: "#cbd5e1" }}>
          Dispatches two parallel <code className="mono">POST /bundles/&#123;id&#125;/claim</code>{" "}
          requests with distinct volunteers and distinct <code className="mono">Idempotency-Key</code>{" "}
          headers against the real backend. Displays observed HTTP responses (expected: one{" "}
          <code className="mono">200</code> winner and one <code className="mono">409</code> conflict)
          — never predetermined animations.
        </p>

        {availableBundles.length === 0 ? (
          <div className="wr-banner wr-banner-info">
            <span>
              No available bundle currently on the board. Register a bundle as Coordinator (or
              restart <code className="mono">.\scripts\run_local.ps1</code> for fresh seed{" "}
              <code className="mono">B1</code>) to run a live race.
            </span>
          </div>
        ) : (
          <div style={{ display: "flex", flexWrap: "wrap", gap: 12, alignItems: "flex-end" }}>
            <div style={{ minWidth: 200 }}>
              <label htmlFor="race-bundle" className="wr-label">
                Available Bundle
              </label>
              <select
                id="race-bundle"
                className="wr-select"
                value={selectedBundle?.id ?? ""}
                onChange={(e) => setRaceBundleId(e.target.value)}
              >
                {availableBundles.map((b) => (
                  <option key={b.id} value={b.id}>
                    {b.id} ({b.quantity} {b.item}s · v{b.version})
                  </option>
                ))}
              </select>
            </div>

            <div style={{ minWidth: 220 }}>
              <label htmlFor="race-request" className="wr-label">
                Target Request
              </label>
              <select
                id="race-request"
                className="wr-select"
                value={selectedRequest?.id ?? ""}
                onChange={(e) => setRaceRequestId(e.target.value)}
              >
                {compatibleRequests.length === 0 ? (
                  <option value="">No compatible request</option>
                ) : (
                  compatibleRequests.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.id} (v{r.version})
                    </option>
                  ))
                )}
              </select>
            </div>

            <button
              type="button"
              className="wr-btn wr-btn-primary"
              disabled={
                racing ||
                !selectedBundle ||
                !selectedRequest ||
                dataSourceMode !== "live" ||
                session.mode !== "local"
              }
              onClick={() => void handleRunClaimRace()}
            >
              <Play size={15} aria-hidden="true" />
              {racing ? "Running parallel claims..." : "Fire 2 Simultaneous Claims"}
            </button>
          </div>
        )}

        {raceResults && (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))", gap: 12, marginTop: 14 }}>
            {raceResults.map((res) => (
              <article
                key={res.idempotencyKey}
                className="wr-panel-elevated"
                style={{
                  borderColor: res.ok ? "rgba(53, 197, 139, 0.55)" : "rgba(255, 173, 85, 0.55)",
                }}
              >
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
                  <strong className="mono">{res.actor}</strong>
                  <StatusBadge
                    tone={res.ok ? "success" : res.status === 409 ? "warn" : "error"}
                    label={`HTTP ${res.status} (${res.durationMs}ms)`}
                  />
                </div>
                <div className="mono" style={{ fontSize: 11, color: "var(--wr-muted)", marginBottom: 6 }}>
                  Key: {res.idempotencyKey}
                </div>
                {res.ok && res.assignment ? (
                  <p style={{ margin: 0, fontSize: 13, color: "#c9f7e4" }}>
                    Won claim → Assignment <strong>{res.assignment.id}</strong> (v{res.assignment.version})
                  </p>
                ) : (
                  <p style={{ margin: 0, fontSize: 13, color: "#ffe3c2" }}>
                    Rejected ({res.errorCode}): {res.errorMessage}
                  </p>
                )}
              </article>
            ))}
          </div>
        )}
      </section>

      {/* Demo C: Conservation Table + Idempotent Receipt Replay */}
      <section className="wr-panel" aria-label="Inventory conservation and receipt replay">
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
          <FlaskConical size={18} style={{ color: "var(--wr-ice-cyan)" }} aria-hidden="true" />
          <div>
            <p className="wr-eyebrow">Demo C · Conservation & Idempotent Receipt Replay</p>
            <h2 style={{ margin: "2px 0 0", fontSize: 18 }}>
              Scripted 50-Blanket Fixture Expectations vs Observed Board
            </h2>
          </div>
        </div>

        {blanketInv && (
          <div className="wr-banner wr-banner-info" style={{ marginBottom: 14 }}>
            <span>
              <strong>Currently observed blanket inventory ({dataSourceMode}):</strong> Available{" "}
              <code className="mono">{blanketInv.available}</code> · Reserved{" "}
              <code className="mono">{blanketInv.reserved}</code> · In Transit{" "}
              <code className="mono">{blanketInv.inTransit}</code> · Delivered{" "}
              <code className="mono">{blanketInv.delivered}</code> · Conserved Sum{" "}
              <strong className="mono">
                {blanketInv.available +
                  blanketInv.reserved +
                  blanketInv.inTransit +
                  blanketInv.delivered}
              </strong>
            </span>
          </div>
        )}

        <div className="wr-table-wrap">
          <table className="wr-table">
            <thead>
              <tr>
                <th>Reference Scripted Stage (Illustrative Fixture)</th>
                <th>Available</th>
                <th>Reserved</th>
                <th>In Transit</th>
                <th>Delivered</th>
                <th>Sum</th>
              </tr>
            </thead>
            <tbody>
              {EXPECTED_CONSERVATION_STAGES.map((row) => (
                <tr key={row.stage}>
                  <td>{row.stage}</td>
                  <td className="mono">{row.available}</td>
                  <td className="mono">{row.reserved}</td>
                  <td className="mono">{row.inTransit}</td>
                  <td className="mono">{row.delivered}</td>
                  <td className="mono" style={{ color: "var(--wr-success)", fontWeight: 700 }}>
                    {row.available + row.reserved + row.inTransit + row.delivered}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {/* Receipt Replay Control */}
        <div style={{ marginTop: 16, borderTop: "1px solid var(--wr-line)", paddingTop: 14 }}>
          <h3 style={{ margin: "0 0 8px", fontSize: 15 }}>Idempotent Receipt Replay Verification</h3>
          {replayStatus && (
            <div className="wr-banner wr-banner-success" style={{ marginBottom: 10 }}>
              <span>{replayStatus}</span>
            </div>
          )}
          {receiptHistory.length === 0 ? (
            <p style={{ margin: 0, fontSize: 13, color: "var(--wr-muted)" }}>
              Confirm a delivery receipt in <strong>Shelters &amp; Receipts</strong> first, then
              replay the exact same <code className="mono">Idempotency-Key</code> here to prove
              DynamoDB does not double-count delivered blankets.
            </p>
          ) : (
            <div style={{ display: "grid", gap: 8 }}>
              {receiptHistory.map((entry) => (
                <div
                  key={entry.receipt.id}
                  className="wr-panel-elevated"
                  style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10, padding: 12 }}
                >
                  <div style={{ fontSize: 13 }}>
                    <strong className="mono">{entry.receipt.id}</strong> ({entry.receipt.quantity} →{" "}
                    <code className="mono">{entry.receipt.requestId}</code>) · Key{" "}
                    <code className="mono">{entry.idempotencyKey}</code> · Replays:{" "}
                    <strong className="mono">{entry.replayCount}</strong>
                  </div>
                  <button
                    type="button"
                    className="wr-btn wr-btn-secondary"
                    disabled={Boolean(replayingId) || dataSourceMode !== "live"}
                    onClick={() => void handleReplayReceipt(entry.receipt.id)}
                  >
                    <RotateCcw size={14} aria-hidden="true" />
                    {replayingId === entry.receipt.id ? "Replaying..." : "Replay exact key"}
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      {/* Demo D: Honest Intended AWS Architecture vs Local Verification */}
      <section className="wr-panel" aria-label="Intended AWS architecture and verification scope">
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
          <Cpu size={18} style={{ color: "var(--wr-ice-cyan)" }} aria-hidden="true" />
          <div>
            <p className="wr-eyebrow">Demo D · Architecture & Honest Deployment Scope</p>
            <h2 style={{ margin: "2px 0 0", fontSize: 18 }}>
              Intended AWS Stack vs Verified Local Harness
            </h2>
          </div>
        </div>

        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 10, marginBottom: 14 }}>
          {[
            { title: "1. Browser SPA", desc: "React + Vite + TypeScript (mnss). Lazy 3D landing + Mission Control." },
            { title: "2. API Gateway + Cognito", desc: "SAM HTTP API with CognitoJwt authorizer (1h access tokens, 3 groups)." },
            { title: "3. AWS Lambda (Python)", desc: "9-route handler, server-owned USER# verification, role/shelter RBAC." },
            { title: "4. DynamoDB Single Table", desc: "TransactWriteItems, optimistic versions, 7-day IDEMP# replay." },
            { title: "5. RVVK Planner CLI", desc: "Pure deterministic redistribution & freshness engine (advisory only)." },
          ].map((node) => (
            <div key={node.title} className="wr-panel-elevated" style={{ padding: 14 }}>
              <strong style={{ color: "var(--wr-ice-cyan)", fontSize: 13 }}>{node.title}</strong>
              <p style={{ margin: "6px 0 0", fontSize: 12, color: "#cbd5e1", lineHeight: 1.45 }}>
                {node.desc}
              </p>
            </div>
          ))}
        </div>

        <div className="wr-banner wr-banner-warn">
          <div style={{ display: "flex", gap: 10 }}>
            <ShieldCheck size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
            <div>
              <strong>Honest Verification Boundary:</strong> Local hackathon verification uses
              Rith&apos;s loopback HTTP adapter (<code className="mono">X-Demo-User</code>) and
              in-memory <strong>DynamoDB Local</strong>. Live AWS Cognito sign-in, live API
              Gateway JWT validation, IAM policies, cloud deployment, and hosted planner CLI
              execution are <strong>UNVERIFIED</strong> and not claimed as deployed AWS.
            </div>
          </div>
        </div>
      </section>

      {/* Recent Session Idempotent Mutation Audit Trail */}
      {attempts.length > 0 && (
        <section className="wr-panel" aria-label="Session mutation log">
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
            <CheckCircle2 size={16} style={{ color: "var(--wr-success)" }} aria-hidden="true" />
            <h2 style={{ margin: 0, fontSize: 16 }}>Recent Idempotent Mutation Attempts ({attempts.length})</h2>
          </div>
          <div className="wr-table-wrap">
            <table className="wr-table">
              <thead>
                <tr>
                  <th>Action</th>
                  <th>Identity</th>
                  <th>Endpoint</th>
                  <th>Idempotency-Key</th>
                  <th>Outcome</th>
                </tr>
              </thead>
              <tbody>
                {attempts.slice(0, 10).map((a) => (
                  <tr key={a.id}>
                    <td>{a.label}</td>
                    <td className="mono">{a.identityId}</td>
                    <td className="mono">{a.method} {a.path}</td>
                    <td className="mono" style={{ fontSize: 11 }}>{a.idempotencyKey}</td>
                    <td>
                      <StatusBadge
                        tone={
                          a.outcome === "succeeded"
                            ? "success"
                            : a.outcome === "uncertain"
                              ? "warn"
                              : a.outcome === "failed"
                                ? "error"
                                : "info"
                        }
                        label={`${a.outcome}${a.lastStatus ? ` (${a.lastStatus})` : ""}`}
                      />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
