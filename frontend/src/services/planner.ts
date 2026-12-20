/**
 * Typed frontend planner service integrating Vamsi's (RVVK) deterministic planner contract.
 *
 * Transport reality (documented honestly per Master Brief §4 & §16):
 * - Browsers cannot execute `python -B -m backend.algorithms.cli` directly.
 * - Supported inputs:
 *   1. Optional loopback preview HTTP adapter (`VITE_PLANNER_BASE_URL` on 127.0.0.1/localhost only)
 *      when teammates agree to run a local HTTP wrapper around `backend.algorithms.cli`.
 *   2. Direct JSON import of real RVVK CLI stdout (`redistribute`, `freshness`, `recommend-claims`).
 *   3. Explicitly labelled RVVK example fixtures (`docs/planner_examples/*.json`) for UI testing.
 * - Never recreates planner optimization logic in TypeScript and never invents a cloud endpoint.
 */

import type { Board } from "../contracts/api.ts";
import type {
  ClaimRecommendationResult,
  FreshnessChange,
  FreshnessResult,
  PlannerEnvelope,
  RedistributionProposal,
  RedistributionStatus,
} from "../contracts/planner.ts";

const VALID_REDISTRIBUTION_STATUSES: ReadonlySet<string> = new Set<RedistributionStatus>([
  "READY",
  "INSUFFICIENT_CAPACITY",
  "LIMIT_EXCEEDED",
  "NOT_APPLICABLE",
  "STALE_SNAPSHOT",
  "INVALID_SNAPSHOT",
  "INVALID_PROPOSAL",
]);

function isNonEmptyString(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0;
}

function isPositiveInt(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 1;
}

function isVersionPair(value: unknown): value is readonly [string, number] {
  return (
    Array.isArray(value) &&
    value.length === 2 &&
    isNonEmptyString(value[0]) &&
    isPositiveInt(value[1])
  );
}

function validApproval(p: RedistributionProposal): boolean {
  const body = p.requestBody;
  const cap = p.captured;
  if (p.status !== "READY" || !body || !isPositiveInt(p.load) ||
      p.shortage !== 0 || p.unplaced !== 0 || !isNonEmptyString(p.intentFingerprint) ||
      !isNonEmptyString(p.inputFingerprint) || !isVersionPair(cap.assignment) ||
      !isVersionPair(cap.bundle) || cap.assignment[0] !== p.assignmentId ||
      body.expectedVersion !== cap.assignment[1] || Object.keys(body).length !== 2 ||
      !Array.isArray(body.stops) || !p.stops.length || body.stops.length !== p.stops.length ||
      !p.reasons.every(isNonEmptyString) || !cap.requests.every(isVersionPair)) return false;

  const versions = new Map(cap.requests);
  const involved = new Set(cap.involvedRequests);
  const rows = [...p.stops, ...p.removed];
  const ids = new Set(rows.map((row) => row?.requestId));
  if (ids.size > 30 || ids.size !== rows.length || versions.size !== cap.requests.length ||
      involved.size !== cap.involvedRequests.length || involved.size !== ids.size ||
      rows.some((r) => !r || !involved.has(r.requestId) || !versions.has(r.requestId))) return false;

  for (const [i, stop] of p.stops.entries()) {
    const write = body.stops[i];
    if (!write || Object.keys(write).length !== 3 || write.requestId !== stop.requestId ||
        write.quantity !== stop.quantity || write.expectedRequestVersion !== stop.expectedRequestVersion ||
        stop.expectedRequestVersion !== versions.get(stop.requestId) ||
        !isPositiveInt(stop.quantity) || !isPositiveInt(stop.capacity) || stop.quantity > stop.capacity ||
        !Number.isSafeInteger(stop.previousOutstanding) || stop.previousOutstanding < 0 ||
        stop.retained !== (stop.previousOutstanding > 0) || !isNonEmptyString(stop.rationale)) return false;
  }
  return p.removed.every((r) => isPositiveInt(r.previousOutstanding) &&
      r.version === versions.get(r.requestId) && isNonEmptyString(r.reason)) &&
    p.stops.reduce((n, s) => n + s.quantity, 0) === p.load &&
    rows.reduce((n, s) => n + s.previousOutstanding, 0) === p.load &&
    p.noop === (!p.removed.length && p.stops.every(s => s.quantity === s.previousOutstanding));
}

function invalidApproval(message: string): FreshnessResult {
  return { status: "INVALID_PROPOSAL", recomputeRequired: true, reasons: [message], changes: [], advisory: [] };
}

/**
 * Validates raw JSON from `python -B -m backend.algorithms.cli redistribute ...`
 * enforcing RVVK Phase 4a audit hardening rules.
 */
