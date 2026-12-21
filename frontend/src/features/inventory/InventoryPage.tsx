import { useState, type FormEvent } from "react";
import { Boxes, PlusCircle } from "lucide-react";
import { useBoard } from "../../hooks/useBoard.ts";
import { useSession } from "../../app/useSession.ts";
import {
  ITEM_KINDS,
  isPositiveInteger,
  type Bundle,
  type ItemKind,
} from "../../contracts/api.ts";
import {
  BoardErrorPanel,
  LoadingPanel,
  MutationFeedbackBanner,
} from "../../components/feedback/FeedbackStates.tsx";
import { StatusBadge } from "../../components/ui/StatusBadge.tsx";

export function InventoryPage() {
  const { role, runTrackedMutation, dataSourceMode } = useSession();
  const boardQuery = useBoard();

  const [pointId, setPointId] = useState("");
  const [item, setItem] = useState<ItemKind>("blanket");
  const [quantityRaw, setQuantityRaw] = useState("25");
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);

  if (boardQuery.isLoading) return <LoadingPanel />;
  if (boardQuery.isError || !boardQuery.data) {
    return <BoardErrorPanel error={boardQuery.error} onRetry={() => void boardQuery.refetch()} />;
  }

  const board = boardQuery.data;
  const collectionPoints = board.places.filter((p) => p.role === "collection");
  const resolvedPointId = pointId || collectionPoints[0]?.id || "";
  const parsedQty = Number(quantityRaw);
  const validQty = isPositiveInteger(parsedQty);

  async function handleRegisterDonation(e: FormEvent) {
    e.preventDefault();
    if (!resolvedPointId || !validQty || pending) return;
    setError(null);
    setSuccessMessage(null);
    setPending(true);
    try {
      const { data } = await runTrackedMutation<Bundle>({
        label: `Register ${parsedQty} ${item}(s) at ${resolvedPointId}`,
        method: "POST",
        path: "/bundles",
        payload: {
          pointId: resolvedPointId,
          item,
          quantity: parsedQty,
        },
      });
      setSuccessMessage(
        `Bundle ${data.id} registered (${data.quantity} ${data.item}s at ${data.pointId}, v${data.version}).`,
      );
      setQuantityRaw("25");
    } catch (err) {
      setError(err);
    } finally {
      setPending(false);
    }
  }

  return (
    <div style={{ display: "grid", gap: 20 }}>
      <div>
        <p className="wr-eyebrow">Inventory & Donations</p>
        <h1 style={{ margin: "6px 0 4px", fontSize: "clamp(24px, 3vw, 30px)" }}>
          Traceable Supply Bundles
        </h1>
        <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 14 }}>
          Separate blanket and jacket conservation totals. Bundles are immutable donations — no
          invented client-side edits or deletes.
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

      {/* Per-Item Inventory Table */}
      <section className="wr-panel" aria-label="Item conservation table">
        <p className="wr-eyebrow">Authoritative Conservation by Item</p>
        <h2 style={{ margin: "4px 0 12px", fontSize: 18 }}>Inventory Totals</h2>
        <div className="wr-table-wrap" tabIndex={0}>
          <table className="wr-table">
            <thead>
              <tr>
                <th>Item</th>
                <th>Available</th>
                <th>Reserved</th>
                <th>In Transit</th>
                <th>Delivered</th>
                <th>Total Conserved</th>
              </tr>
            </thead>
            <tbody>
              {board.inventory.map((row) => (
                <tr key={row.item}>
                  <td style={{ textTransform: "capitalize", fontWeight: 600 }}>{row.item}</td>
                  <td className="mono">{row.available}</td>
                  <td className="mono">{row.reserved}</td>
                  <td className="mono">{row.inTransit}</td>
                  <td className="mono">{row.delivered}</td>
                  <td className="mono" style={{ fontWeight: 700, color: "var(--wr-ice-cyan)" }}>
                    {row.available + row.reserved + row.inTransit + row.delivered}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Coordinator Donation Registration (POST /bundles) */}
      {role === "coordinator" ? (
        <section className="wr-panel" aria-label="Register donation bundle">
          <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 14 }}>
            <PlusCircle size={20} style={{ color: "var(--wr-warm-amber)" }} aria-hidden="true" />
            <div>
              <p className="wr-eyebrow">Coordinator Operation · POST /bundles</p>
              <h2 style={{ margin: "2px 0 0", fontSize: 18 }}>Register Donation Bundle</h2>
            </div>
          </div>

          <form
            onSubmit={(e) => void handleRegisterDonation(e)}
            style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: 14, alignItems: "end" }}
          >
            <div>
              <label htmlFor="bundle-point" className="wr-label">
                Collection Point
              </label>
              <select
                id="bundle-point"
                className="wr-select"
                value={resolvedPointId}
                onChange={(e) => setPointId(e.target.value)}
                required
              >
                {collectionPoints.length === 0 ? (
                  <option value="">No collection points returned</option>
                ) : (
                  collectionPoints.map((pt) => (
                    <option key={pt.id} value={pt.id}>
                      {pt.id} — {pt.name}
                    </option>
                  ))
                )}
              </select>
            </div>

            <div>
              <label htmlFor="bundle-item" className="wr-label">
                Item Type
              </label>
              <select
                id="bundle-item"
                className="wr-select"
                value={item}
                onChange={(e) => setItem(e.target.value as ItemKind)}
              >
                {ITEM_KINDS.map((kind) => (
                  <option key={kind} value={kind}>
                    {kind === "blanket" ? "Blanket" : "Jacket"}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="bundle-qty" className="wr-label">
                Whole-Bundle Quantity (integer &ge; 1)
              </label>
              <input
                id="bundle-qty"
                type="number"
                min={1}
                step={1}
                className="wr-input mono"
                value={quantityRaw}
                onChange={(e) => setQuantityRaw(e.target.value)}
                required
              />
            </div>

            <div>
              <button
                type="submit"
                className="wr-btn wr-btn-primary"
                disabled={pending || !resolvedPointId || !validQty || dataSourceMode !== "live"}
                style={{ width: "100%" }}
              >
                <Boxes size={16} aria-hidden="true" />
                {pending ? "Registering..." : "Register Bundle"}
              </button>
            </div>
          </form>

          {!validQty && (
            <p style={{ margin: "10px 0 0", fontSize: 12, color: "var(--wr-error)" }}>
              Quantity must be a positive whole integer (1 or greater).
            </p>
          )}
          {dataSourceMode !== "live" && (
            <p style={{ margin: "10px 0 0", fontSize: 12, color: "var(--wr-warning)" }}>
              {import.meta.env.VITE_USE_HASH_ROUTER === "1"
                ? "This walkthrough uses fictional stock. Run WarmRoute locally to register donations."
                : "Switch to Live Data in the top bar to submit real donations."}
            </p>
          )}
        </section>
      ) : (
        <div className="wr-banner wr-banner-info">
          <span>
            Only the <strong>Coordinator</strong> role can register new donation bundles.
          </span>
        </div>
      )}

      {/* Bundle Table */}
      <section className="wr-panel" aria-label="Registered bundles">
        <p className="wr-eyebrow">Board Snapshot</p>
        <h2 style={{ margin: "4px 0 12px", fontSize: 18 }}>
          Bundles Visible in Scope ({board.bundles.length})
        </h2>

        {board.bundles.length === 0 ? (
          <p style={{ margin: 0, color: "var(--wr-muted)", fontSize: 13 }}>
            {role === "shelter_manager"
              ? "Shelter managers do not see collection bundles by backend scope policy."
              : "No bundles returned for this scope."}
          </p>
        ) : (
          <div className="wr-table-wrap" tabIndex={0}>
            <table className="wr-table">
              <thead>
                <tr>
                  <th>Bundle ID</th>
                  <th>Collection Point</th>
                  <th>Item</th>
                  <th>Quantity</th>
                  <th>Status</th>
                  <th>Version</th>
                </tr>
              </thead>
              <tbody>
                {board.bundles.map((bundle) => (
                  <tr key={bundle.id}>
                    <td className="mono" style={{ fontWeight: 600 }}>{bundle.id}</td>
                    <td className="mono">{bundle.pointId}</td>
                    <td style={{ textTransform: "capitalize" }}>{bundle.item}</td>
                    <td className="mono">{bundle.quantity}</td>
                    <td>
                      <StatusBadge
                        tone={
                          bundle.status === "available"
                            ? "info"
                            : bundle.status === "delivered"
                              ? "success"
                              : bundle.status === "in_transit"
                                ? "warn"
                                : "neutral"
                        }
                        label={bundle.status.replace("_", " ")}
                      />
                    </td>
                    <td className="mono">v{bundle.version}</td>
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
