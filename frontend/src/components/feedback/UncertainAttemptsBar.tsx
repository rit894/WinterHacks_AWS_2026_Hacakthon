import { AlertTriangle, RotateCcw, X } from "lucide-react";
import { useSession } from "../../app/useSession.ts";

export function UncertainAttemptsBar() {
  const { uncertainAttempts, identityKey, retryUncertainAttempt, dismissAttempt } = useSession();

  if (uncertainAttempts.length === 0) return null;

  return (
    <section aria-label="Unconfirmed actions" style={{ display: "grid", gap: 10 }}>
      {uncertainAttempts.map((attempt) => {
        const sameIdentity = attempt.identityId === identityKey;
        return (
          <div key={attempt.id} className="wr-banner wr-banner-warn" role="alert">
            <div style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
              <AlertTriangle size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
              <div>
                <strong>Connection interrupted — safe retry saved</strong>
                <p style={{ margin: "4px 0 0" }}>
                  {attempt.label} did not receive a clear response (status{" "}
                  <code className="mono">{attempt.lastStatus ?? 0}</code>). Your duplicate-protection
                  key <code className="mono">{attempt.idempotencyKey}</code> is saved (attempt #
                  {attempt.attemptCount}) so retrying will never double-count it.
                </p>
                {!sameIdentity && (
                  <p style={{ margin: "4px 0 0", fontWeight: 600 }}>
                    Switch back to the original user before retrying.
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
                Retry safely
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