export function parseRedistributionProposalJson(raw: string): RedistributionProposal {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new Error("Invalid JSON: paste the canonical stdout JSON from RVVK redistribute.");
  }

  if (!parsed || typeof parsed !== "object") {
    throw new Error("Proposal JSON must be an object.");
  }
  const obj = parsed as Record<string, unknown>;

  if (!isNonEmptyString(obj.status) || !VALID_REDISTRIBUTION_STATUSES.has(obj.status)) {
    throw new Error(`Unsupported planner status: ${String(obj.status ?? "missing")}.`);
  }
  if (!isNonEmptyString(obj.assignmentId)) {
    throw new Error("Proposal is missing non-empty assignmentId.");
  }
  if (!Array.isArray(obj.reasons) || !Array.isArray(obj.stops) || !Array.isArray(obj.removed)) {
    throw new Error("Proposal must contain reasons, stops, and removed arrays.");
  }

  const captured = obj.captured as Record<string, unknown> | undefined;
  if (
    !captured ||
    typeof captured !== "object" ||
    !isVersionPair(captured.assignment) ||
    captured.assignment[0] !== obj.assignmentId ||
    !isVersionPair(captured.bundle) ||
    !Array.isArray(captured.requests) ||
    captured.requests.length === 0 ||
    !captured.requests.every(isVersionPair) ||
    !Array.isArray(captured.involvedRequests) ||
    captured.involvedRequests.length === 0
  ) {
    throw new Error(
      "INVALID_PROPOSAL: captured.assignment, captured.bundle, captured.requests, and captured.involvedRequests must be valid.",
    );
  }

  if (!obj.reasons.every(isNonEmptyString) ||
      !obj.stops.every(s => s && isNonEmptyString(s.requestId) && isPositiveInt(s.quantity) &&
        isPositiveInt(s.expectedRequestVersion) && Number.isSafeInteger(s.previousOutstanding) &&
        Number.isSafeInteger(s.capacity) && typeof s.rationale === "string") ||
      !obj.removed.every(r => r && isNonEmptyString(r.requestId) && isPositiveInt(r.version) &&
        isPositiveInt(r.previousOutstanding) && typeof r.reason === "string") ||
      ![obj.load, obj.shortage, obj.unplaced].every(n => Number.isSafeInteger(n) && Number(n) >= 0)) {
    throw new Error("INVALID_PROPOSAL: malformed quantities, reasons or destinations.");
  }
  if (obj.status === "READY") {
    const rb = obj.requestBody as Record<string, unknown> | undefined;
    if (
      !rb ||
      typeof rb !== "object" ||
      !isPositiveInt(rb.expectedVersion) ||
      !Array.isArray(rb.stops) ||
      rb.stops.length === 0
    ) {
      throw new Error("READY proposal must include a valid requestBody with expectedVersion and stops.");
    }
  }

  const proposal = obj as unknown as RedistributionProposal;
  if (proposal.status === "READY" && !validApproval(proposal)) {
    throw new Error("INVALID_PROPOSAL: the preview, versions and submission must agree. Recompute the plan.");
  }
  return proposal;
}

export function parseClaimRecommendationJson(raw: string): ClaimRecommendationResult {
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch {
    throw new Error("Invalid JSON: paste stdout JSON from RVVK recommend-claims.");
  }
  if (!parsed || typeof parsed !== "object") {
    throw new Error("Claim recommendation JSON must be an object.");
  }
  const obj = parsed as Record<string, unknown>;
  if (
    obj.status !== "READY" &&
    obj.status !== "NO_ELIGIBLE_REQUEST" &&
    obj.status !== "INVALID_SNAPSHOT"
  ) {
    throw new Error(`Unsupported claim recommendation status: ${String(obj.status ?? "missing")}.`);
  }
  if (!Array.isArray(obj.perBundle) || !Array.isArray(obj.reasons)) {
    throw new Error("Claim recommendation JSON must include perBundle and reasons arrays.");
  }
  const result = obj as unknown as ClaimRecommendationResult;
  if (!result.reasons.every(isNonEmptyString) ||
      !Array.isArray(result.captured?.bundles) || !result.captured.bundles.every(isVersionPair) ||
      !Array.isArray(result.captured?.requests) || !result.captured.requests.every(isVersionPair)) {
    throw new Error("Missing claim recommendation versions or explanations.");
  }
  const bundles = new Map(result.captured.bundles);
  const requests = new Map(result.captured.requests);
  if (bundles.size !== result.captured.bundles.length || requests.size !== result.captured.requests.length ||
      (result.status === "READY") !== (result.perBundle.length > 0)) {
    throw new Error("Inconsistent claim recommendation status or versions.");
  }
  for (const entry of result.perBundle) {
    if (!entry || !bundles.has(entry.bundleId) || !Array.isArray(entry.candidates) || !entry.candidates.length) {
      throw new Error("Invalid bundle recommendation.");
    }
    for (const c of entry.candidates) {
      if (!c || c.bundleId !== entry.bundleId || !requests.has(c.requestId) ||
          !isPositiveInt(c.quantity) || !isPositiveInt(c.rank) || !isPositiveInt(c.openNeed) ||
          c.quantity > c.openNeed || c.slack !== c.openNeed - c.quantity ||
          !Array.isArray(c.rationale) || !c.rationale.every(isNonEmptyString) ||
          c.expectedBundleVersion !== bundles.get(c.bundleId) ||
          c.expectedRequestVersion !== requests.get(c.requestId) ||
          c.body?.requestId !== c.requestId || c.body.expectedBundleVersion !== c.expectedBundleVersion ||
          c.body.expectedRequestVersion !== c.expectedRequestVersion) {
        throw new Error("Invalid claim candidate or mismatched version.");
      }
    }
  }
  return result;
}

