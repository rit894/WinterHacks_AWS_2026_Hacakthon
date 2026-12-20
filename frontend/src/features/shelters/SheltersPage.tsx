import { useState, type FormEvent } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardCheck,
  HeartHandshake,
  PackageCheck,
} from "lucide-react";
import { useBoard } from "../../hooks/useBoard.ts";
import { useSession } from "../../app/SessionContext.tsx";
import {
  ITEM_KINDS,
  URGENCY_LEVELS,
  getOutstandingStopQuantity,
  getRequestRemainingNeed,
  isNonNegativeInteger,
  isPositiveInteger,
  type Assignment,
  type AssignmentStop,
  type ItemKind,
  type ReceiveResult,
  type ShelterRequest,
  type Urgency,
} from "../../contracts/api.ts";
import {
  BoardErrorPanel,
  LoadingPanel,
  MutationFeedbackBanner,
} from "../../components/feedback/FeedbackStates.tsx";
import { NeedsReviewBanner, StatusBadge } from "../../components/ui/StatusBadge.tsx";

export function SheltersPage() {
  const {
    role,
    session,
    identityKey,
    runTrackedMutation,
    receiptHistory,
    recordReceiptConfirmation,
    dataSourceMode,
  } = useSession();
  const boardQuery = useBoard();

  const [newItem, setNewItem] = useState<ItemKind>("jacket");
  const [newTargetRaw, setNewTargetRaw] = useState("20");
  const [newUrgency, setNewUrgency] = useState<Urgency>("high");

  const [targetEdits, setTargetEdits] = useState<Record<string, string>>({});
  const [receiptInputs, setReceiptInputs] = useState<Record<string, string>>({});
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  if (boardQuery.isLoading) return <LoadingPanel />;
  if (boardQuery.isError || !boardQuery.data) {
    return <BoardErrorPanel error={boardQuery.error} onRetry={() => void boardQuery.refetch()} />;
  }

  const board = boardQuery.data;
  const ownShelters = board.places.filter((p) => p.role === "shelter");
  const defaultShelterId = session.localIdentity.shelterIds[0] ?? ownShelters[0]?.id ?? "";
  const parsedNewTarget = Number(newTargetRaw);
  const validNewTarget = isPositiveInteger(parsedNewTarget);

  async function handleCreateRequest(e: FormEvent) {
    e.preventDefault();
    if (!defaultShelterId || !validNewTarget || busyKey) return;
    setError(null);
    setSuccessMessage(null);
    setBusyKey("create-request");
    try {
      const { data } = await runTrackedMutation<ShelterRequest>({
        label: `Create ${newItem} request for Shelter ${defaultShelterId}`,
        method: "POST",
        path: "/requests",
        payload: {
          shelterId: defaultShelterId,
          item: newItem,
          target: parsedNewTarget,
          urgency: newUrgency,
        },
      });
      setSuccessMessage(
        `Request ${data.id} created (target ${data.target} ${data.item}s, urgency ${data.urgency}, v${data.version}).`,
      );
    } catch (err) {
      setError(err);
    } finally {
      setBusyKey(null);
    }
  }

  async function handleUpdateTarget(req: ShelterRequest) {
    const raw = targetEdits[req.id] ?? String(req.target);
    const nextTarget = Number(raw);
    if (!isNonNegativeInteger(nextTarget) || nextTarget < req.delivered || busyKey) {
      return;
    }
    setError(null);
    setSuccessMessage(null);
    setBusyKey(`patch:${req.id}`);
    try {
      const { data } = await runTrackedMutation<ShelterRequest>({
        label: `Update ${req.id} target to ${nextTarget}`,
        method: "PATCH",
        path: `/requests/${encodeURIComponent(req.id)}`,
        payload: {
          target: nextTarget,
          expectedVersion: req.version,
        },
      });
      const triggeredReview = data.allocated + data.delivered > data.target;
      setSuccessMessage(
        triggeredReview
          ? `Request ${data.id} updated to target ${data.target} (v${data.version}). Active allocations now exceed target — backend flagged affected routes for coordinator review without removing in-transit stock.`
          : `Request ${data.id} target updated to ${data.target} (v${data.version}).`,
      );
    } catch (err) {
      setError(err);
    } finally {
      setBusyKey(null);
    }
  }

  async function handleConfirmReceipt(assignment: Assignment, stop: AssignmentStop) {
    const outstanding = getOutstandingStopQuantity(stop);
    const inputKey = `${assignment.id}:${stop.requestId}`;
    const raw = receiptInputs[inputKey] ?? String(outstanding);
    const qty = Number(raw);
    if (!isPositiveInteger(qty) || qty > outstanding || busyKey || assignment.needsReview) {
      return;
    }

    setError(null);
    setSuccessMessage(null);
    setBusyKey(`receive:${inputKey}`);
    const payload = {
      expectedVersion: assignment.version,
      requestId: stop.requestId,
      quantity: qty,
    };

    try {
      const { data, attempt } = await runTrackedMutation<ReceiveResult>({
        label: `Confirm receipt of ${qty} units for ${stop.requestId}`,
        method: "POST",
        path: `/assignments/${encodeURIComponent(assignment.id)}/receive`,
        payload,
      });

      recordReceiptConfirmation({
        receipt: data.receipt,
        idempotencyKey: attempt.idempotencyKey,
        identityId: identityKey,
        assignmentId: assignment.id,
        payload,
        confirmedAt: new Date().toISOString(),
      });

      setSuccessMessage(
        `Receipt ${data.receipt.id} confirmed (${data.receipt.quantity} units for ${data.receipt.requestId}). Confirmation preserved below even if the completed assignment leaves the active board.`,
      );
    } catch (err) {
      setError(err);
    } finally {
      setBusyKey(null);
    }
  }

  const incomingStops = board.assignments
    .filter((a) => a.status === "in_transit")
    .flatMap((assignment) =>
      assignment.stops
        .filter((stop) => getOutstandingStopQuantity(stop) > 0)
        .map((stop) => ({
          assignment,
          stop,
          request: board.requests.find((r) => r.id === stop.requestId),
        })),
    );

  return (
    <div style={{ display: "grid", gap: 20 }}>
      <div>
        <p className="wr-eyebrow">Shelter Demand & Receipts</p>
        <h1 style={{ margin: "6px 0 4px", fontSize: "clamp(24px, 3vw, 30px)" }}>
          {role === "shelter_manager"
            ? `Shelter Manager Workspace (${defaultShelterId || "Scoped"})`
            : "Shelter Demand Monitoring"}
        </h1>
        <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 14 }}>
          Targets may be reduced down to the delivered floor (including 0 when delivered is 0).
          Reducing target below allocated stock triggers coordinator review — stock never vanishes.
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

      {/* Shelter Manager: Create New Request (POST /requests) */}
      {role === "shelter_manager" && (
        <section className="wr-panel" aria-label="Create shelter request">
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
            <HeartHandshake size={20} style={{ color: "var(--wr-warm-amber)" }} aria-hidden="true" />
            <div>
              <p className="wr-eyebrow">Shelter Manager · POST /requests</p>
              <h2 style={{ margin: "2px 0 0", fontSize: 18 }}>Create Supply Request</h2>
            </div>
          </div>

          <form
            onSubmit={(e) => void handleCreateRequest(e)}
            style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(170px, 1fr))", gap: 14, alignItems: "end" }}
          >
            <div>
              <label htmlFor="req-shelter" className="wr-label">
                Shelter ID
              </label>
              <input
                id="req-shelter"
                className="wr-input mono"
                value={defaultShelterId}
                readOnly
              />
            </div>
            <div>
              <label htmlFor="req-item" className="wr-label">
                Item
              </label>
              <select
                id="req-item"
                className="wr-select"
                value={newItem}
                onChange={(e) => setNewItem(e.target.value as ItemKind)}
              >
                {ITEM_KINDS.map((k) => (
                  <option key={k} value={k}>
                    {k === "blanket" ? "Blanket" : "Jacket"}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="req-target" className="wr-label">
                Target (&ge; 1 on creation)
              </label>
              <input
                id="req-target"
                type="number"
                min={1}
                step={1}
                className="wr-input mono"
                value={newTargetRaw}
                onChange={(e) => setNewTargetRaw(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="req-urgency" className="wr-label">
                Urgency
              </label>
              <select
                id="req-urgency"
                className="wr-select"
                value={newUrgency}
                onChange={(e) => setNewUrgency(e.target.value as Urgency)}
              >
                {URGENCY_LEVELS.map((u) => (
                  <option key={u} value={u}>
                    {u}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <button
                type="submit"
                className="wr-btn wr-btn-primary"
                disabled={Boolean(busyKey) || !validNewTarget || !defaultShelterId || dataSourceMode !== "live"}
                style={{ width: "100%" }}
              >
                {busyKey === "create-request" ? "Creating..." : "Create Request"}
              </button>
            </div>
          </form>
        </section>
      )}

      {/* Shelter Requests & Need Updates (PATCH /requests/{id}) */}
      <section className="wr-panel" aria-label="Shelter requests">
        <p className="wr-eyebrow">Requests & Target Updates</p>
        <h2 style={{ margin: "4px 0 14px", fontSize: 18 }}>
          Shelter Requests ({board.requests.length})
        </h2>

        {board.requests.length === 0 ? (
          <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 13 }}>
            No shelter requests returned in this scope.
          </p>
        ) : (
          <div style={{ display: "grid", gap: 14 }}>
            {board.requests.map((req) => {
              const draft = targetEdits[req.id] ?? String(req.target);
              const draftNum = Number(draft);
              const belowDelivered = !isNonNegativeInteger(draftNum) || draftNum < req.delivered;
              const willOverAllocate =
                !belowDelivered && draftNum < req.allocated + req.delivered;
              const isOverAllocated = req.allocated + req.delivered > req.target;

              return (
                <article key={req.id} className="wr-panel-elevated" style={{ display: "grid", gap: 12 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 10 }}>
                    <div>
                      <strong className="mono" style={{ fontSize: 16 }}>
                        {req.id}
                      </strong>{" "}
                      <span className="mono" style={{ fontSize: 12, color: "var(--wr-muted)" }}>
                        Shelter {req.shelterId} · {req.item} · v{req.version}
                      </span>
                    </div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                      <StatusBadge
                        tone={req.urgency === "critical" ? "error" : req.urgency === "high" ? "warn" : "neutral"}
                        label={`Urgency: ${req.urgency}`}
                      />
                      {isOverAllocated && (
                        <StatusBadge
                          tone="warn"
                          label={`Over-allocated (+${req.allocated + req.delivered - req.target})`}
                        />
                      )}
                    </div>
                  </div>

                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(120px, 1fr))", gap: 10 }}>
                    <div>
                      <span className="wr-eyebrow">Target</span>
                      <div className="mono" style={{ fontSize: 22, fontWeight: 700 }}>{req.target}</div>
                    </div>
                    <div>
                      <span className="wr-eyebrow">Allocated</span>
                      <div className="mono" style={{ fontSize: 22, fontWeight: 700, color: "var(--wr-warm-amber)" }}>{req.allocated}</div>
                    </div>
                    <div>
                      <span className="wr-eyebrow">Delivered</span>
                      <div className="mono" style={{ fontSize: 22, fontWeight: 700, color: "var(--wr-success)" }}>{req.delivered}</div>
                    </div>
                    <div>
                      <span className="wr-eyebrow">Open Need</span>
                      <div className="mono" style={{ fontSize: 22, fontWeight: 700, color: "var(--wr-ice-cyan)" }}>{getRequestRemainingNeed(req)}</div>
                    </div>
                  </div>

                  {role === "shelter_manager" && (
                    <div style={{ display: "grid", gap: 8, borderTop: "1px solid var(--wr-line)", paddingTop: 12 }}>
                      <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "flex-end" }}>
                        <div style={{ width: 180 }}>
                          <label htmlFor={`target-${req.id}`} className="wr-label">
                            New Target (min {req.delivered})
                          </label>
                          <input
                            id={`target-${req.id}`}
                            type="number"
                            min={req.delivered}
                            step={1}
                            className="wr-input mono"
                            value={draft}
                            onChange={(e) =>
                              setTargetEdits((prev) => ({ ...prev, [req.id]: e.target.value }))
                            }
                          />
                        </div>
                        <button
                          type="button"
                          className="wr-btn wr-btn-secondary"
                          disabled={
                            belowDelivered ||
                            draftNum === req.target ||
                            Boolean(busyKey) ||
                            dataSourceMode !== "live"
                          }
                          onClick={() => void handleUpdateTarget(req)}
                        >
                          {busyKey === `patch:${req.id}` ? "Updating..." : "Update Need (PATCH)"}
                        </button>
                      </div>

                      {belowDelivered && (
                        <p style={{ margin: 0, fontSize: 12, color: "var(--wr-error)" }}>
                          Target cannot drop below delivered floor ({req.delivered}).
                        </p>
                      )}
                      {willOverAllocate && (
                        <p style={{ margin: 0, fontSize: 12, color: "#ffd099", display: "flex", alignItems: "center", gap: 6 }}>
                          <AlertTriangle size={14} aria-hidden="true" />
                          Reducing target below allocated+delivered ({req.allocated + req.delivered})
                          keeps stock intact and marks active assignments for coordinator review.
                        </p>
                      )}
                    </div>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>

      {/* Incoming Deliveries & Receipt Confirmation (POST /assignments/{id}/receive) */}
      {role === "shelter_manager" && (
        <section className="wr-panel" aria-label="Incoming deliveries and receipt confirmation">
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
            <PackageCheck size={20} style={{ color: "var(--wr-success)" }} aria-hidden="true" />
            <div>
              <p className="wr-eyebrow">Shelter Manager · POST /assignments/&#123;id&#125;/receive</p>
              <h2 style={{ margin: "2px 0 0", fontSize: 18 }}>
                Incoming Deliveries ({incomingStops.length})
              </h2>
            </div>
          </div>

          {incomingStops.length === 0 ? (
            <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 13 }}>
              No in-transit stops awaiting receipt for your shelter(s).
            </p>
          ) : (
            <div style={{ display: "grid", gap: 14 }}>
              {incomingStops.map(({ assignment, stop, request }) => {
                const outstanding = getOutstandingStopQuantity(stop);
                const inputKey = `${assignment.id}:${stop.requestId}`;
                const draft = receiptInputs[inputKey] ?? String(outstanding);
                const qty = Number(draft);
                const invalidQty = !isPositiveInteger(qty) || qty > outstanding;

                return (
                  <article key={inputKey} className="wr-panel-elevated" style={{ display: "grid", gap: 12 }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8 }}>
                      <div>
                        <strong className="mono">{assignment.id}</strong> · Stop{" "}
                        <strong className="mono">{stop.requestId}</strong>
                      </div>
                      <StatusBadge
                        tone={assignment.needsReview ? "warn" : "info"}
                        label={assignment.needsReview ? "Route under review" : `Outstanding: ${outstanding}`}
                      />
                    </div>

                    {assignment.needsReview && <NeedsReviewBanner assignmentId={assignment.id} />}

                    <div style={{ fontSize: 13, color: "#cbd5e1" }}>
                      Item: <strong style={{ textTransform: "capitalize" }}>{request?.item ?? "relief item"}</strong> ·
                      Volunteer: <code className="mono">{assignment.volunteerId}</code> ·
                      Delivered so far: <strong className="mono">{stop.delivered} / {stop.quantity}</strong> ·
                      Version <code className="mono">v{assignment.version}</code>
                    </div>

                    <div style={{ display: "flex", flexWrap: "wrap", gap: 10, alignItems: "flex-end" }}>
                      <div style={{ width: 200 }}>
                        <label htmlFor={`recv-${inputKey}`} className="wr-label">
                          Received Quantity (1–{outstanding})
                        </label>
                        <input
                          id={`recv-${inputKey}`}
                          type="number"
                          min={1}
                          max={outstanding}
                          step={1}
                          className="wr-input mono"
                          value={draft}
                          disabled={assignment.needsReview}
                          onChange={(e) =>
                            setReceiptInputs((prev) => ({ ...prev, [inputKey]: e.target.value }))
                          }
                        />
                      </div>
                      <button
                        type="button"
                        className="wr-btn wr-btn-primary"
                        disabled={
                          assignment.needsReview ||
                          invalidQty ||
                          Boolean(busyKey) ||
                          dataSourceMode !== "live"
                        }
                        onClick={() => void handleConfirmReceipt(assignment, stop)}
                      >
                        <ClipboardCheck size={16} aria-hidden="true" />
                        {busyKey === `receive:${inputKey}`
                          ? "Confirming receipt..."
                          : assignment.needsReview
                            ? "Receipt blocked (under review)"
                            : qty < outstanding
                              ? `Confirm partial receipt (${qty})`
                              : `Confirm full receipt (${qty})`}
                      </button>
                    </div>

                    {invalidQty && (
                      <p style={{ margin: 0, fontSize: 12, color: "var(--wr-error)" }}>
                        Received quantity must be a whole integer between 1 and {outstanding} (cannot exceed outstanding).
                      </p>
                    )}
                  </article>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* Persistent Confirmed Receipt Log */}
      <section className="wr-panel" aria-label="Confirmed delivery receipts">
        <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
          <CheckCircle2 size={18} style={{ color: "var(--wr-success)" }} aria-hidden="true" />
          <div>
            <p className="wr-eyebrow">Preserved Session Evidence</p>
            <h2 style={{ margin: "2px 0 0", fontSize: 18 }}>
              Confirmed Receipts ({receiptHistory.length})
            </h2>
          </div>
        </div>

        {receiptHistory.length === 0 ? (
          <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 13 }}>
            Confirmed receipts appear here and stay visible even after a completed assignment
            disappears from the active <code className="mono">/board</code>.
          </p>
        ) : (
          <div className="wr-table-wrap">
            <table className="wr-table">
              <thead>
                <tr>
                  <th>Receipt ID</th>
                  <th>Assignment</th>
                  <th>Request</th>
                  <th>Quantity</th>
                  <th>Received By</th>
                  <th>Idempotency-Key</th>
                  <th>Replays</th>
                </tr>
              </thead>
              <tbody>
                {receiptHistory.map((entry) => (
                  <tr key={entry.receipt.id}>
                    <td className="mono" style={{ fontWeight: 600, color: "var(--wr-success)" }}>
                      {entry.receipt.id}
                    </td>
                    <td className="mono">{entry.receipt.assignmentId}</td>
                    <td className="mono">{entry.receipt.requestId}</td>
                    <td className="mono">{entry.receipt.quantity}</td>
                    <td className="mono">{entry.receipt.receivedBy}</td>
                    <td className="mono" style={{ fontSize: 11 }}>{entry.idempotencyKey}</td>
                    <td className="mono">{entry.replayCount}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
