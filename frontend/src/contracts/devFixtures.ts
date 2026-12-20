/**
 * Explicitly labelled development fixtures mirrored verbatim from teammate branches:
 * - `rith`: `examples/board.json`
 * - `RVVK`: `docs/planner_examples/*.json`
 *
 * NEVER render these as live API evidence. Every UI surface displaying them must
 * clearly badge them as "DEVELOPMENT FIXTURE — NOT LIVE DATA".
 */

import type { Board } from "./api.ts";
import type {
  ClaimRecommendationResult,
  FreshnessResult,
  RedistributionProposal,
} from "./planner.ts";

export const RITH_SEED_BOARD_FIXTURE: Board = {
  places: [
    { id: "C1", name: "Fictional Campus", role: "collection" },
    { id: "A", name: "Fictional Shelter A", role: "shelter" },
    { id: "B", name: "Fictional Shelter B", role: "shelter" },
  ],
  bundles: [
    {
      id: "B1",
      pointId: "C1",
      item: "blanket",
      quantity: 50,
      status: "available",
      version: 1,
    },
  ],
  requests: [
    {
      id: "A-blanket",
      shelterId: "A",
      item: "blanket",
      target: 50,
      allocated: 0,
      delivered: 0,
      urgency: "high",
      version: 1,
    },
    {
      id: "B-blanket",
      shelterId: "B",
      item: "blanket",
      target: 30,
      allocated: 0,
      delivered: 0,
      urgency: "normal",
      version: 1,
    },
  ],
  assignments: [],
  inventory: [
    { item: "blanket", available: 50, reserved: 0, inTransit: 0, delivered: 0 },
    { item: "jacket", available: 0, reserved: 0, inTransit: 0, delivered: 0 },
  ],
};

export const RITH_REVIEW_BOARD_FIXTURE: Board = {
  places: RITH_SEED_BOARD_FIXTURE.places,
  bundles: [
    {
      id: "B1",
      pointId: "C1",
      item: "blanket",
      quantity: 50,
      status: "in_transit",
      version: 3,
    },
  ],
  requests: [
    {
      id: "A-blanket",
      shelterId: "A",
      item: "blanket",
      target: 20,
      allocated: 50,
      delivered: 0,
      urgency: "high",
      version: 3,
    },
    {
      id: "B-blanket",
      shelterId: "B",
      item: "blanket",
      target: 30,
      allocated: 0,
      delivered: 0,
      urgency: "normal",
      version: 1,
    },
  ],
  assignments: [
    {
      id: "AS1",
      bundleId: "B1",
      volunteerId: "demo-v1",
      status: "in_transit",
      needsReview: true,
      version: 3,
      stops: [{ requestId: "A-blanket", quantity: 50, delivered: 0 }],
    },
  ],
  inventory: [
    { item: "blanket", available: 0, reserved: 0, inTransit: 50, delivered: 0 },
    { item: "jacket", available: 0, reserved: 0, inTransit: 0, delivered: 0 },
  ],
};