/**
 * Pre-approval freshness check against a freshly fetched coordinator `GET /board` snapshot.
 *
 * Compares:
 * - captured.assignment [id, version]
 * - captured.bundle [id, version]
 * - EVERY captured.requests [requestId, version] — including removed destinations!
 *
 * Known limitation (Master Brief §16 & RVVK PLANNER_CONTRACT.md §12):
 * Because `POST /assignments/{id}/reallocate` does not accept expected versions for
 * omitted/removed stops, a narrow race window remains between this client-side check
 * and the backend DynamoDB commit. This advisory is always surfaced to the coordinator.
 */
export function verifyProposalFreshnessAgainstBoard(
  proposal: RedistributionProposal,
  freshBoard: Board,
): FreshnessResult {
  if (proposal.status === "READY" && !validApproval(proposal)) {
    return invalidApproval("Incomplete or inconsistent proposal. Recompute before approval.");
  }
  const changes: FreshnessChange[] = [];
  const [assignmentId, expectedAssignmentVersion] = proposal.captured.assignment;
  const [bundleId, expectedBundleVersion] = proposal.captured.bundle;

  const currentAssignment = freshBoard.assignments.find((a) => a.id === assignmentId);
  if (!currentAssignment) {
    changes.push({
      entity: "assignment",
      id: assignmentId,
      expectedVersion: expectedAssignmentVersion,
      actualVersion: null,
      detail: "Assignment no longer present on active board",
    });
  } else if (currentAssignment.version !== expectedAssignmentVersion) {
    changes.push({
      entity: "assignment",
      id: assignmentId,
      expectedVersion: expectedAssignmentVersion,
      actualVersion: currentAssignment.version,
      detail: `Version changed (${expectedAssignmentVersion} → ${currentAssignment.version})`,
    });
  }

  const currentBundle = freshBoard.bundles.find((b) => b.id === bundleId);
  if (!currentBundle) {
    changes.push({
      entity: "bundle",
      id: bundleId,
      expectedVersion: expectedBundleVersion,
      actualVersion: null,
      detail: "Bundle no longer present on board",
    });
  } else if (currentBundle.version !== expectedBundleVersion) {
    changes.push({
      entity: "bundle",
      id: bundleId,
      expectedVersion: expectedBundleVersion,
      actualVersion: currentBundle.version,
      detail: `Version changed (${expectedBundleVersion} → ${currentBundle.version})`,
    });
  }

  for (const [requestId, expectedRequestVersion] of proposal.captured.requests) {
    const currentReq = freshBoard.requests.find((r) => r.id === requestId);
    if (!currentReq) {
      changes.push({
        entity: "request",
        id: requestId,
        expectedVersion: expectedRequestVersion,
        actualVersion: null,
        detail: "Request missing from board",
      });
    } else if (currentReq.version !== expectedRequestVersion) {
      changes.push({
        entity: "request",
        id: requestId,
        expectedVersion: expectedRequestVersion,
        actualVersion: currentReq.version,
        detail: `Version changed (${expectedRequestVersion} → ${currentReq.version})`,
      });
    }
  }

  const advisory: string[] = [];
  if (proposal.removed.length > 0) {
    advisory.push(
      `Removed destination(s) (${proposal.removed.map((r) => r.requestId).join(", ")}) were verified against this fresh board, but POST /assignments/{id}/reallocate does not send removed-request versions; a small race window remains before backend commit.`,
    );
  }

  if (changes.length > 0) {
    return {
      status: "STALE_SNAPSHOT",
      recomputeRequired: true,
      reasons: changes.map((c) => `${c.entity} ${c.id}: ${c.detail}`),
      advisory,
      changes,
      captured: proposal.captured,
      inputFingerprint: proposal.inputFingerprint,
      intentFingerprint: proposal.intentFingerprint,
    };
  }

  if (proposal.status === "READY" && currentAssignment && currentBundle) {
    const outstanding = new Map(currentAssignment.stops
      .filter(s => s.quantity > s.delivered).map(s => [s.requestId, s.quantity - s.delivered]));
    const history = currentAssignment.stops.filter(s => s.delivered > 0).map(s => s.requestId);
    const rows = [...proposal.stops, ...proposal.removed];
    if (currentAssignment.bundleId !== currentBundle.id || currentAssignment.status !== "in_transit" ||
        currentBundle.status !== "in_transit" ||
        new Set([...history, ...proposal.stops.map(s => s.requestId)]).size > 30 ||
        rows.some(s => (outstanding.get(s.requestId) ?? 0) !== s.previousOutstanding) ||
        outstanding.size !== rows.filter(s => s.previousOutstanding > 0).length ||
        proposal.stops.some(s => {
          const req = freshBoard.requests.find(r => r.id === s.requestId);
          return !req || req.item !== currentBundle.item || req.allocated < s.previousOutstanding ||
            s.capacity !== Math.max(0, req.target - req.delivered - req.allocated + s.previousOutstanding);
        })) {
      return invalidApproval("Load, bundle or available capacity changed. Generate a new proposal.");
    }
  }

  return {
    status: "FRESH",
    recomputeRequired: false,
    reasons: [],
    advisory,
    changes: [],
    captured: proposal.captured,
    inputFingerprint: proposal.inputFingerprint,
    intentFingerprint: proposal.intentFingerprint,
  };
}

