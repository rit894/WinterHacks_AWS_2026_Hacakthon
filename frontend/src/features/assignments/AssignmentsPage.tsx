import { useState } from "react";
import {
  Ban,
  CheckCircle2,
  ClipboardCheck,
  Sparkles,
  Truck,
} from "lucide-react";
import { useBoard } from "../../hooks/useBoard.ts";
import { useSession } from "../../app/SessionContext.tsx";
import {
  getAssignmentOutstandingLoad,
  getRequestRemainingNeed,
  type Assignment,
  type Bundle,
  type ShelterRequest,
} from "../../contracts/api.ts";
import type { ClaimRecommendationResult } from "../../contracts/planner.ts";
import { RVVK_CLAIM_RECOMMENDATION_FIXTURE } from "../../contracts/devFixtures.ts";
import {
  buildCliRecommendClaimsCommand,
  parseClaimRecommendationJson,
} from "../../services/planner.ts";
import {
  BoardErrorPanel,
  LoadingPanel,
  MutationFeedbackBanner,
} from "../../components/feedback/FeedbackStates.tsx";
import { NeedsReviewBanner, StatusBadge } from "../../components/ui/StatusBadge.tsx";

export function AssignmentsPage() {
  const { role, session, runTrackedMutation, dataSourceMode } = useSession();
  const boardQuery = useBoard();

  const [selectedRequestByBundle, setSelectedRequestByBundle] = useState<Record<string, string>>({});
  const [busyActionId, setBusyActionId] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  const [claimRec, setClaimRec] = useState<{
    data: ClaimRecommendationResult;
    sourceLabel: string;
    isFixture: boolean;
  } | null>(null);
  const [cliJsonDraft, setCliJsonDraft] = useState("");
  const [cliError, setCliError] = useState<string | null>(null);

  if (boardQuery.isLoading) return <LoadingPanel />;
  if (boardQuery.isError || !boardQuery.data) {
    return <BoardErrorPanel error={boardQuery.error} onRetry={() => void boardQuery.refetch()} />;
  }

  const board = boardQuery.data;
  const availableBundles = board.bundles.filter((b) => b.status === "available");

  function eligibleRequestsForBundle(bundle: Bundle): readonly ShelterRequest[] {
    return board.requests.filter(
      (req) =>
        req.item === bundle.item && getRequestRemainingNeed(req) >= bundle.quantity,
    );
  }

  async function handleClaim(bundle: Bundle, request: ShelterRequest) {
    if (busyActionId) return;
    setError(null);
    setSuccessMessage(null);
    setBusyActionId(`claim:${bundle.id}`);
    try {
      const { data } = await runTrackedMutation<Assignment>({
        label: `Claim whole bundle ${bundle.id} for ${request.id}`,
        method: "POST",
        path: `/bundles/${encodeURIComponent(bundle.id)}/claim`,
        payload: {
          requestId: request.id,
          expectedBundleVersion: bundle.version,
          expectedRequestVersion: request.version,
        },
      });
      setSuccessMessage(
        `Claim succeeded: Assignment ${data.id} reserved (${bundle.quantity} ${bundle.item}s → ${request.id}, v${data.version}).`,
      );
    } catch (err) {
      setError(err);
    } finally {
      setBusyActionId(null);
    }
  }

  async function handlePickup(assignment: Assignment) {
    if (busyActionId || assignment.needsReview) return;
    setError(null);
    setSuccessMessage(null);
    setBusyActionId(`pickup:${assignment.id}`);
    try {
      const { data } = await runTrackedMutation<Assignment>({
        label: `Pick up assignment ${assignment.id}`,
        method: "POST",
        path: `/assignments/${encodeURIComponent(assignment.id)}/pickup`,
        payload: { expectedVersion: assignment.version },
      });
      setSuccessMessage(
        `Pickup confirmed: Assignment ${data.id} is now in_transit (v${data.version}).`,
      );
    } catch (err) {
      setError(err);
    } finally {
      setBusyActionId(null);
    }
  }

  async function handleCancel(assignment: Assignment) {
    if (busyActionId || assignment.status !== "reserved") return;
    setError(null);
    setSuccessMessage(null);
    setBusyActionId(`cancel:${assignment.id}`);
    try {
      const { data } = await runTrackedMutation<Assignment>({
        label: `Cancel reserved assignment ${assignment.id}`,
        method: "POST",
        path: `/assignments/${encodeURIComponent(assignment.id)}/cancel`,
        payload: { expectedVersion: assignment.version },
      });
      setSuccessMessage(
        `Assignment ${data.id} cancelled before pickup (v${data.version}). Bundle returned to available.`,
      );
    } catch (err) {
      setError(err);
    } finally {
      setBusyActionId(null);
    }
  }

  function handleImportClaimCli() {
    setClaimRec(null);
    setCliError(null);
    try {
      const parsed = parseClaimRecommendationJson(cliJsonDraft);
      setClaimRec({
        data: parsed,
        sourceLabel: "Imported RVVK CLI JSON (recommend-claims)",
        isFixture: false,
      });
    } catch (err) {
      setCliError(err instanceof Error ? err.message : "Invalid claim recommendation JSON.");
    }
  }

  return (
    <div style={{ display: "grid", gap: 20 }}>
      <div>
        <p className="wr-eyebrow">Volunteer & Dispatch Operations</p>
        <h1 style={{ margin: "6px 0 4px", fontSize: "clamp(24px, 3vw, 30px)" }}>
          Whole-Bundle Claims & Active Runs
        </h1>
        <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 14 }}>
          Backend DynamoDB transactions enforce single-winner atomic claims. Buttons disable while
          pending to prevent duplicate clicks; conflicts refresh automatically.
        </p>
      </div>

      <MutationFeedbackBanner
        error={error}
        successMessage={successMessage}
        onClear={() => {
          setError(null);
          setSuccessMessage(null);
        }}
      />

      {/* Volunteer Whole-Bundle Claiming */}
      {role === "volunteer" && (
        <section className="wr-panel" aria-label="Available whole bundles to claim">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 14 }}>
            <div>
              <p className="wr-eyebrow">Volunteer Operation · POST /bundles/&#123;id&#125;/claim</p>
              <h2 style={{ margin: "4px 0 0", fontSize: 18 }}>
                Available Whole Bundles ({availableBundles.length})
              </h2>
            </div>
            <button
              type="button"
              className="wr-btn wr-btn-secondary"
              onClick={() =>
                setClaimRec({
                  data: RVVK_CLAIM_RECOMMENDATION_FIXTURE,
                  sourceLabel: "DEVELOPMENT FIXTURE — RVVK recommend_claims_ready.json",
                  isFixture: true,
                })
              }
            >
              <Sparkles size={15} aria-hidden="true" />
              Preview RVVK Claim Fixture
            </button>
          </div>

          {availableBundles.length === 0 ? (
            <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 13 }}>
              No available whole bundles currently on the board.
            </p>
          ) : (
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(290px, 1fr))", gap: 14 }}>
              {availableBundles.map((bundle) => {
                const eligible = eligibleRequestsForBundle(bundle);
                const chosenId = selectedRequestByBundle[bundle.id] ?? eligible[0]?.id ?? "";
                const chosenRequest = eligible.find((r) => r.id === chosenId) ?? eligible[0];
                const isClaiming = busyActionId === `claim:${bundle.id}`;

                return (
                  <article
                    key={bundle.id}
                    className="wr-panel-elevated"
                    style={{ display: "grid", gap: 12 }}
                  >
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                      <strong className="mono" style={{ fontSize: 16 }}>
                        Bundle {bundle.id}
                      </strong>
                      <StatusBadge tone="info" label={`v${bundle.version} · available`} />
                    </div>

                    <div style={{ fontSize: 14 }}>
                      <strong className="mono">{bundle.quantity}</strong> {bundle.item}s at{" "}
                      <code className="mono">{bundle.pointId}</code>
                    </div>

                    {eligible.length === 0 ? (
                      <div className="wr-banner wr-banner-warn" style={{ padding: 10 }}>
                        No eligible request of item <strong>{bundle.item}</strong> has open need
                        &ge; {bundle.quantity}. Whole-bundle claims cannot be split.
                      </div>
                    ) : (
                      <>
                        <div>
                          <label htmlFor={`req-for-${bundle.id}`} className="wr-label">
                            Destination Request
                          </label>
                          <select
                            id={`req-for-${bundle.id}`}
                            className="wr-select"
                            value={chosenRequest?.id ?? ""}
                            onChange={(e) =>
                              setSelectedRequestByBundle((prev) => ({
                                ...prev,
                                [bundle.id]: e.target.value,
                              }))
                            }
                          >
                            {eligible.map((req) => (
                              <option key={req.id} value={req.id}>
                                {req.id} (Shelter {req.shelterId} · open {getRequestRemainingNeed(req)} · {req.urgency} · v{req.version})
                              </option>
                            ))}
                          </select>
                        </div>

                        <button
                          type="button"
                          className="wr-btn wr-btn-primary"
                          disabled={
                            !chosenRequest ||
                            Boolean(busyActionId) ||
                            dataSourceMode !== "live"
                          }
                          onClick={() => chosenRequest && void handleClaim(bundle, chosenRequest)}
                        >
                          <ClipboardCheck size={16} aria-hidden="true" />
                          {isClaiming ? "Claiming whole bundle..." : "Claim entire bundle"}
                        </button>
                      </>
                    )}
                  </article>
                );
              })}
            </div>
          )}

          {/* Optional RVVK recommend-claims CLI import */}
          <details style={{ marginTop: 16 }}>
            <summary style={{ cursor: "pointer", fontSize: 13, color: "var(--wr-ice-cyan)", fontWeight: 600 }}>
              Import RVVK recommend-claims CLI JSON (advisory preview)
            </summary>
            <div style={{ marginTop: 12, display: "grid", gap: 10 }}>
              <code className="mono" style={{ fontSize: 12, color: "var(--wr-muted)" }}>
                {buildCliRecommendClaimsCommand(session.localIdentity.subject)}
              </code>
              <textarea
                className="wr-textarea"
                placeholder='Paste JSON output from "python -B -m backend.algorithms.cli recommend-claims ..."'
                value={cliJsonDraft}
                onChange={(e) => setCliJsonDraft(e.target.value)}
              />
              {cliError && <p style={{ margin: 0, color: "var(--wr-error)", fontSize: 12 }}>{cliError}</p>}
              <div>
                <button type="button" className="wr-btn wr-btn-secondary" onClick={handleImportClaimCli}>
                  Validate & preview recommendation
                </button>
              </div>
            </div>
          </details>

          {claimRec && (
            <div
              className={`wr-banner ${claimRec.isFixture ? "wr-banner-warn" : "wr-banner-info"}`}
              style={{ marginTop: 14, flexDirection: "column" }}
            >
              <div>
                <strong>Preview — nothing changed yet</strong> · {claimRec.sourceLabel} · Status:{" "}
                <code className="mono">{claimRec.data.status}</code>
              </div>
              {claimRec.data.perBundle.map((entry) => (
                <div key={entry.bundleId} style={{ fontSize: 12 }}>
                  Bundle <code className="mono">{entry.bundleId}</code>:{" "}
                  {entry.candidates.map((c) => (
                    <span key={`${c.bundleId}-${c.requestId}`}>
                      Rank #{c.rank} → <code className="mono">{c.requestId}</code> ({c.rationale.join("; ")})
                    </span>
                  ))}
                </div>
              ))}
            </div>
          )}
        </section>
      )}

      {/* Active Assignments with Pickup & Cancel */}
      <section className="wr-panel" aria-label="Active assignments">
        <p className="wr-eyebrow">Authoritative Assignments</p>
        <h2 style={{ margin: "4px 0 14px", fontSize: 18 }}>
          Active Delivery Runs ({board.assignments.length})
        </h2>

        {board.assignments.length === 0 ? (
          <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 13 }}>
            No active assignments currently visible in this scope.
          </p>
        ) : (
          <div style={{ display: "grid", gap: 14 }}>
            {board.assignments.map((assignment) => {
              const outstanding = getAssignmentOutstandingLoad(assignment);
              const canPickup =
                role === "volunteer" &&
                assignment.status === "reserved" &&
                !assignment.needsReview &&
                dataSourceMode === "live";
              const canCancel =
                (role === "volunteer" || role === "coordinator") &&
                assignment.status === "reserved" &&
                dataSourceMode === "live";

              return (
                <article
                  key={assignment.id}
                  className="wr-panel-elevated"
                  style={{ display: "grid", gap: 12 }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                    <div>
                      <strong className="mono" style={{ fontSize: 16 }}>
                        {assignment.id}
                      </strong>{" "}
                      <span className="mono" style={{ color: "var(--wr-muted)", fontSize: 12 }}>
                        v{assignment.version}
                      </span>
                    </div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      <StatusBadge
                        tone={assignment.status === "in_transit" ? "info" : "neutral"}
                        label={assignment.status.replace("_", " ")}
                      />
                      {assignment.needsReview && (
                        <StatusBadge tone="warn" label="Route under review" />
                      )}
                    </div>
                  </div>

                  {assignment.needsReview && <NeedsReviewBanner assignmentId={assignment.id} />}

                  <div style={{ display: "flex", flexWrap: "wrap", gap: 18, fontSize: 13, color: "#cbd5e1" }}>
                    <span>
                      Bundle: <strong className="mono">{assignment.bundleId}</strong>
                    </span>
                    <span>
                      Volunteer: <strong className="mono">{assignment.volunteerId}</strong>
                    </span>
                    <span>
                      Outstanding Load: <strong className="mono">{outstanding}</strong>
                    </span>
                  </div>

                  <div className="wr-table-wrap">
                    <table className="wr-table">
                      <thead>
                        <tr>
                          <th>Stop Request</th>
                          <th>Allocated Quantity</th>
                          <th>Delivered</th>
                          <th>Remaining</th>
                        </tr>
                      </thead>
                      <tbody>
                        {assignment.stops.map((stop) => (
                          <tr key={stop.requestId}>
                            <td className="mono">{stop.requestId}</td>
                            <td className="mono">{stop.quantity}</td>
                            <td className="mono">{stop.delivered}</td>
                            <td className="mono">{Math.max(0, stop.quantity - stop.delivered)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>

                  <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                    {role === "volunteer" && assignment.status === "reserved" && (
                      <button
                        type="button"
                        className="wr-btn wr-btn-primary"
                        disabled={!canPickup || Boolean(busyActionId)}
                        onClick={() => void handlePickup(assignment)}
                        title={
                          assignment.needsReview
                            ? "Pickup is blocked while route is under review"
                            : "Mark assignment as picked up and in transit"
                        }
                      >
                        <Truck size={16} aria-hidden="true" />
                        {busyActionId === `pickup:${assignment.id}`
                          ? "Confirming pickup..."
                          : assignment.needsReview
                            ? "Pickup blocked (under review)"
                            : "Confirm pickup"}
                      </button>
                    )}

                    {(role === "volunteer" || role === "coordinator") &&
                      assignment.status === "reserved" && (
                        <button
                          type="button"
                          className="wr-btn wr-btn-danger"
                          disabled={!canCancel || Boolean(busyActionId)}
                          onClick={() => void handleCancel(assignment)}
                        >
                          <Ban size={15} aria-hidden="true" />
                          {busyActionId === `cancel:${assignment.id}`
                            ? "Cancelling..."
                            : "Cancel pre-pickup reservation"}
                        </button>
                      )}

                    {assignment.status === "in_transit" && !assignment.needsReview && (
                      <span style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13, color: "var(--wr-ice-cyan)" }}>
                        <CheckCircle2 size={15} aria-hidden="true" />
                        Committed route in transit — awaiting shelter receipt confirmation
                      </span>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
