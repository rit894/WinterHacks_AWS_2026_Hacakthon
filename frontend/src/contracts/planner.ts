/**
 * Exact TypeScript contracts derived from Vamsi's (RVVK) planner specification
 * (`RVVK` branch: `docs/PLANNER_CONTRACT.md`, `docs/PLANNER_FOR_MNSS.md`, and `docs/planner_examples/`).
 *
 * Planner output is strictly advisory ("Preview — nothing changed yet").
 * Only explicit coordinator approval commits a route via Rith's POST /assignments/{id}/reallocate.
 */

import type { ClaimBundleInput, ReallocateInput } from "./api.ts";

export type RedistributionStatus =
  | "READY"
  | "INSUFFICIENT_CAPACITY"
  | "LIMIT_EXCEEDED"
  | "NOT_APPLICABLE"
  | "STALE_SNAPSHOT"
  | "INVALID_SNAPSHOT"
  | "INVALID_PROPOSAL";

export type ClaimRecommendationStatus =
  | "READY"
  | "NO_ELIGIBLE_REQUEST"
  | "INVALID_SNAPSHOT";

export type FreshnessStatus =
  | "FRESH"
  | "STALE_SNAPSHOT"
  | "INVALID_SNAPSHOT"
  | "INVALID_PROPOSAL";

export interface PlannerStop {
  readonly requestId: string;
  readonly quantity: number;
  readonly expectedRequestVersion: number;
  readonly previousOutstanding: number;
  readonly capacity: number;
  readonly retained: boolean;
  readonly rationale: string;
}

export interface RemovedDestination {
  readonly requestId: string;
  readonly previousOutstanding: number;
  readonly version: number;
  readonly reason: string;
}

export interface RedistributionCaptured {
  readonly assignment: readonly [string, number];
  readonly bundle: readonly [string, number];
  readonly involvedRequests: readonly string[];
  readonly requests: ReadonlyArray<readonly [string, number]>;
}

export interface RedistributionProposal {
  readonly assignmentId: string;
  readonly status: RedistributionStatus;
  readonly load: number;
  readonly noop: boolean;
  readonly shortage: number;
  readonly unplaced: number;
  readonly reasons: readonly string[];
  readonly stops: readonly PlannerStop[];
  readonly removed: readonly RemovedDestination[];
  readonly captured: RedistributionCaptured;
  readonly inputFingerprint: string;
  readonly intentFingerprint: string | null;
  readonly requestBody?: ReallocateInput;
}

export interface ClaimCandidate {
  readonly bundleId: string;
  readonly requestId: string;
  readonly quantity: number;
  readonly openNeed: number;
  readonly slack: number;
  readonly urgency: string;
  readonly rank: number;
  readonly expectedBundleVersion: number;
  readonly expectedRequestVersion: number;
  readonly rationale: readonly string[];
  readonly body: ClaimBundleInput;
}

export interface PerBundleRecommendation {
  readonly bundleId: string;
  readonly candidates: readonly ClaimCandidate[];
}

export interface SkippedBundle {
  readonly bundleId: string;
  readonly reason: string;
}

export interface ClaimRecommendationResult {
  readonly status: ClaimRecommendationStatus;
  readonly captured: {
    readonly bundles: ReadonlyArray<readonly [string, number]>;
    readonly requests: ReadonlyArray<readonly [string, number]>;
  };
  readonly inputFingerprint: string;
  readonly intentFingerprint: string | null;
  readonly perBundle: readonly PerBundleRecommendation[];
  readonly skipped: readonly SkippedBundle[];
  readonly reasons: readonly string[];
  readonly requestBody?: ClaimBundleInput;
}

export interface FreshnessChange {
  readonly entity: "assignment" | "bundle" | "request";
  readonly id: string;
  readonly expectedVersion: number;
  readonly actualVersion: number | null;
  readonly detail: string;
}

export interface FreshnessResult {
  readonly status: FreshnessStatus;
  readonly recomputeRequired: boolean;
  readonly reasons: readonly string[];
  readonly advisory: readonly string[];
  readonly changes: readonly FreshnessChange[];
  readonly captured?: RedistributionCaptured;
  readonly inputFingerprint?: string;
  readonly intentFingerprint?: string | null;
}

export type PlannerSourceKind = "http_adapter" | "cli_json_import" | "rvvk_fixture";

export interface PlannerEnvelope<T> {
  readonly data: T;
  readonly source: PlannerSourceKind;
  readonly sourceLabel: string;
  readonly loadedAt: string;
}