export function getConfiguredLoopbackPlannerUrl(): string | null {
  const raw = (import.meta.env.VITE_PLANNER_BASE_URL ?? "").trim().replace(/\/$/, "");
  if (!raw) {
    return null;
  }
  try {
    const parsed = new URL(raw);
    if (parsed.protocol !== "http:" || parsed.username || parsed.password ||
        parsed.pathname !== "/" || parsed.search || parsed.hash ||
        (parsed.hostname !== "127.0.0.1" && parsed.hostname !== "localhost")) {
      // Guardrail: never send board snapshots to an unapproved remote planner host.
      return null;
    }
    return raw;
  } catch {
    return null;
  }
}

export async function requestPlannerRedistributionViaAdapter(
  board: Board,
  assignmentId: string,
): Promise<PlannerEnvelope<RedistributionProposal>> {
  const base = getConfiguredLoopbackPlannerUrl();
  if (!base) {
    throw new Error(
      "No approved loopback planner adapter is configured (VITE_PLANNER_BASE_URL). Use RVVK CLI JSON import or development fixtures.",
    );
  }

  const response = await fetch(`${base}/redistribute`, {
    method: "POST",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ board, assignmentId }),
  });
  const text = await response.text();
  if (!response.ok) {
    throw new Error(`Planner adapter failed (${response.status}): ${text || "no details"}`);
  }
  const proposal = parseRedistributionProposalJson(text);
  return {
    data: proposal,
    source: "http_adapter",
    sourceLabel: `Loopback planner adapter (${base})`,
    loadedAt: new Date().toISOString(),
  };
}

export function buildCliRedistributeCommand(assignmentId: string): string {
  return `python -B -m backend.algorithms.cli redistribute --board board.json --assignment ${assignmentId}`;
}

export function buildCliFreshnessCommand(): string {
  return `python -B -m backend.algorithms.cli freshness --proposal proposal.json --board board.json`;
}

export function buildCliRecommendClaimsCommand(volunteerId?: string): string {
  return volunteerId
    ? `python -B -m backend.algorithms.cli recommend-claims --board board.json --volunteer ${volunteerId}`
    : `python -B -m backend.algorithms.cli recommend-claims --board board.json`;
}

export function isProposalApprovable(
  proposal: RedistributionProposal | null,
  freshness: FreshnessResult | null,
): boolean {
  if (!proposal) return false;
  if (proposal.status !== "READY") return false;
  if (!validApproval(proposal) || freshness?.intentFingerprint !== proposal.intentFingerprint ||
      freshness.captured !== proposal.captured) return false;
  if (!freshness || freshness.status !== "FRESH" || freshness.recomputeRequired) return false;
  return true;
}
