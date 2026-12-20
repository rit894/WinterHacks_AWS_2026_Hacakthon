import { describe, expect, it } from "vitest";
import {
  buildAuthHeaders,
  getDemoIdentity,
  resolveAppMode,
  type AuthSession,
} from "../services/auth.ts";
import {
  computeBackoffMs,
  createAttemptRecord,
  markAttemptOutcome,
  prepareAttemptRetry,
} from "../services/idempotency.ts";

import { ApiError, describeApiError } from "../services/api.ts";

it("distinguishes a missing API address from an uncertain write", () => {
  const result = describeApiError(new ApiError("No API", 0, "missing_base_url"));
  expect(result.isUncertain).toBe(false);
  expect(result.guidance).toContain("VITE_API_BASE_URL");
});

describe("auth header isolation", () => {
  it("sends X-Demo-User only in local mode and never sends Authorization", () => {
    const session: AuthSession = {
      mode: "local",
      localIdentity: getDemoIdentity("demo-volunteer-1"),
      bearerToken: "should-not-leak-in-local-mode",
      productionRoleHint: "volunteer",
    };
    const headers = buildAuthHeaders(session);
    expect(headers).toEqual({ "X-Demo-User": "demo-volunteer-1" });
    expect(headers).not.toHaveProperty("Authorization");
  });

  it("sends Cognito Bearer token only in production mode and never sends X-Demo-User", () => {
    const session: AuthSession = {
      mode: "production",
      localIdentity: getDemoIdentity("demo-coordinator"),
      bearerToken: "header.payload.signature",
      productionRoleHint: "coordinator",
    };
    const headers = buildAuthHeaders(session);
    expect(headers).toEqual({ Authorization: "Bearer header.payload.signature" });
    expect(headers).not.toHaveProperty("X-Demo-User");
  });

  it("sends no auth header in production mode when unauthenticated", () => {
    const session: AuthSession = {
      mode: "production",
      localIdentity: getDemoIdentity("demo-coordinator"),
      bearerToken: null,
      productionRoleHint: "coordinator",
    };
    expect(buildAuthHeaders(session)).toEqual({});
  });

  it("defaults unknown mode values safely to local", () => {
    expect(resolveAppMode("production")).toBe("production");
    expect(resolveAppMode("local")).toBe("local");
    expect(resolveAppMode(undefined)).toBe("local");
  });
});

describe("idempotency attempt lifecycle", () => {
  it("preserves the exact Idempotency-Key and payload across uncertain retries", () => {
    const initial = createAttemptRecord({
      label: "Confirm receipt",
      identityId: "demo-manager-a",
      method: "POST",
      path: "/assignments/AS1/receive",
      payload: { expectedVersion: 4, requestId: "A-blanket", quantity: 20 },
      idempotencyKey: "fixed-receipt-key-1",
    });

    const uncertain = markAttemptOutcome(initial, "uncertain", {
      status: 503,
      error: "Service unavailable",
    });
    expect(uncertain.outcome).toBe("uncertain");
    expect(uncertain.idempotencyKey).toBe("fixed-receipt-key-1");

    const retried = prepareAttemptRetry(uncertain);
    expect(retried.idempotencyKey).toBe("fixed-receipt-key-1");
    expect(retried.payload).toEqual(initial.payload);
    expect(retried.identityId).toBe("demo-manager-a");
    expect(retried.attemptCount).toBe(2);
    expect(retried.outcome).toBe("pending");
  });

  it("computes bounded exponential backoff", () => {
    expect(computeBackoffMs(1)).toBe(500);
    expect(computeBackoffMs(2)).toBe(1000);
    expect(computeBackoffMs(10)).toBeLessThanOrEqual(8000);
  });
});
