# WarmRoute Frontend Architecture

**Branch:** `mnss` · **Stack:** React 18, Vite 6, strict TypeScript (`verbatimModuleSyntax`), Tailwind CSS, TanStack Query v5, React Router v6, Recharts, Three.js / React Three Fiber / Drei, GSAP ScrollTrigger, Vitest + React Testing Library.

## 1. Directory & Module Boundaries

```text
frontend/src/
├── app/
│   └── SessionContext.tsx         # Identity session, cache isolation, idempotency registry, receipt log
├── components/
│   ├── feedback/                  # LoadingPanel, BoardErrorPanel, FixtureModeBanner, UncertainAttemptsBar
│   ├── layout/                    # MissionControlShell (desktop sidebar + top bar + mobile drawer)
│   └── ui/                        # StatusBadge, NeedsReviewBanner, RoleBadge, TimestampLabel
├── contracts/
│   ├── api.ts                     # Exact OpenAPI schemas derived from rith/openapi.yaml (9 operations)
│   ├── planner.ts                 # Exact RVVK planner schemas derived from RVVK/docs/PLANNER_CONTRACT.md
│   └── devFixtures.ts             # Explicitly labelled mirrored rith & RVVK fixtures (opt-in offline UI preview)
├── experience/                    # Strictly lazy-loaded via React.lazy() at route /
│   ├── LandingPage.tsx            # 8-scene reversible storyboard with GSAP ScrollTrigger + immediate skip CTA
│   ├── scenes/WinterWorldCanvas.tsx # Persistent R3F miniature winter world, Catmull-Rom rig, instanced trees/snow
│   └── fallback/ExperienceFallback.tsx # 2D SVG diorama for WebGL fallback & prefers-reduced-motion
├── features/
│   ├── coordinator/OverviewPage.tsx    # Role-aware overview, per-item conservation cards, Recharts, abstract network
│   ├── inventory/InventoryPage.tsx     # Blanket/jacket totals + Coordinator POST /bundles
│   ├── assignments/AssignmentsPage.tsx # Volunteer whole-bundle claim, RVVK claim preview, pickup, pre-pickup cancel
│   ├── planner/RedistributionPage.tsx  # RVVK redistribution preview, freshness check, coordinator approval
│   ├── shelters/SheltersPage.tsx       # Create request, PATCH need down to delivered floor, partial/full receipts
│   └── demo/DemoEvidencePage.tsx       # Parallel claim-race runner, conservation table, receipt replay, honest AWS scope
├── hooks/
│   └── useBoard.ts                # Identity-keyed TanStack Query hook with explicit opt-in offline fixture preview
├── services/
│   ├── api.ts                     # Centralized typed HTTP transport for all 9 OpenAPI routes + error classification
│   ├── auth.ts                    # Strict local X-Demo-User vs production in-memory Cognito Bearer isolation
│   ├── idempotency.ts             # Pre-send Idempotency-Key attempt retention & bounded-backoff safe retries
│   └── planner.ts                 # RVVK CLI JSON validation, loopback-only adapter hook, pre-approval freshness check
└── tests/                         # Vitest + React Testing Library test suite
```

## 2. Core Engineering Guardrails

1. **Zero client-side recreation of backend rules:** No optimistic inventory transfers, no fabricated live stock, no invented edits/deletes on bundles. Every operational total is rendered directly from `GET /board` (or explicitly badged `DEVELOPMENT FIXTURE PREVIEW` when opted in offline).
2. **Strict auth & cache isolation:**
   * Local mode (`VITE_APP_MODE=local`) sends `X-Demo-User` (`demo-coordinator`, `demo-volunteer-1`, `demo-volunteer-2`, `demo-manager-a`, `demo-manager-b`) and **never** sends `Authorization`.
   * Production mode (`VITE_APP_MODE=production`) sends an in-memory `Authorization: Bearer <token>` and **never** sends `X-Demo-User`. No credentials or tokens are ever placed in Vite `.env` files.
   * Switching identities cancels in-flight queries (`queryClient.cancelQueries()`) and clears the entire cache (`queryClient.clear()`) before refetching `/board`.
3. **Idempotent mutation safety:** Every `POST`/`PATCH` retains `{ identityId, method, path, payload, idempotencyKey }` (never credentials) before sending. On HTTP `503`, timeout, or lost network response, `UncertainAttemptsBar` preserves the exact key and payload for safe retry without generating a duplicate key.
4. **Advisory planner & pre-approval freshness:** Planner proposals always render as read-only previews (`Preview — nothing changed yet`). Approval is disabled for `INSUFFICIENT_CAPACITY` (showing exact shortage), `LIMIT_EXCEEDED` (distinguished from shortage), `STALE_SNAPSHOT`, missing `requestBody`, or non-`FRESH` checks. Before submitting `POST /assignments/{id}/reallocate`, the frontend fetches a fresh coordinator `GET /board` and verifies `captured.assignment`, `captured.bundle`, and all `captured.requests` (including removed destinations). When a plan drops outstanding stops, send exactly their request IDs and original snapshot versions in `removedVersions`. Omit the field otherwise. The server rejects incomplete coverage with 400 and version drift with 409. Refresh the board and obtain fresh approval after a conflict.
5. **Bundle & WebGL isolation:** `LandingPage` is loaded via `React.lazy`, and `vite.config.ts` isolates `three`, `@react-three/*`, and `gsap` into the separate `cinematic-3d` chunk so `/app/*` never loads 3D libraries. WebGL failure, context loss, or `prefers-reduced-motion: reduce` falls back seamlessly to `ExperienceFallback`.
