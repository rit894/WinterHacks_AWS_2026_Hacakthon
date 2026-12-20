import { AlertTriangle, RotateCcw, X } from "lucide-react";
import { useSession } from "../../app/SessionContext.tsx";

export function UncertainAttemptsBar() {
  const { uncertainAttempts, identityKey, retryUncertainAttempt, dismissAttempt } = useSession();

  if (uncertainAttempts.length === 0) return null;

  return (
    <section aria-label="Uncertain mutation outcomes" style={{ display: "grid", gap: 10 }}>
      {uncertainAttempts.map((attempt) => {
        const sameIdentity = attempt.identityId === identityKey;
        return (
          <div key={attempt.id} className="wr-banner wr-banner-warn" role="alert">
            <div style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
              <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
              <div>
                <strong>Outcome uncertain — safe idempotent retry preserved</strong>
                <p style={{ margin: "4px 0 0" }}>
                  {attempt.label} (<code className="mono">{attempt.method} {attempt.path}</code>)
                  failed with status <code className="mono">{attempt.lastStatus ?? 0}</code>. Key{" "}
                  <code className="mono">{attempt.idempotencyKey}</code> is preserved (attempt #
                  {attempt.attemptCount}). Do not create a new key for this intent.
                </p>
                {!sameIdentity && (
                  <p style={{ margin: "4px 0 0", fontWeight: 600 }}>
                    Switch back to <code className="mono">{attempt.identityId}</code> to retry safely.
                  </p>
                )}
              </div>
            </div>
            <div style={{ display: "flex", gap: 8, flexShrink: 0 }}>
              <button
                type="button"
                className="wr-btn wr-btn-primary"
                disabled={!sameIdentity}
                onClick={() => void retryUncertainAttempt(attempt.id)}
              >
                <RotateCcw size={14} aria-hidden="true" />
                Retry exact key
              </button>
              <button
                type="button"
                className="wr-btn wr-btn-ghost"
                aria-label={`Dismiss uncertain attempt ${attempt.label}`}
                onClick={() => dismissAttempt(attempt.id)}
              >
                <X size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        );
      })}
    </section>
  );
}
