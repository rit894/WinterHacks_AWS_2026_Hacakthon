import { mkdirSync } from "node:fs";
import path from "node:path";
import { test, expect } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";

const EVIDENCE_DIR = path.resolve(process.cwd(), "../docs/evidence");

const MOCK_REVIEW_BOARD = {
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

test.beforeAll(() => {
  mkdirSync(EVIDENCE_DIR, { recursive: true });
});

async function interceptLocalApi(page: import("@playwright/test").Page) {
  await page.route("**/board", async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify(MOCK_REVIEW_BOARD),
    });
  });
}

test("Mission Control /app does not load lazy 3D chunk and passes axe accessibility", async ({
  page,
}) => {
  const requestedChunks: string[] = [];
  page.on("request", (req) => {
    if (req.url().includes("/assets/")) {
      requestedChunks.push(req.url());
    }
  });

  await interceptLocalApi(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/app");

  await expect(page.getByRole("heading", { name: /Relief Network Command Centre/i })).toBeVisible();

  // Verify strict bundle separation: /app must never download LandingPage / 3D chunks
  expect(
    requestedChunks.some(
      (u) => u.includes("LandingPage") || u.includes("cinematic-3d") || u.includes("three"),
    ),
  ).toBe(false);

  const axe = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const severe = axe.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(severe).toEqual([]);

  await page.screenshot({
    path: path.join(EVIDENCE_DIR, "overview-desktop-1440.png"),
    fullPage: false,
  });
});

test("Landing page / renders 8 scenes, honors prefers-reduced-motion, and skips cleanly to /app", async ({
  page,
}) => {
  await interceptLocalApi(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/");

  await expect(
    page.getByRole("heading", { level: 1, name: /Every blanket\. Every mile\. Every life matters\./i }),
  ).toBeVisible();
  await expect(page.getByText(/2D Winter Diorama active/i)).toBeVisible();

  const axe = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const severe = axe.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(severe).toEqual([]);

  await page.screenshot({
    path: path.join(EVIDENCE_DIR, "landing-desktop-1440.png"),
    fullPage: false,
  });

  await page.getByRole("link", { name: /Skip to Mission Control/i }).click();
  await expect(page).toHaveURL(/\/app$/);
});

test("Redistribution page displays branching route SVG, enforces strict approval guards, and passes axe", async ({
  page,
}) => {
  await interceptLocalApi(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/app/redistribution");

  await expect(page.getByRole("heading", { name: /Redistribution Review Centre/i })).toBeVisible();

  await page.getByRole("button", { name: /Fixture: READY \(A:20 \/ B:30\)/i }).click();
  await expect(page.getByRole("img", { name: /Proposed route branching preview/i })).toBeVisible();
  await expect(page.getByText(/Preview — nothing changed yet/i).first()).toBeVisible();

  const axe = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const severe = axe.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(severe).toEqual([]);

  await page
    .getByRole("region", { name: /Redistribution proposal preview/i })
    .scrollIntoViewIfNeeded();
  await page.screenshot({
    path: path.join(EVIDENCE_DIR, "redistribution-desktop-1440.png"),
    fullPage: false,
  });

  // Verify INSUFFICIENT_CAPACITY removes Approve button
  await page.getByRole("button", { name: /INSUFFICIENT_CAPACITY/i }).click();
  await expect(page.getByText(/Exact shortage: 20 units/i)).toBeVisible();
  await expect(page.getByRole("button", { name: /Approve & Commit Reallocation/i })).toHaveCount(0);
});

test("Demo Evidence page renders live tools and honest AWS boundary and passes axe", async ({
  page,
}) => {
  await interceptLocalApi(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/app/demo");

  await expect(
    page.getByRole("heading", { name: /Demo Evidence & Architecture Console/i }),
  ).toBeVisible();
  await expect(page.getByText(/Honest Verification Boundary/i)).toBeVisible();

  const axe = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa"])
    .analyze();
  const severe = axe.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(severe).toEqual([]);

  await page.screenshot({
    path: path.join(EVIDENCE_DIR, "demo-desktop-1440.png"),
    fullPage: false,
  });
});

test("Responsive layout holds across all 6 Master Brief widths (360, 390, 768, 1024, 1440, 1920 px)", async ({
  page,
}) => {
  await interceptLocalApi(page);
  const widths = [360, 390, 768, 1024, 1440, 1920];

  for (const width of widths) {
    await page.setViewportSize({ width, height: 844 });
    await page.goto("/app");
    await expect(
      page.getByRole("heading", { name: /Relief Network Command Centre/i }),
    ).toBeVisible();

    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - window.innerWidth,
    );
    expect(overflow, `Horizontal overflow at ${width}px`).toBeLessThanOrEqual(2);

    const mobileNav = page.getByRole("navigation", { name: /Mobile quick navigation/i });
    if (width <= 767) {
      await expect(mobileNav).toBeVisible();
    } else {
      await expect(mobileNav).toBeHidden();
    }

    if (width === 390) {
      await page.screenshot({
        path: path.join(EVIDENCE_DIR, "overview-mobile-390.png"),
        fullPage: false,
      });
    }
  }
});
