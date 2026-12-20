import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import App from "../App.tsx";
import { SessionProvider } from "../app/SessionContext.tsx";
import { RITH_REVIEW_BOARD_FIXTURE } from "../contracts/devFixtures.ts";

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

describe("Mission Control workflows & isolation", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_API_BASE_URL", "http://127.0.0.1:3000");
    vi.stubEnv("VITE_APP_MODE", "local");
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllEnvs();
  });

  it("clears cache and refetches /board with new X-Demo-User when switching roles", async () => {
    const observedHeaders: string[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (_input, init) => {
      const headers = new Headers(init?.headers);
      observedHeaders.push(headers.get("X-Demo-User") ?? "");
      return new Response(JSON.stringify(RITH_REVIEW_BOARD_FIXTURE), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const user = userEvent.setup();
    renderApp("/app");

    await waitFor(() => {
      expect(screen.getByText(/Relief Network Command Centre/i)).toBeInTheDocument();
    });
    expect(observedHeaders).toContain("demo-coordinator");

    const selector = screen.getByLabelText(/X-Demo-User/i);
    await user.selectOptions(selector, "demo-volunteer-1");

    await waitFor(() => {
      expect(screen.getByText(/Volunteer Mission Deck/i)).toBeInTheDocument();
    });
    expect(observedHeaders).toContain("demo-volunteer-1");
  });

  it("blocks Approve button on INSUFFICIENT_CAPACITY and LIMIT_EXCEEDED proposals in Redistribution Centre", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify(RITH_REVIEW_BOARD_FIXTURE), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );

    const user = userEvent.setup();
    renderApp("/app/redistribution");

    await waitFor(() => {
      expect(screen.getByText(/Redistribution Review Centre/i)).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /INSUFFICIENT_CAPACITY/i }));
    expect(screen.getByText(/Exact shortage: 20 units/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve & Commit Reallocation/i })).not.toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /LIMIT_EXCEEDED/i }));
    expect(screen.getByText(/30-Destination Limit Exceeded/i)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve & Commit Reallocation/i })).not.toBeInTheDocument();
  });

  it("disables volunteer pickup when needsReview is true", async () => {
    const reservedNeedsReviewBoard = {
      ...RITH_REVIEW_BOARD_FIXTURE,
      assignments: [
        {
          ...RITH_REVIEW_BOARD_FIXTURE.assignments[0],
          status: "reserved" as const,
          needsReview: true,
        },
      ],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(
      async () =>
        new Response(JSON.stringify(reservedNeedsReviewBoard), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        }),
    );

    const user = userEvent.setup();
    renderApp("/app/assignments");

    await waitFor(() => {
      expect(screen.getByText(/Whole-Bundle Claims & Active Runs/i)).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText(/X-Demo-User/i), "demo-volunteer-1");

    const pickupBtn = await screen.findByRole("button", {
      name: /Pickup blocked \(under review\)/i,
    });
    expect(pickupBtn).toBeDisabled();
  });

  it("blocks shelter manager receipts exceeding outstanding quantity and preserves confirmed receipt", async () => {
    const readyTransitBoard = {
      ...RITH_REVIEW_BOARD_FIXTURE,
      assignments: [
        {
          ...RITH_REVIEW_BOARD_FIXTURE.assignments[0],
          needsReview: false,
          stops: [{ requestId: "A-blanket", quantity: 20, delivered: 0 }],
        },
      ],
    };

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/receive")) {
        return new Response(
          JSON.stringify({
            assignment: {
              ...readyTransitBoard.assignments[0],
              version: 4,
              stops: [{ requestId: "A-blanket", quantity: 20, delivered: 20 }],
            },
            receipt: {
              id: "receipt-a-1",
              assignmentId: "AS1",
              requestId: "A-blanket",
              receivedBy: "demo-manager-A",
              quantity: 20,
              receivedAt: "2026-12-20T10:00:00Z",
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify(readyTransitBoard), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });

    const user = userEvent.setup();
    renderApp("/app/shelters");

    await waitFor(() => {
      expect(screen.getByText(/Shelter Demand Monitoring/i)).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText(/X-Demo-User/i), "demo-manager-a");

    const qtyInput = await screen.findByLabelText(/Received Quantity/i);
    await user.clear(qtyInput);
    await user.type(qtyInput, "25");

    expect(screen.getByText(/cannot exceed outstanding/i)).toBeInTheDocument();
    const confirmBtn = screen.getByRole("button", { name: /Confirm full receipt/i });
    expect(confirmBtn).toBeDisabled();

    await user.clear(qtyInput);
    await user.type(qtyInput, "20");
    await user.click(screen.getByRole("button", { name: /Confirm full receipt \(20\)/i }));

    await waitFor(() => {
      expect(screen.getByText("receipt-a-1")).toBeInTheDocument();
    });
  });

  it("renders lazy-loaded 8-scene landing page with WebGL fallback and Skip to Mission Control", async () => {
    renderApp("/");

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { level: 1, name: /Every blanket\. Every mile\. Every life matters\./i }),
      ).toBeInTheDocument();
    });
    expect(screen.getByRole("link", { name: /Skip to Mission Control/i })).toHaveAttribute(
      "href",
      "/app",
    );
    expect(screen.getByText(/2D Winter Diorama active/i)).toBeInTheDocument();
  });
});