export const RVVK_PROPOSAL_FIXTURES: Readonly<Record<string, { label: string; description: string; proposal: RedistributionProposal }>> = {
  ready_20_30: {
    label: "RVVK Fixture · READY (A: 20 / B: 30)",
    description: "Mirrors RVVK docs/planner_examples/redistribute_ready_20_30.json",
    proposal: {
      assignmentId: "AS1",
      captured: {
        assignment: ["AS1", 3],
        bundle: ["B1", 3],
        involvedRequests: ["A-blanket", "B-blanket"],
        requests: [
          ["A-blanket", 3],
          ["B-blanket", 1],
        ],
      },
      inputFingerprint: "213245067cfae013b658f471ff15d54f1533d2aa8379dbfcd9bc827cf6f5ea11",
      intentFingerprint: "f58bf3b1fc4d867ffc8a30a6a3acceb60c20b40d3e7586eb1fa974e527d44244",
      load: 50,
      noop: false,
      reasons: ["Ready: full load 50 placed across 2 stop(s)."],
      removed: [],
      requestBody: {
        expectedVersion: 3,
        stops: [
          { expectedRequestVersion: 3, quantity: 20, requestId: "A-blanket" },
          { expectedRequestVersion: 1, quantity: 30, requestId: "B-blanket" },
        ],
      },
      shortage: 0,
      status: "READY",
      stops: [
        {
          capacity: 20,
          expectedRequestVersion: 3,
          previousOutstanding: 50,
          quantity: 20,
          rationale: "Allocated 20 of capacity 20 (retained; urgency high)",
          requestId: "A-blanket",
          retained: true,
        },
        {
          capacity: 30,
          expectedRequestVersion: 1,
          previousOutstanding: 0,
          quantity: 30,
          rationale: "Allocated 30 of capacity 30 (new; urgency normal)",
          requestId: "B-blanket",
          retained: false,
        },
      ],
      unplaced: 0,
    },
  },
  insufficient_capacity: {
    label: "RVVK Fixture · INSUFFICIENT_CAPACITY (Shortage 20)",
    description: "Mirrors RVVK docs/planner_examples/redistribute_insufficient.json",
    proposal: {
      assignmentId: "AS1",
      captured: {
        assignment: ["AS1", 3],
        bundle: ["B1", 3],
        involvedRequests: ["A-blanket", "B-blanket"],
        requests: [
          ["A-blanket", 3],
          ["B-blanket", 1],
        ],
      },
      inputFingerprint: "0da94a395b28822b18a4216c73008a893e1da052809a23dc0705d30927bf763a",
      intentFingerprint: null,
      load: 50,
      noop: false,
      reasons: [
        "Shortage of 20 out of load 50 (30 placed).",
        "Insufficient capacity for load 50: placed 30, shortage 20",
      ],
      removed: [
        {
          previousOutstanding: 50,
          reason: "capacity_zero_or_reassigned",
          requestId: "A-blanket",
          version: 3,
        },
      ],
      shortage: 20,
      status: "INSUFFICIENT_CAPACITY",
      stops: [
        {
          capacity: 30,
          expectedRequestVersion: 1,
          previousOutstanding: 0,
          quantity: 30,
          rationale: "Allocated 30 of capacity 30 (new; urgency normal)",
          requestId: "B-blanket",
          retained: false,
        },
      ],
      unplaced: 20,
    },
  },
  limit_exceeded: {
    label: "RVVK Fixture · LIMIT_EXCEEDED (>30 destinations)",
    description: "Mirrors RVVK docs/planner_examples/redistribute_limit_exceeded.json",
    proposal: {
      assignmentId: "AS1",
      captured: {
        assignment: ["AS1", 2],
        bundle: ["B1", 2],
        involvedRequests: ["OLD", "N00", "N01"],
        requests: [
          ["OLD", 1],
          ["N00", 1],
          ["N01", 1],
        ],
      },
      inputFingerprint: "6f10685385476cbf0e710326ab761e29829389d76c47f2556cea9da559ce8f7c",
      intentFingerprint: null,
      load: 30,
      noop: false,
      reasons: [
        "Backend limit exceeded for load 30: capacity exists within the board, but the plan exceeds the allowed destination count.",
        "Sufficient capacity (30 >= 30), but plan exceeds backend stop limits (old+new<=30, history+new<=30)",
      ],
      removed: [
        {
          previousOutstanding: 30,
          reason: "capacity_zero_or_reassigned",
          requestId: "OLD",
          version: 1,
        },
      ],
      shortage: 0,
      status: "LIMIT_EXCEEDED",
      stops: [
        {
          capacity: 1,
          expectedRequestVersion: 1,
          previousOutstanding: 0,
          quantity: 1,
          rationale: "Allocated 1 of capacity 1 (new; urgency normal)",
          requestId: "N00",
          retained: false,
        },
      ],
      unplaced: 0,
    },
  },
  removed_destination: {
    label: "RVVK Fixture · READY with Removed Destination (A -> 0, B -> 50)",
    description: "Mirrors RVVK docs/planner_examples/proposal_removed_dest.json",
    proposal: {
      assignmentId: "AS1",
      captured: {
        assignment: ["AS1", 3],
        bundle: ["B1", 3],
        involvedRequests: ["A-blanket", "B-blanket"],
        requests: [
          ["A-blanket", 3],
          ["B-blanket", 1],
        ],
      },
      inputFingerprint: "1a25951cccb36ec994f5753a2849123910607d503814ec11a7919554a0d0dadf",
      intentFingerprint: "8959a8c0a7dc8e7c25053c8d9f98a0ff3fe085735d46e18b59d3d2ea84baf13c",
      load: 50,
      noop: false,
      reasons: ["Ready: full load 50 placed across 1 stop(s)."],
      removed: [
        {
          previousOutstanding: 50,
          reason: "capacity_zero_or_reassigned",
          requestId: "A-blanket",
          version: 3,
        },
      ],
      requestBody: {
        expectedVersion: 3,
        stops: [{ expectedRequestVersion: 1, quantity: 50, requestId: "B-blanket" }],
      },
      shortage: 0,
      status: "READY",
      stops: [
        {
          capacity: 50,
          expectedRequestVersion: 1,
          previousOutstanding: 0,
          quantity: 50,
          rationale: "Allocated 50 of capacity 50 (new; urgency normal)",
          requestId: "B-blanket",
          retained: false,
        },
      ],
      unplaced: 0,
    },
  },
};

