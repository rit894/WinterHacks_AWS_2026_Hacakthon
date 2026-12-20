/**
 * Idempotency-Key registry for POST and PATCH mutations.
 *
 * Rules (Master Brief §17 & Rith docs/INTEGRATION.md):
 * - Every intended POST/PATCH requires a unique `Idempotency-Key`.
 * - Retain { identityId, method, path, payload, idempotencyKey } BEFORE sending (NO credentials).
 * - On timeout / network loss / HTTP 503, preserve the exact record for bounded-backoff retry.
 * - Never generate a new key while an attempt's outcome is uncertain.
 * - Revised approved intent gets a fresh key.
 */

export type MutationMethod = "POST" | "PATCH";
export type MutationOutcome = "pending" | "succeeded" | "uncertain" | "failed";

export interface IdempotentAttempt {
  readonly id: string;
  readonly label: string;
  readonly identityId: string;
  readonly method: MutationMethod;
  readonly path: string;
  readonly payload: unknown;
  readonly idempotencyKey: string;
  readonly createdAt: string;
  readonly attemptCount: number;
  readonly outcome: MutationOutcome;
  readonly lastStatus?: number;
  readonly lastError?: string;
}

export function createIdempotencyKey(prefix = "wr"): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  const rand = Math.random().toString(36).slice(2, 10);
  return `${prefix}-${Date.now().toString(36)}-${rand}`;
}

export function canonicalPayloadKey(value: unknown): string {
  if (value === null || typeof value !== "object") {
    return JSON.stringify(value);
  }
  if (Array.isArray(value)) {
    return `[${value.map(canonicalPayloadKey).join(",")}]`;
  }
  const entries = Object.entries(value as Record<string, unknown>)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([k, v]) => `${JSON.stringify(k)}:${canonicalPayloadKey(v)}`);
  return `{${entries.join(",")}}`;
}

export function createAttemptRecord(params: {
  label: string;
  identityId: string;
  method: MutationMethod;
  path: string;
  payload: unknown;
  idempotencyKey?: string;
}): IdempotentAttempt {
  const key = params.idempotencyKey ?? createIdempotencyKey();
  return {
    id: key,
    label: params.label,
    identityId: params.identityId,
    method: params.method,
    path: params.path,
    payload: params.payload,
    idempotencyKey: key,
    createdAt: new Date().toISOString(),
    attemptCount: 1,
    outcome: "pending",
  };
}

export function markAttemptOutcome(
  attempt: IdempotentAttempt,
  outcome: MutationOutcome,
  details?: { status?: number; error?: string },
): IdempotentAttempt {
  return {
    ...attempt,
    outcome,
    lastStatus: details?.status ?? attempt.lastStatus,
    lastError: details?.error,
  };
}

export function prepareAttemptRetry(attempt: IdempotentAttempt): IdempotentAttempt {
  return {
    ...attempt,
    attemptCount: attempt.attemptCount + 1,
    outcome: "pending",
    lastError: undefined,
  };
}

export function computeBackoffMs(attemptCount: number): number {
  const capped = Math.min(Math.max(attemptCount, 1), 5);
  return Math.min(500 * 2 ** (capped - 1), 8000);
}
