> Historical workstream notes. See the [integrated release](RELEASE.md) and [launcher instructions](../README.md) for current status. Automatic preview is now available with `-WithFrontend`.

# MNSS Frontend Progress

Working branch: `mnss`.
Teammate baselines inspected: `rith@073e955`, `RVVK@2a35a65`, `main@eb605f0`.

## M0 — VERIFIED
Inspected `main`, `mnss`, `rith`, and `RVVK`. Kept `mnss` as the sole frontend branch; no teammate branches modified and no independent edits to `openapi.yaml`.

## M1 — APPROVED (1 open team sign-off: Rith animation references)
Miniature winter-world direction (`Direction B` hybrid with atmospheric lighting and Scene 6 network transition) and eight-scene storyboard documented in `docs/MNSS_DESIGN_RESEARCH.md` and `docs/DESIGN_SYSTEM.md`; moodboard in `assets/warmroute-m1-moodboard-triptych.png`.

## M2 — VERIFIED
Verified baseline `npm install`, `npm run typecheck`, `npm run lint`, and `npm run build` on `mnss`. Configured `vite.config.ts` on `localhost:5173` matching Rith's CORS allowlist.

## M3 — IMPLEMENTED & AUTOMATED-VERIFIED (Live R7 Windows backend run pending)
* Typed OpenAPI contracts (`src/contracts/api.ts`) and centralized API client (`src/services/api.ts`) for all 9 routes.
* Strict local `X-Demo-User` vs production in-memory Cognito `Authorization: Bearer` separation; TanStack Query cache cleared on role switch.
* Pre-send `Idempotency-Key` attempt tracking with exact-key retry on `503`/timeout (`UncertainAttemptsBar`).
* All 3 role workspaces + verified §23 edge cases (`409` claim conflict recovery, `503` uncertain retry, zero-target `PATCH`, pre-pickup cancel, receipt cap & persistent confirmation log).

## M4 — IMPLEMENTED & AUTOMATED-VERIFIED (Live transport pending Rith + Vamsi sign-off)
* Typed RVVK planner validation (including Phase 4a `INVALID_PROPOSAL`), CLI JSON import, optional loopback-only `VITE_PLANNER_BASE_URL` preview adapter, and explicitly labelled RVVK example fixtures.
* Side-by-side branching route SVG (`Current Committed Route` vs `Proposed Route Preview`), strict `Preview — nothing changed yet` gating blocking `INSUFFICIENT_CAPACITY`, `LIMIT_EXCEEDED`, and `STALE_SNAPSHOT`, and pre-approval coordinator `/board` freshness check including removed destinations.

## M5 — IMPLEMENTED & FALLBACK/LAZY-CHUNK VERIFIED (Live GPU WebGL FPS check pending)
* Route-split, lazy-loaded 8-scene winter world at `/` (`LandingPage.tsx`, `WinterWorldCanvas.tsx`, `ExperienceFallback.tsx`).
* Verified in real headless Chrome via Playwright that `/app` never downloads the lazy `LandingPage` 3D chunk, and that `prefers-reduced-motion: reduce` activates the 2D SVG diorama cleanly.

## M6 — IMPLEMENTED & RESPONSIVE/ACCESSIBILITY VERIFIED (Live Lighthouse pending)
* Locally bundled `@fontsource` typography (`Space Grotesk`, `Inter`, `IBM Plex Mono`), Recharts live snapshot analytics, branching redistribution SVG, and role-aware mobile bottom navigation bar (`<= 767px`).
* Verified zero horizontal overflow across all 6 Master Brief widths (`360, 390, 768, 1024, 1440, 1920 px`) and **0 critical / 0 serious WCAG 2.1 AA axe-core violations** via Playwright.

## M7 — IMPLEMENTED (Live R7 observed sequence against Rith backend pending)
* `DemoEvidencePage` (`/app/demo`): live simultaneous volunteer claim runner (`demo-volunteer-1` vs `demo-volunteer-2`), scripted 50-blanket conservation table vs observed totals, exact-key receipt replay verifier, and honest local vs intended AWS architecture boundary.

## M8 — VERIFIED (Automated suite); Live GPU/Lighthouse/R7 pending
* `npm run typecheck` — PASSED (0 errors)
* `npm run lint` — PASSED (0 errors, 0 warnings)
* `npm run test` — PASSED (**19/19** Vitest + RTL tests across 4 files)
* `npm run build` — PASSED (isolated lazy `LandingPage` 3D chunk verified)
* `npm run test:e2e` — PASSED (**5/5** Playwright Chrome E2E + `@axe-core/playwright` + 6-viewport checks)

## M9 — IMPLEMENTED (Live demo recording pending Windows R7 session)
* Updated all required docs (`MNSS_PROGRESS.md`, `FRONTEND_ARCHITECTURE.md`, `FRONTEND_TEST_MATRIX.md`, `FRONTEND_HANDOFF.md`, `ASSET_LICENSES.md`).
* Added `frontend/amplify.yml` and `frontend/public/_redirects` static SPA deployment config (no AWS resources provisioned).
* Captured 5 real desktop (`1440px`) and mobile (`390px`) screenshots in `docs/evidence/`.
