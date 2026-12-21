import { publicDemo, sampleBoard, useStep } from "../app/walkthrough";
import { useQuery } from "@tanstack/react-query";
import type { Board } from "../contracts/api.ts";
import {
  RITH_REVIEW_BOARD_FIXTURE,
  RITH_SEED_BOARD_FIXTURE,
} from "../contracts/devFixtures.ts";
import { getBoard } from "../services/api.ts";
import { useSession } from "../app/useSession.ts";

function scopeFixtureForSession(
  fixture: Board,
  role: "coordinator" | "volunteer" | "shelter_manager",
  subject: string,
  shelterIds: readonly string[],
): Board {
  if (role === "coordinator") {
    return fixture;
  }
  if (role === "shelter_manager") {
    const requests = fixture.requests.filter((r) => shelterIds.includes(r.shelterId));
    const places = fixture.places.filter((p) => shelterIds.includes(p.id));
    const reqItem = new Map(requests.map((r) => [r.id, r.item]));
    const totals = {
      blanket: { item: "blanket" as const, available: 0, reserved: 0, inTransit: 0, delivered: 0 },
      jacket: { item: "jacket" as const, available: 0, reserved: 0, inTransit: 0, delivered: 0 },
    };
    for (const req of requests) {
      totals[req.item].delivered += req.delivered;
    }
    const assignments = fixture.assignments
      .map((a) => {
        const stops = a.stops.filter((s) => reqItem.has(s.requestId));
        if (stops.length === 0) return null;
        for (const s of stops) {
          const item = reqItem.get(s.requestId)!;
          const outstanding = Math.max(0, s.quantity - s.delivered);
          if (a.status === "reserved") totals[item].reserved += outstanding;
          else if (a.status === "in_transit") totals[item].inTransit += outstanding;
        }
        return { ...a, volunteerId: "redacted", stops };
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);
    return {
      places,
      bundles: [],
      requests,
      assignments,
      inventory: [totals.blanket, totals.jacket],
    };
  }

  // Volunteer scope
  const assignments = fixture.assignments.filter((a) => a.volunteerId === subject);
  const ownBundleIds = new Set(assignments.map((a) => a.bundleId));
  const destRequestIds = new Set(assignments.flatMap((a) => a.stops.map((s) => s.requestId)));
  const bundles = fixture.bundles.filter(
    (b) => b.status === "available" || ownBundleIds.has(b.id),
  );
  const requests = fixture.requests.filter(
    (r) => r.target > r.allocated + r.delivered || destRequestIds.has(r.id),
  );
  return {
    places: fixture.places,
    bundles,
    requests,
    assignments,
    inventory: fixture.inventory,
  };
}

export function useBoard() {
  const { session, identityKey, role, dataSourceMode } = useSession();

  const step = useStep();
  const query = useQuery<Board>({
    queryKey: ["board", identityKey, dataSourceMode, step],
    // Render the simulated step and its dashboard totals in the same paint.
    initialData: publicDemo ? () => scopeFixtureForSession(
      sampleBoard(step), role, session.localIdentity.subject, session.localIdentity.shelterIds,
    ) : undefined,
    staleTime: publicDemo ? Infinity : 0,
    queryFn: ({ signal }) => {
      if (dataSourceMode === "seed_fixture") {
        return Promise.resolve(
          scopeFixtureForSession(
            publicDemo ? sampleBoard(step) : RITH_SEED_BOARD_FIXTURE,
            role,
            session.localIdentity.subject,
            session.localIdentity.shelterIds,
          ),
        );
      }
      if (dataSourceMode === "review_fixture") {
        return Promise.resolve(
          scopeFixtureForSession(
            RITH_REVIEW_BOARD_FIXTURE,
            role,
            session.localIdentity.subject,
            session.localIdentity.shelterIds,
          ),
        );
      }
      return getBoard(session, signal);
    },
    retry: dataSourceMode === "live" ? 1 : false,
  });

  return {
    ...query,
    isFixtureMode: dataSourceMode !== "live",
  };
}
