import { AlertCircle, Database, RefreshCw, Wrench } from "lucide-react";
import { describeApiError } from "../../services/api.ts";
import { useSession } from "../../app/useSession.ts";

export function LoadingPanel({ message = "Loading live inventory from server..." }: { message?: string }) {
  return (
    <section className="wr-panel" aria-busy="true" aria-live="polite">
      <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
        <RefreshCw size={18} className="animate-spin" style={{ color: "var(--wr-ice-cyan)" }} aria-hidden="true" />
        <div>
          <p style={{ margin: 0, fontWeight: 600 }}>{message}</p>
          <p style={{ margin: "4px 0 0", fontSize: 12, color: "var(--wr-muted)" }}>
            Quantities are never guessed while waiting for the server.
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
            Make sure the local WarmRoute server is running, then click Retry. You can also explore
            offline sample data below.
          </p>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 10 }}>
            <button type="button" className="wr-btn wr-btn-primary" onClick={onRetry}>
              <RefreshCw size={15} aria-hidden="true" />
              Retry live data
            </button>
            <button
              type="button"
              className="wr-btn wr-btn-secondary"
              onClick={() => setDataSourceMode("seed_fixture")}
            >
              <Database size={15} aria-hidden="true" />
              Preview Sample Start (offline)
            </button>
            <button
              type="button"
              className="wr-btn wr-btn-secondary"
              onClick={() => setDataSourceMode("review_fixture")}
            >
              <Wrench size={15} aria-hidden="true" />
              Preview Needs-Review Sample (offline)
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
        <strong>SAMPLE DATA PREVIEW — NOT LIVE DATA.</strong>{" "}
        Showing{" "}
        <span>
          {dataSourceMode === "seed_fixture"
            ? "a sample starting board (50 blankets available)"
            : "a sample route flagged for review (50 blankets on the way; Shelter A lowered its target from 50 to 20)"}
        </span>{" "}
        for offline viewing. Changes are paused until you return to live data.
      </div>
      <button
        type="button"
        className="wr-btn wr-btn-secondary"
        onClick={() => setDataSourceMode("live")}
        style={{ flexShrink: 0 }}
      >
        Return to Live Data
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
