import { expect, it } from "vitest";
import { sampleBoard, steps } from "../app/walkthrough";
import { RVVK_PROPOSAL_FIXTURES } from "../contracts/devFixtures";
import { parseRedistributionProposalJson } from "../services/planner";

it("conserves all blankets across the walkthrough, replay and reset", () => {
  steps.forEach((_, index) => {
    const board = sampleBoard(index);
    const row = board.inventory[0];
    expect(row.available + row.reserved + row.inTransit + row.delivered).toBe(50);
    expect(board.requests.reduce((n, r) => n + r.allocated, 0)).toBe(row.reserved + row.inTransit);
    expect(board.requests.reduce((n, r) => n + r.delivered, 0)).toBe(row.delivered);
  });
  expect(sampleBoard(3).assignments[0].needsReview).toBe(true);
  expect(sampleBoard(7)).toEqual(sampleBoard(6));
  expect(sampleBoard(0).inventory[0].available).toBe(50);
});

it("blocks removed stops with missing or inconsistent versions", () => {
  const p = RVVK_PROPOSAL_FIXTURES.removed_destination.proposal;
  expect(parseRedistributionProposalJson(JSON.stringify(p)).status).toBe("READY");
  for (const removedVersions of [undefined, { "A-blanket": 4 }]) {
    const requestBody = { ...p.requestBody, removedVersions };
    expect(() => parseRedistributionProposalJson(JSON.stringify({ ...p, requestBody }))).toThrow();
  }
});
