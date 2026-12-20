/**
 * Frontend identity & auth header builder.
 *
 * Rules (Master Brief §15 & Rith docs/INTEGRATION.md):
 * - Local mode (`VITE_APP_MODE === "local"`): sends `X-Demo-User` with one of the
 *   5 recognized local identities ONLY in local mode. Never sent in production.
 * - Production mode: uses an in-memory Cognito `Authorization: Bearer <token>`
 *   supplied at runtime (never stored in Vite env files or localStorage).
 * - Frontend role selection is NOT authorization; server-owned DynamoDB `USER#`
 *   records and API Gateway JWT validation are authoritative.
 */

import type { UserRole } from "../contracts/api.ts";

export type AppMode = "local" | "production";

export type LocalDemoUserId =
  | "demo-coordinator"
  | "demo-volunteer-1"
  | "demo-volunteer-2"
  | "demo-manager-a"
  | "demo-manager-b";

export interface DemoIdentityDescriptor {
  readonly id: LocalDemoUserId;
  readonly label: string;
  readonly role: UserRole;
  readonly subject: string;
  readonly scopeSummary: string;
  readonly shelterIds: readonly string[];
}

export const LOCAL_DEMO_IDENTITIES: readonly DemoIdentityDescriptor[] = [
  {
    id: "demo-coordinator",
    label: "Coordinator",
    role: "coordinator",
    subject: "demo-coordinator",
    scopeSummary: "Full board · donations · cancellations · redistribution approvals",
    shelterIds: [],
  },
  {
    id: "demo-volunteer-1",
    label: "Volunteer 1",
    role: "volunteer",
    subject: "demo-v1",
    scopeSummary: "Available bundles & own assignments (subject demo-v1)",
    shelterIds: [],
  },
  {
    id: "demo-volunteer-2",
    label: "Volunteer 2",
    role: "volunteer",
    subject: "demo-v2",
    scopeSummary: "Independent volunteer for claim-race verification (subject demo-v2)",
    shelterIds: [],
  },
  {
    id: "demo-manager-a",
    label: "Shelter Manager A",
    role: "shelter_manager",
    subject: "demo-manager-A",
    scopeSummary: "Shelter A requests, demand updates & delivery receipts",
    shelterIds: ["A"],
  },
  {
    id: "demo-manager-b",
    label: "Shelter Manager B",
    role: "shelter_manager",
    subject: "demo-manager-B",
    scopeSummary: "Shelter B requests, demand updates & delivery receipts",
    shelterIds: ["B"],
  },
] as const;

export interface AuthSession {
  readonly mode: AppMode;
  readonly localIdentity: DemoIdentityDescriptor;
  /** Held in memory only for production mode; never read from Vite env or persisted. */
  readonly bearerToken: string | null;
  readonly productionRoleHint: UserRole;
}

export function resolveAppMode(envValue?: string): AppMode {
  return envValue === "production" ? "production" : "local";
}

export function getDemoIdentity(id: LocalDemoUserId): DemoIdentityDescriptor {
  return (
    LOCAL_DEMO_IDENTITIES.find((entry) => entry.id === id) ?? LOCAL_DEMO_IDENTITIES[0]
  );
}

export function getSessionIdentityKey(session: AuthSession): string {
  if (session.mode === "local") {
    return session.localIdentity.id;
  }
  return session.bearerToken ? `cognito:${session.productionRoleHint}` : "unauthenticated";
}

export function getSessionRole(session: AuthSession): UserRole {
  return session.mode === "local" ? session.localIdentity.role : session.productionRoleHint;
}

/**
 * Build request auth headers strictly according to app mode.
 * - Local mode: sends `X-Demo-User` only.
 * - Production mode: sends `Authorization: Bearer <token>` only, never `X-Demo-User`.
 */
export function buildAuthHeaders(session: AuthSession): Record<string, string> {
  if (session.mode === "local") {
    return { "X-Demo-User": session.localIdentity.id };
  }
  if (session.bearerToken && session.bearerToken.trim().length > 0) {
    return { Authorization: `Bearer ${session.bearerToken.trim()}` };
  }
  return {};
}
