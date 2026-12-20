import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Info,
  ShieldAlert,
  Truck,
  XCircle,
} from "lucide-react";

export type BadgeTone = "neutral" | "info" | "warn" | "success" | "error";

export function StatusBadge({
  tone = "neutral",
  label,
}: {
  tone?: BadgeTone;
  label: string;
}) {
  const cls =
    tone === "info"
      ? "wr-pill wr-pill-info"
      : tone === "warn"
        ? "wr-pill wr-pill-warn"
        : tone === "success"
          ? "wr-pill wr-pill-success"
          : tone === "error"
            ? "wr-pill wr-pill-error"
            : "wr-pill";

  const Icon =
    tone === "success"
      ? CheckCircle2
      : tone === "warn"
        ? AlertTriangle
        : tone === "error"
          ? XCircle
          : tone === "info"
            ? Truck
            : Info;

  return (
    <span className={cls}>
      <Icon size={13} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

export function NeedsReviewBanner({
  assignmentId,
  compact = false,
}: {
  assignmentId: string;
  compact?: boolean;
}) {
  return (
    <div className="wr-banner wr-banner-warn" role="alert">
      <div style={{ display: "flex", gap: 10, alignItems: "flex-start" }}>
        <ShieldAlert size={18} style={{ flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
        <div>
          <strong>Route under review</strong>{" "}
          <span className="mono">({assignmentId})</span>
          {!compact && (
            <p style={{ margin: "4px 0 0", opacity: 0.9 }}>
              Shelter demand changed after allocation. Pickup and delivery receipt are blocked by
              the backend until a coordinator reconciles or cancels this route.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}

export function RoleBadge({ role }: { role: "coordinator" | "volunteer" | "shelter_manager" }) {
  if (role === "coordinator") {
    return <StatusBadge tone="info" label="Coordinator" />;
  }
  if (role === "volunteer") {
    return <StatusBadge tone="success" label="Volunteer" />;
  }
  return <StatusBadge tone="warn" label="Shelter Manager" />;
}

export function TimestampLabel({ iso }: { iso: string | null }) {
  if (!iso) {
    return (
      <span style={{ display: "inline-flex", alignItems: "center", gap: 5, color: "var(--wr-muted)", fontSize: 12 }}>
        <Clock size={13} aria-hidden="true" />
        Not refreshed yet
      </span>
    );
  }
  const time = new Date(iso).toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  return (
    <span className="mono" style={{ display: "inline-flex", alignItems: "center", gap: 5, color: "var(--wr-muted)", fontSize: 12 }}>
      <Clock size={13} aria-hidden="true" />
      Updated {time}
    </span>
  );
}
