import { describe, expect, it } from "vitest";
import {
  RITH_REVIEW_BOARD_FIXTURE,
  RVVK_PROPOSAL_FIXTURES,
  RVVK_CLAIM_RECOMMENDATION_FIXTURE,
} from "../contracts/devFixtures.ts";
import {
  isProposalApprovable,
  parseRedistributionProposalJson,
  parseClaimRecommendationJson,
  verifyProposalFreshnessAgainstBoard,
} from "../services/planner.ts";

describe("RVVK planner contract & freshness verification", () => {
  it("validates READY proposal and returns FRESH on matching board versions", () => {
    const raw = JSON.stringify(RVVK_PROPOSAL_FIXTURES.ready_20_30.proposal);
    const parsed = parseRedistributionProposalJson(raw);
    const freshness = verifyProposalFreshnessAgainstBoard(parsed, RITH_REVIEW_BOARD_FIXTURE);

    expect(parsed.status).toBe("READY");
    expect(freshness.status).toBe("FRESH");
    expect(freshness.recomputeRequired).toBe(false);
    expect(isProposalApprovable(parsed, freshness)).toBe(true);
  });

  it("detects STALE_SNAPSHOT when a removed destination request version drifts", () => {
    const proposal = RVVK_PROPOSAL_FIXTURES.removed_destination.proposal;
    const driftedBoard = {
      ...RITH_REVIEW_BOARD_FIXTURE,
      requests: RITH_REVIEW_BOARD_FIXTURE.requests.map((r) =>
        r.id === "A-blanket" ? { ...r, version: 4 } : r,
      ),
    };

    const freshness = verifyProposalFreshnessAgainstBoard(proposal, driftedBoard);
    expect(freshness.status).toBe("STALE_SNAPSHOT");
    expect(freshness.recomputeRequired).toBe(true);
    expect(freshness.changes).toHaveLength(1);
    expect(freshness.changes[0]?.id).toBe("A-blanket");
    expect(freshness.advisory.length).toBeGreaterThan(0);
    expect(isProposalApprovable(proposal, freshness)).toBe(false);
  });

  it("blocks approval for INSUFFICIENT_CAPACITY and LIMIT_EXCEEDED proposals", () => {
    const insufficient = RVVK_PROPOSAL_FIXTURES.insufficient_capacity.proposal;
    const limitExceeded = RVVK_PROPOSAL_FIXTURES.limit_exceeded.proposal;

    const freshMock = {
      status: "FRESH" as const,
      recomputeRequired: false,
      reasons: [],
      advisory: [],
      changes: [],
    };

    expect(insufficient.shortage).toBe(20);
    expect(isProposalApprovable(insufficient, freshMock)).toBe(false);
    expect(limitExceeded.shortage).toBe(0);
    expect(isProposalApprovable(limitExceeded, freshMock)).toBe(false);
  });

  it("rejects malformed proposals per Phase 4a INVALID_PROPOSAL audit rules", () => {
    const bad = JSON.stringify({
      assignmentId: "AS1",
      status: "READY",
      reasons: [],
      stops: [],
      removed: [],
      captured: {
        assignment: ["OTHER", 1],
        bundle: ["B1", 1],
        requests: [],
        involvedRequests: [],
      },
    });
    expect(() => parseRedistributionProposalJson(bad)).toThrow(/INVALID_PROPOSAL/);
  });
});

describe("approval integrity", () => {
  const ready = RVVK_PROPOSAL_FIXTURES.ready_20_30.proposal;
  const removed = RVVK_PROPOSAL_FIXTURES.removed_destination.proposal;

  it("rejects a 25/25 preview paired with a 20/30 write", () => {
    const mismatch = { ...ready, stops: ready.stops.map(s => ({ ...s, quantity: 25, capacity: 30 })) };
    expect(() => parseRedistributionProposalJson(JSON.stringify(mismatch))).toThrow(/INVALID_PROPOSAL/);
    expect(isProposalApprovable(mismatch, verifyProposalFreshnessAgainstBoard(ready, RITH_REVIEW_BOARD_FIXTURE))).toBe(false);
  });

  it.each([ready, removed])("blocks missing captured versions even if the affected list is shortened", p => {
    const incomplete = { ...p, captured: { ...p.captured, requests: p.captured.requests.slice(1), involvedRequests: ["B-blanket"] } };
    expect(() => parseRedistributionProposalJson(JSON.stringify(incomplete))).toThrow(/INVALID_PROPOSAL/);
    expect(verifyProposalFreshnessAgainstBoard(incomplete, RITH_REVIEW_BOARD_FIXTURE).status).toBe("INVALID_PROPOSAL");
  });

  it("rejects duplicate captures, malformed rows and changed write fields", () => {
    const body = ready.requestBody!;
    for (const change of [
      { captured: { ...ready.captured, requests: [...ready.captured.requests, ...ready.captured.requests] } },
      { stops: [null] }, { reasons: [{}] }, { load: 49 }, { noop: true },
      { requestBody: { ...body, expectedVersion: 9 } },
      { requestBody: { ...body, stops: body.stops.map(s => ({ ...s, quantity: 25 })) } },
      { requestBody: { ...body, stops: body.stops.map(s => ({ ...s, expectedRequestVersion: true })) } },
    ]) expect(() => parseRedistributionProposalJson(JSON.stringify({ ...ready, ...change }))).toThrow();
  });

  it("compares actual capacity and outstanding destinations even with matching versions", () => {
    const result = verifyProposalFreshnessAgainstBoard(removed, RITH_REVIEW_BOARD_FIXTURE);
    expect(result.status).toBe("INVALID_PROPOSAL");
    expect(isProposalApprovable(removed, result)).toBe(false);
  });
});

it("validates nested claim preview data before rendering", () => {
  const ok = RVVK_CLAIM_RECOMMENDATION_FIXTURE;
  expect(parseClaimRecommendationJson(JSON.stringify(ok))).toEqual(ok);
  const row = ok.perBundle[0];
  for (const perBundle of [
    [null], [{ ...row, candidates: [null] }],
    [{ ...row, candidates: [{ ...row.candidates[0], rationale: null }] }],
    [{ ...row, candidates: [{ ...row.candidates[0], expectedRequestVersion: 4 }] }],
  ]) expect(() => parseClaimRecommendationJson(JSON.stringify({ ...ok, perBundle }))).toThrow();
});
