import { AlertCircle, Database, RefreshCw, Wrench } from "lucide-react";
import { describeApiError } from "../../services/api.ts";
import { useSession } from "../../app/SessionContext.tsx";

export function LoadingPanel({ message = "Loading authoritative board from backend..." }: { message?: string }) {
  return (
    <section className="wr-panel" aria-busy="true" aria-live="polite">
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <RefreshCw size={18} className="animate-spin" style={{ color: "var(--wr-ice-cyan)" }} aria-hidden="true" />
        <div>
          <p style={{ margin: 0, fontWeight: 600 }}>{message}</p>
          <p style={{ margin: "4px 0 0", fontSize: 12, color: "var(--wr-muted)" }}>
            Operational quantities are never fabricated while waiting for server responses.
          </p>
        </div>
      </div>
    </section>
  );
}

export function BoardErrorPanel({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry: () => void;
}) {
  const details = describeApiError(error);
  const { setDataSourceMode } = useSession();

  return (
    <section className="wr-banner wr-banner-error" role="alert">
      <div style={{ display: "flex", gap: 12, alignItems: "flex-start", flex: 1 }}>
        <AlertCircle size={20} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
        <div style={{ flex: 1 }}>
          <h2 style={{ margin: 0, fontSize: 16 }}>{details.title}</h2>
          <p style={{ margin: "6px 0 10px", fontSize: 13 }}>{details.guidance}</p>
          <p style={{ margin: "0 0 12px", fontSize: 12, color: "#f8d7da" }}>
            To run Rith&apos;s local backend on Windows: <code className="mono">.\scripts\run_local.ps1</code>{" "}
            and serve this app at <code className="mono">http://localhost:5173</code>.
          </p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
            <button type="button" className="wr-btn wr-btn-primary" onClick={onRetry}>
              <RefreshCw size={15} aria-hidden="true" />
              Retry live board
            </button>
            <button
              type="button"
              className="wr-btn wr-btn-secondary"
              onClick={() => setDataSourceMode("seed_fixture")}
            >
              <Database size={15} aria-hidden="true" />
              Preview Seed Fixture (offline)
            </button>
            <button
              type="button"
              className="wr-btn wr-btn-secondary"
              onClick={() => setDataSourceMode("review_fixture")}
            >
              <Wrench size={15} aria-hidden="true" />
              Preview Needs-Review Fixture (offline)
            </button>
          </div>
        </div>
      </div>
    </section>
  );
}

export function FixtureModeBanner() {
  const { dataSourceMode, setDataSourceMode } = useSession();
  if (dataSourceMode === "live") return null;

  return (
    <div className="wr-banner wr-banner-warn" role="status">
      <div>
        <strong>DEVELOPMENT FIXTURE PREVIEW — NOT LIVE BACKEND DATA.</strong>{" "}
        Displaying mirrored{" "}
        <code className="mono">
          {dataSourceMode === "seed_fixture"
            ? "rith/examples/board.json (50 blankets available)"
            : "50 blankets in transit · needsReview=true (A target 50 → 20)"}
        </code>{" "}
        for UI review while offline. Write mutations still target the configured live API and will
        not mutate this fixture.
      </div>
      <button
        type="button"
        className="wr-btn wr-btn-secondary"
        onClick={() => setDataSourceMode("live")}
        style={{ flexShrink: 0 }}
      >
        Return to Live API
      </button>
    </div>
  );
}

export function MutationFeedbackBanner({
  error,
  successMessage,
  onClear,
}: {
  error: unknown;
  successMessage: string | null;
  onClear?: () => void;
}) {
  if (error) {
    const info = describeApiError(error);
    return (
      <div
        className={`wr-banner ${info.isUncertain ? "wr-banner-warn" : "wr-banner-error"}`}
        role="alert"
      >
        <div>
          <strong>{info.title}</strong>
          <p style={{ margin: "4px 0 0" }}>{info.guidance}</p>
        </div>
        {onClear && (
          <button type="button" className="wr-btn wr-btn-ghost" onClick={onClear}>
            Dismiss
          </button>
        )}
      </div>
    );
  }

  if (successMessage) {
    return (
      <div className="wr-banner wr-banner-success" role="status">
        <div>
          <strong>Confirmed by backend</strong>
          <p style={{ margin: "4px 0 0" }}>{successMessage}</p>
        </div>
        {onClear && (
          <button type="button" className="wr-btn wr-btn-ghost" onClick={onClear}>
            Dismiss
          </button>
        )}
      </div>
    );
  }

  return null;
}