export const RVVK_STALE_FRESHNESS_FIXTURE: FreshnessResult = {
  advisory: [],
  captured: {
    assignment: ["AS1", 3],
    bundle: ["B1", 3],
    involvedRequests: ["A-blanket", "B-blanket"],
    requests: [
      ["A-blanket", 3],
      ["B-blanket", 1],
    ],
  },
  changes: [
    {
      actualVersion: 4,
      detail: "Version changed",
      entity: "request",
      expectedVersion: 3,
      id: "A-blanket",
    },
  ],
  inputFingerprint: "f5f34cbf8e27afa4eed8b7e5ad1441b5f30817bad2388ca9b4b53171eb6bf814",
  intentFingerprint: "8959a8c0a7dc8e7c25053c8d9f98a0ff3fe085735d46e18b59d3d2ea84baf13c",
  reasons: ["request A-blanket: Version changed"],
  recomputeRequired: true,
  status: "STALE_SNAPSHOT",
};

export const RVVK_CLAIM_RECOMMENDATION_FIXTURE: ClaimRecommendationResult = {
  captured: {
    bundles: [["B1", 1]],
    requests: [["A-blanket", 1]],
  },
  inputFingerprint: "613261af9305c0fd47635378b64ee495a9f6402a06ee6cd13098fe57abb15eab",
  intentFingerprint: "45e261c61ec4946a9ef43dbb6dc42be30311cfde6d9393b8c27a9d27aadb2d5f",
  perBundle: [
    {
      bundleId: "B1",
      candidates: [
        {
          body: {
            expectedBundleVersion: 1,
            expectedRequestVersion: 1,
            requestId: "A-blanket",
          },
          bundleId: "B1",
          expectedBundleVersion: 1,
          expectedRequestVersion: 1,
          openNeed: 50,
          quantity: 50,
          rank: 1,
          rationale: ["Fits whole bundle (50 of open need 50); urgency high; slack 0"],
          requestId: "A-blanket",
          slack: 0,
          urgency: "high",
        },
      ],
    },
  ],
  reasons: [],
  requestBody: {
    expectedBundleVersion: 1,
    expectedRequestVersion: 1,
    requestId: "A-blanket",
  },
  skipped: [],
  status: "READY",
};
