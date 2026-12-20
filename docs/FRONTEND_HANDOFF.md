> Historical workstream notes. See the [integrated release](RELEASE.md) and [launcher instructions](../README.md) for current status. Automatic preview is now available with `-WithFrontend`.

# WarmRoute Frontend Handoff (M9)

**Owner:** MNSS (Manasa) · **Branch:** `mnss` · **Merge owner:** Rith (`rith`)

## 1. Local Setup & Running with Rith's Backend

1. Start Rith's local backend and DynamoDB Local on Windows from the `rith` checkout:
   ```powershell
   .\scripts\run_local.ps1
   ```
   Confirm `http://127.0.0.1:3000/board` responds with `X-Demo-User: demo-coordinator`.

2. Configure and start the frontend from `frontend/`:
   ```bash
   cp .env.example .env
   npm install
   npm run dev
   ```
   Open **exactly** `http://localhost:5173` (required to match Rith's `local_api.py` CORS `ORIGIN = "http://localhost:5173"`).
   * `/` — Cinematic 8-scene miniature winter landing page (lazy-loaded 3D + 2D fallback)
   * `/app` — Mission Control Overview
   * `/app/inventory` — Inventory & Coordinator Donation Registration (`POST /bundles`)
   * `/app/assignments` — Volunteer Whole-Bundle Claims, Pickup & Pre-Pickup Cancellation
   * `/app/redistribution` — Coordinator Redistribution Review & RVVK Planner Integration
   * `/app/shelters` — Shelter Manager Requests, Need Updates & Partial/Full Receipts
   * `/app/demo` — AWS Hard-Part Demo Evidence Console (Simultaneous Claim Race & Receipt Replay)

3. Verification commands:
   ```bash
   npm run typecheck
   npm run lint
   npm run test
   npm run build
   npm run test:e2e
   ```

4. Captured visual evidence (`docs/evidence/`) & static deploy config:
   * `docs/evidence/landing-desktop-1440.png` — 8-scene landing page (reduced-motion 2D diorama fallback)
   * `docs/evidence/overview-desktop-1440.png` — Coordinator Command Centre (`1440px`)
   * `docs/evidence/overview-mobile-390.png` — Mobile responsive layout + bottom nav (`390px`)
   * `docs/evidence/redistribution-desktop-1440.png` — Redistribution Review with branching route SVG (`1440px`)
   * `docs/evidence/demo-desktop-1440.png` — Demo Evidence & honest AWS boundary (`1440px`)
   * `frontend/amplify.yml` & `frontend/public/_redirects` — Static SPA deployment config (no AWS resources provisioned)

## 2. Joint R7 Integration Checklist (MNSS + Rith + RVVK)

- [ ] Verify CORS preflight and all 5 `X-Demo-User` identities against `http://127.0.0.1:3000` from `http://localhost:5173`.
- [ ] Run **Demo A** in `/app/demo` against fresh seed `B1` (`demo-volunteer-1` vs `demo-volunteer-2`): confirm one `200` and one `409`, with `0/50/0/0` blanket conservation.
- [ ] Confirm volunteer pickup (`0/0/50/0`), then switch to `demo-manager-a` and `PATCH /requests/A-blanket` target `50 → 20` (`needsReview=true` blocks pickup/receipt).
- [ ] Run RVVK CLI (`python -B -m backend.algorithms.cli redistribute --board board.json --assignment <id>`) on the fresh coordinator board, paste output into `/app/redistribution`, verify `FRESH`, and approve `A:20 / B:30`.
- [ ] Confirm Shelter A receipt (`20`) and Shelter B receipt (`30`), verify final conservation (`0/0/0/50`), and replay Shelter B's receipt key in `/app/demo` to confirm zero duplication.
- [ ] Capture desktop (1440px) and mobile (390px) screenshots and real WebGL/FPS evidence on a GPU-equipped machine.

## 3. Known Limitations & Honest Boundaries

* **Browser-to-planner transport:** Browsers cannot execute Python CLI directly. Until Rith/Vamsi agree on an optional loopback preview adapter (`VITE_PLANNER_BASE_URL`), coordinators paste canonical JSON stdout from `backend.algorithms.cli` into `/app/redistribution` (or preview explicitly labelled RVVK fixtures).
* **Removed-destination freshness window:** The frontend verifies all `captured.requests` (including removed destinations) against a fresh `GET /board` immediately before submitting `POST /assignments/{id}/reallocate`, but because the OpenAPI payload only carries expected versions for remaining stops, a narrow race window remains before backend commit.
* **No live AWS deployment:** All runtime integration targets Rith's local adapter and DynamoDB Local. Live Cognito login/refresh, live API Gateway JWT validation, and cloud deployment remain **UNVERIFIED**.
* **No real map coordinates or weather API:** OpenAPI `Place` only exposes `id`, `name`, and `role`; `/app` renders an explicitly labelled abstract operational topology.

## 4. Merge Conflict Assessment (`mnss` → integration branch)

`mnss` modifies **only**:
* `.gitignore`
* `frontend/**`
* `docs/FRONTEND_ARCHITECTURE.md`, `docs/FRONTEND_TEST_MATRIX.md`, `docs/MNSS_PROGRESS.md`, `docs/FRONTEND_HANDOFF.md`, `docs/ASSET_LICENSES.md`

It does **not** touch `backend/`, `local/`, `scripts/`, `template.yaml`, `openapi.yaml`, or `examples/`, minimizing merge conflicts with `rith` and `RVVK`. Note: `README.md` on `mnss` was left untouched.
