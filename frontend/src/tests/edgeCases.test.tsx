import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import App from "../App.tsx";
import { SessionProvider } from "../app/SessionContext.tsx";
import {
  RITH_REVIEW_BOARD_FIXTURE,
  RITH_SEED_BOARD_FIXTURE,
} from "../contracts/devFixtures.ts";

function renderApp(initialPath: string) {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <SessionProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <App />
        </MemoryRouter>
      </SessionProvider>
    </QueryClientProvider>,
  );
}

describe("Master Brief §23 edge-case workflows", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_API_BASE_URL", "http://127.0.0.1:3000");
    vi.stubEnv("VITE_APP_MODE", "local");
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  it("handles HTTP 409 competing volunteer claim conflict and refreshes board", async () => {
    let boardCalls = 0;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/claim")) {
        return new Response(
          JSON.stringify({
            code: "conflict",
            message: "State changed. Refresh and review the current version.",
          }),
          { status: 409, headers: { "Content-Type": "application/json" } },
        );
      }
      boardCalls += 1;
      return new Response(JSON.stringify(RITH_SEED_BOARD_FIXTURE), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const user = userEvent.setup();
    renderApp("/app/assignments");

    await waitFor(() => {
      expect(screen.getByText(/Whole-Bundle Claims & Active Runs/i)).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText(/X-Demo-User/i), "demo-volunteer-1");
    const claimBtn = await screen.findByRole("button", { name: /Claim entire bundle/i });
    const callsBeforeClaim = boardCalls;

    await user.click(claimBtn);

    await waitFor(() => {
      expect(screen.getByText(/Conflict or stale state \(409\)/i)).toBeInTheDocument();
    });
    expect(boardCalls).toBeGreaterThan(callsBeforeClaim);
  });

  it("preserves exact Idempotency-Key on HTTP 503 uncertain outcome and retries safely", async () => {
    const observedKeys: string[] = [];
    let bundleAttempt = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/bundles")) {
        const headers = new Headers(init?.headers);
        observedKeys.push(headers.get("Idempotency-Key") ?? "");
        bundleAttempt += 1;
        if (bundleAttempt === 1) {
          return new Response(
            JSON.stringify({ code: "unavailable", message: "Temporary failure." }),
            { status: 503, headers: { "Content-Type": "application/json" } },
          );
        }
        return new Response(
          JSON.stringify({
            id: "B2",
            pointId: "C1",
            item: "blanket",
            quantity: 25,
            status: "available",
            version: 1,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(RITH_SEED_BOARD_FIXTURE), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const user = userEvent.setup();
    renderApp("/app/inventory");

    const submitBtn = await screen.findByRole("button", { name: /Register Bundle/i });
    await user.click(submitBtn);

    const retryBtn = await screen.findByRole("button", { name: /Retry exact key/i });
    expect(screen.getByText(/Outcome uncertain — safe idempotent retry preserved/i)).toBeInTheDocument();

    await user.click(retryBtn);

    await waitFor(() => {
      expect(screen.queryByRole("button", { name: /Retry exact key/i })).not.toBeInTheDocument();
    });

    expect(observedKeys).toHaveLength(2);
    expect(observedKeys[0]).toBeTruthy();
    expect(observedKeys[1]).toBe(observedKeys[0]);
  });

  it("allows shelter manager zero-target PATCH update when delivered is 0", async () => {
    let sentPatchBody: Record<string, unknown> | null = null;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.includes("/requests/") && init?.method === "PATCH") {
        sentPatchBody = JSON.parse(String(init.body)) as Record<string, unknown>;
        return new Response(
          JSON.stringify({
            id: "A-blanket",
            shelterId: "A",
            item: "blanket",
            target: 0,
            allocated: 50,
            delivered: 0,
            urgency: "high",
            version: 4,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(
        JSON.stringify({
          ...RITH_REVIEW_BOARD_FIXTURE,
          requests: RITH_REVIEW_BOARD_FIXTURE.requests.filter((r) => r.shelterId === "A"),
        }),
        {
          status: 200,
          headers: { "Content-Type": "application/json" },
        },
      );
    });

    const user = userEvent.setup();
    renderApp("/app/shelters");

    await waitFor(() => {
      expect(screen.getByText(/Shelter Demand Monitoring/i)).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText(/X-Demo-User/i), "demo-manager-a");

    const targetInput = await screen.findByLabelText(/New Target \(min 0\)/i);
    await user.clear(targetInput);
    await user.type(targetInput, "0");

    const patchBtn = screen.getByRole("button", { name: /Update Need \(PATCH\)/i });
    await user.click(patchBtn);

    await waitFor(() => {
      expect(screen.getByText(/flagged affected routes for coordinator review/i)).toBeInTheDocument();
    });
    expect(sentPatchBody).toEqual({ target: 0, expectedVersion: 3 });
  });

  it("supports coordinator pre-pickup cancellation via POST /assignments/{id}/cancel", async () => {
    let cancelCalled = false;
    const reservedBoard = {
      ...RITH_REVIEW_BOARD_FIXTURE,
      assignments: [
        {
          ...RITH_REVIEW_BOARD_FIXTURE.assignments[0],
          status: "reserved" as const,
          needsReview: false,
          version: 1,
        },
      ],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/cancel")) {
        cancelCalled = true;
        return new Response(
          JSON.stringify({
            ...reservedBoard.assignments[0],
            status: "cancelled",
            version: 2,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(reservedBoard), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const user = userEvent.setup();
    renderApp("/app/assignments");

    const cancelBtn = await screen.findByRole("button", {
      name: /Cancel pre-pickup reservation/i,
    });
    await user.click(cancelBtn);

    await waitFor(() => {
      expect(screen.getByText(/cancelled before pickup/i)).toBeInTheDocument();
    });
    expect(cancelCalled).toBe(true);
  });
});
