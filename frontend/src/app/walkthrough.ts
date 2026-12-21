import { useSyncExternalStore } from "react";
import type { Board } from "../contracts/api";
import { RITH_SEED_BOARD_FIXTURE as seed } from "../contracts/devFixtures";

export const publicDemo = import.meta.env.VITE_USE_HASH_ROUTER === "1";
export const steps = [
  ["50 blankets at campus", "Two volunteers see one bundle. Try both claims together.", "Race two claims"],
  ["One winner", "Volunteer 1 reserves all 50. Volunteer 2 gets a conflict and refreshes.", "Confirm pickup"],
  ["50 on the road", "Shelter A now needs only 20. Change its target without losing any stock.", "Reduce A to 20"],
  ["Review required", "Receipt is paused. The suggested route sends 20 to A and 30 to B.", "Approve 20 / 30 split"],
  ["New route approved", "Both deliveries are still outstanding. Confirm the first handoff.", "Receive 20 at A"],
  ["20 delivered, 30 in transit", "Only Shelter B's share is still on the road.", "Receive 30 at B"],
  ["All 50 delivered", "What if the last confirmation was lost? Repeat it with the same key.", "Replay last receipt"],
  ["No duplicate delivery", "Two receipts account for all 50 blankets. Explore the dashboard or start again.", ""],
];
let index = 0;
const listeners = new Set<() => void>();
function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}
export const useStep = () => useSyncExternalStore(subscribe, () => index);
export function move(next: number) {
  index = next;
  listeners.forEach(fn => fn());
}

export function sampleBoard(step: number): Board {
  if (!step) return seed;
  const split = step >= 4;
  const done = step >= 6;
  const delivered = done ? 50 : step === 5 ? 20 : 0;
  const status = step === 1 ? "reserved" : "in_transit";
  return {
    places: seed.places,
    bundles: [{ ...seed.bundles[0], status: done ? "delivered" : status, version: Math.min(step, 2) + 1 + Number(step >= 5) + Number(done) }],
    requests: [
      { ...seed.requests[0], target: step >= 3 ? 20 : 50, allocated: step >= 5 ? 0 : split ? 20 : 50,
        delivered: step >= 5 ? 20 : 0, version: 2 + Number(step >= 3) + Number(split) + Number(step >= 5) },
      { ...seed.requests[1], allocated: split && !done ? 30 : 0, delivered: done ? 30 : 0, version: 1 + Number(split) + Number(done) },
    ],
    assignments: done ? [] : [{
      id: "AS1", bundleId: "B1", volunteerId: "demo-v1", status, version: step, needsReview: step === 3,
      stops: split ? [{ requestId: "A-blanket", quantity: 20, delivered }, { requestId: "B-blanket", quantity: 30, delivered: 0 }]
        : [{ requestId: "A-blanket", quantity: 50, delivered: 0 }],
    }],
    inventory: [{ item: "blanket", available: 0, reserved: step === 1 ? 50 : 0,
      inTransit: step === 1 ? 0 : 50 - delivered, delivered }, seed.inventory[1]],
  };
}
