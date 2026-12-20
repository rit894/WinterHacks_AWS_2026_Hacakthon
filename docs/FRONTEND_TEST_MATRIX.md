> Historical workstream notes. See the [integrated release](RELEASE.md) and [launcher instructions](../README.md) for current status. Automatic preview is now available with `-WithFrontend`.

# Frontend Test Matrix — M2 through M9

| Check | Status | Command / Evidence |
|---|---|---|
| TypeScript strict typecheck (`tsc -b`) | **VERIFIED** | `npm run typecheck` — passed (0 errors) |
| ESLint (`eslint .`) | **VERIFIED** | `npm run lint` — passed (0 errors, 0 warnings) |
| Unit & component tests (Vitest + RTL) | **VERIFIED** | `npm run test` — **19/19** tests passed across 4 test files (`authAndIdempotency`, `planner`, `missionControl`, `edgeCases`) |
| Production build & strict chunk isolation | **VERIFIED** | `npm run build` + Playwright network check — `/app` never downloads lazy `LandingPage` 3D bundle (`962 kB / 274 kB gz`) |
| Playwright E2E browser suite (headless Chrome) | **VERIFIED** | `npm run test:e2e` — **5/5** tests passed on built preview (`http://localhost:5173`) |
| Automated WCAG 2.1 AA accessibility (`@axe-core/playwright`) | **VERIFIED** | **0 critical / 0 serious violations** across `/`, `/app`, `/app/redistribution`, and `/app/demo` |
| Responsive layout across all 6 Master Brief widths | **VERIFIED** | Playwright verified zero horizontal overflow (`<= 2px`) at `360, 390, 768, 1024, 1440, 1920 px`, plus mobile bottom nav on `<= 767px` |
| Reduced-motion & WebGL fallback on `/` | **VERIFIED** | Playwright `reducedMotion: "reduce"` + jsdom non-WebGL test confirmed `ExperienceFallback` 2D diorama and `/app` skip link |
| §23 edge cases (`409` claim conflict, `503` exact-key retry, zero-target `PATCH`, pre-pickup cancel, receipt cap & retention) | **VERIFIED** | `src/tests/edgeCases.test.tsx` & `src/tests/missionControl.test.tsx` |
| Auth header separation & role cache isolation | **VERIFIED** | `src/tests/authAndIdempotency.test.ts` & `src/tests/missionControl.test.tsx` |
| RVVK planner validation & approval guards | **VERIFIED** | `src/tests/planner.test.ts`, `missionControl.test.tsx`, & Playwright E2E |
| Visual evidence screenshots | **VERIFIED** | 5 captured screenshots in `docs/evidence/` (`1440px` desktop & `390px` mobile) |
| Live joint Windows R7 run (Rith `.\scripts\run_local.ps1` + DynamoDB Local + Vamsi CLI) | **UNVERIFIED (pending Windows R7)** | Requires running `rith` + `RVVK` + `mnss` together on Windows demo machine |
| Live GPU WebGL FPS & Chrome Lighthouse report | **UNVERIFIED (pending GPU desktop)** | Requires real GPU browser session on desktop/mobile |
| Live AWS Cognito / API Gateway / Amplify deployment | **UNVERIFIED (retired for hackathon local scope)** | See `rith/docs/R3_PLAN.md`; `frontend/amplify.yml` provided as static config only |
