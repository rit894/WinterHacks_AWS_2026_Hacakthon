# WarmRoute planner — handoff to Rith and MNSS (PLANNED, not agreed)

**From:** RVVK · **Written:** 2026-12-19 · **Status:** proposal. **No teammate has reviewed or approved anything here. Silence is not agreement** (Rith's own `PROGRESS.md` uses the same rule).

Read with [`PLANNER_CONTRACT.md`](PLANNER_CONTRACT.md), [`PLANNER_TEST_MATRIX.md`](PLANNER_TEST_MATRIX.md) and [`../RVVK.md`](../RVVK.md). All tests are NOT RUN.

---

## 1. What RVVK hands over

| To | Deliverable | When | State |
|---|---|---|---|
| Rith | `backend/algorithms/` pure module (stdlib only) and its tests | after V2 gate | PLANNED |
| Rith | Questions Q1–Q10 below, answered in writing | before V1 coding | OPEN |
| Rith | Optional preview adapter draft in `local/` (Option A) for review, not merged by RVVK | V3 | PLANNED |
| MNSS | Planner JSON shapes (READY, shortage, stale, invalid) with annotated copy | V3 | in `PLANNER_CONTRACT.md` §6 |
| MNSS | UI state table and messages (§5 here) | V3 | PLANNED |
| MNSS | Fictional fixtures and a 7-step demo script | V6 | PLANNED |
| Both | Evidence records split into backend / planner / frontend, all labelled local | V6 | PLANNED |

RVVK does **not** hand over a write path: no endpoint, no key generation, no merge into `rith`/`mnss`/`main`.

## 2. Questions that need an answer (decisions, not assumptions)

| # | Question | Who | Planner assumption until answered |
|---|---|---|---|
| Q1 | Which exact ref should RVVK build against: `rith@073e955` or a newer commit? Is anything newer unpushed? | Rith | `073e955` |
| Q2 | How does RVVK receive Rith's code: a separate **worktree** of that ref, or a branch Rith creates? (No merge/cherry-pick into `RVVK` without approval.) | Rith | read-only worktree |
| Q3 | Is `GET /board` one consistent snapshot (single read/transaction) or several reads? | Rith | not assumed; validation flags mismatches as `retryable` |
| Q4 | Confirm the bounds seen in code: `|old∪new| ≤ 30`, `|history∪new| ≤ 30`, assignment stops ≤ 30, board ≤ 80 records, affected groups ≤ 30. Any others (transaction size)? | Rith | those five, as parameters |
| Q5 | Removed-destination versions: will you accept an **optional additive** field on `Reallocate` (for example `removedVersions`), or keep the current contract and rely on the client freshness check? | Rith + MNSS + RVVK | keep contract; client check only (narrower guarantee, stated in the UI) |
| Q6 | Planner transport: Option A (loopback preview adapter in `local/`), B (CLI), C (TS port) or D (backend route)? | Rith + MNSS | Option A, **not** built until approved |
| Q7 | Where may planner fixtures live: `backend/tests/fixtures/planner/`? May `backend/algorithms/` and `backend/tests/test_algorithms.py` be added on `RVVK`? | Rith | yes pending reply |
| Q8 | Coordinates on `Place` (listed in `PROGRESS.md` as an undecided additive gap): approve, or keep a separate ID-keyed fixture? | all three | separate fixture, P1 only |
| Q9 | Does the volunteer view's claim recommendation matter, or should claims be suggested on the coordinator view only? | MNSS | support both scopes for claims; redistribution coordinator-only |
| Q10 | Does MNSS prefer the preview to be pulled (button) or pushed on `needsReview` detection? Where is the idempotency key saved before send? | MNSS | button; key saved with body before send |
| Q11 | Master project plan (sections 2, 6, 8, 10, 11) and `PROJECT_CONTEXT.md` were not available. Please supply, or confirm that nothing in them overrides the code. | RVVK / team | tasks citing them stay **BLOCKED/UNCONFIRMED** |
| Q12 | Provisional ranking weights (35/25/20/10/10) — keep as P1 only? | RVVK + team | P1, unconfirmed |

## 3. SAM packaging and dependency implications

- `template.yaml` has `CodeUri: backend/app/`. **`backend/algorithms/` is not in the Lambda package.** The deployed function cannot import it. For the local demo this does not matter (the planner is not called by the Lambda).
- If the team ever wants the planner inside Lambda (Option D), it needs: Rith's approval, a copy or move under `backend/app/`, a new route (the nine-route contract would change), IAM/SAM review, and re-running his package-isolation tests. This is **out of P0**.
- No new third-party dependency is planned (stdlib only). Any addition (`hypothesis`, a geo library) needs review because `requirements.txt` is hash-pinned.
- Planner modules import nothing from `backend/app/` (keeps SAM isolation tests untouched). Tests may import both.

## 4. Local setup (from Rith's docs; verify before use)

Windows, one machine. Per `README.md`/`INTEGRATION.md` at `073e955`:

```powershell
.\scripts\run_local.ps1                       # terminal 1: API on http://127.0.0.1:3000 + in-memory DynamoDB Local
python -B -m scripts.demo_run                 # terminal 2: scripted story (optional)
.\scripts\stop_local.ps1                      # stop and reset
```

Frontend at exactly `http://localhost:5173`. Identity header `X-Demo-User` ∈ `demo-coordinator`, `demo-volunteer-1`, `demo-volunteer-2`, `demo-manager-a`, `demo-manager-b`. Local-only; anyone on the machine can choose a role; never expose the port. Needs Python 3.12, Java on PATH and DynamoDB Local 3.3.1 (paths default to `D:\tools_for_aws\...`). **I could not run this environment**, so planner-vs-backend compatibility is unverified until RVVK does it.

## 5. Coordinator UI states (MNSS)

| State | Trigger | Show | Buttons |
|---|---|---|---|
| Needs attention | an in_transit assignment with `needsReview=true` (or coordinator selects any in_transit) | "Demand changed on a van already on the road. 50 blankets are still in transit." | Plan |
| READY | planner `READY` | table old vs new stops, "20 stay at A, 30 move to B"; badge "Preview — nothing changed yet" | Approve (after fresh read), Recompute |
| No-op | READY with `noop=true` | "Current route already fits. Approving clears the review." | Approve |
| Shortage | `INSUFFICIENT_CAPACITY` | "20 blankets have no suitable destination. Review stays pending. Nothing was changed." with the placed part shown separately | no Approve; Add request / contact coordinator |
| Limit | `LIMIT_EXCEEDED` | "Plan not found within the system's size limits. Resolve manually." | no Approve |
| Stale | `STALE_SNAPSHOT` | "Something changed (Shelter A, version 3 → 4). Plan recomputed. Please review again." | Approve disabled until reviewed |
| Invalid | `INVALID_SNAPSHOT` | "The board data looks incomplete or inconsistent. Refresh. If it persists, report it." | Refresh |
| Not applicable | `NOT_APPLICABLE` | reason text (reserved → "Cancel and reclaim instead"; delivered → "Already delivered") | none |
| Submitting | request in flight | spinner; key and body retained | none |
| Committed | 200 | returned assignment, refreshed board; "Route updated; volunteer can continue" | — |
| Uncertain | lost response / 503 | "Outcome unknown. Retrying the same request safely." | Retry same |

Volunteer: while `needsReview=true`, pickup is blocked by the backend (409) — show "Route under review." After commit the new route appears on refresh. Shelter managers confirm receipts only through `/receive`, never through the planner.

Copy rules: never write "approved" before a 200; never call a proposal a delivery; always show the exact shortage number; show "Preview" on anything the planner produced.

## 6. Failure handling summary

| Situation | Behaviour |
|---|---|
| 409 after approve | refresh board, recompute; if intent changed, **new key**; else (ambiguous) same key + body |
| 409 `capacity` | stop; manual coordinator resolution |
| 503 / lost reply | same key + body, bounded backoff |
| 400 | show message, no retry |
| 401/403 | no actor switching; show auth error |
| 404 | refresh |
| Map/weather failure (P1) | hidden or fallback list; core flow unaffected |

## 7. Mandatory demonstration (AWS challenge hard part)

Evidence is **local** (DynamoDB Local, not deployed AWS). Each step records the board's `inventory` and what produced it.

| # | Step | Actor | Expect | Evidence owner |
|---|---|---|---|---|
| 1 | Register 50 blankets at C1 | coordinator | available 50 | backend |
| 2 | Planner recommends A-blanket for B1 (open need 50) | planner | whole bundle fits | planner |
| 3 | Two volunteers claim B1 at once, separate keys | v1, v2 | one 200, one 409; reserved 50 | backend |
| 4 | Loser refreshes: B1 gone; planner returns no candidate | v-loser | stale view fixed | planner + frontend |
| 5 | Winner picks up | v-winner | in transit 50 | backend |
| 6 | Shelter A lowers target 50→20 | manager A | `needsReview=true`; in transit still 50 | backend |
| 7 | Planner proposes A20/B30 with explanation | planner | READY, shortage 0 | planner |
| 8 | Fresh read, coordinator approves, reallocate | coordinator | 200; in transit 50 | frontend + backend |
| 9 | A receives 20; B receives 30 | managers | in transit 30 then 0; delivered 20 then 50; two receipts | backend |
| 10 | Replay a receipt (same key and body) | manager | unchanged | backend |
| 11 | Variant: A target 0, only B30 → shortage 20 | planner | no Approve; 50 still in transit | planner + frontend |
| 12 | Variant: partial receipt then reduction → A10/B30 | all | history preserved | all |
| 13 | Variant: jackets | all | independent ledger | all |

Ledger (per item; must hold after every step): `registered = available + reserved + in transit + delivered` with outstanding units only in "in transit".

| Event | Available | Reserved | In transit | Delivered |
|---|---:|---:|---:|---:|
| Donate | 50 | 0 | 0 | 0 |
| Claim | 0 | 50 | 0 | 0 |
| Pickup | 0 | 0 | 50 | 0 |
| Demand reduction | 0 | 0 | 50 | 0 |
| Approve new route | 0 | 0 | 50 | 0 |
| A receives 20 | 0 | 0 | 30 | 20 |
| B receives 30 | 0 | 0 | 0 | 50 |
| Receipt replay | 0 | 0 | 0 | 50 |

How each part contributes: the **backend transaction** solves the simultaneous claim; the **planner** solves "what is a safe revised plan" and "how much is left over"; the **coordinator UI** gives a human decision; the **backend** commits atomically and is the only thing that moves stock. Neither the planner nor a map claims to solve concurrency.

## 8. Risks

| Risk | Severity | Mitigation |
|---|---|---|
| Removed-destination staleness (§7 of contract) | medium (safe but approvals can be of stale data) | client freshness check; ask Q5; state it in the UI |
| Planner assumes a field semantics the master plan overrides (plan unavailable) | medium | Q11; evidence precedence puts code above plan |
| `GET /board` torn read causes false INVALID | low–medium | `retryable`, one refetch (Q3) |
| Planner not in Lambda | low for local demo, high if "deployed" is claimed | never claim deployed planner |
| Limits lower than assumed (30 / 80) | medium | parameters; Q4; tests R22–R25 |
| Neither preferred ordering fits | low | Exact bounded fallback before reporting LIMIT_EXCEEDED |
| Test baseline drift (223 vs 216) | low | re-measure before/after |
| Time: 3-person hackathon; P1 work eats P0 | high | strict P0-first gates in `RVVK.md` |
| Preview adapter becomes a de-facto API | medium | label "non-authoritative", no credentials, loopback only, Rith approval |

## 9. Completion checklist (all unchecked)

- [ ] Q1–Q12 answered or recorded as assumptions with owner
- [ ] V0 evidence report accepted
- [ ] Fixtures FX-* created and cross-checked against a real captured run (D02)
- [ ] A, V, R, F, PR, X tests written and executed; evidence records stored
- [ ] Mutation runner: all M rows CAUGHT/EQUIVALENT
- [ ] Baseline backend suite recorded before and after; no existing test edited
- [ ] C, I tests executed against the local backend
- [ ] MNSS UI states implemented and browser-tested
- [ ] D01–D06 executed; ledger holds at each step
- [ ] Evidence split into backend / planner / frontend, all labelled "local, not AWS"
- [ ] No secrets, no real people or addresses, private master plan not committed
- [ ] `RVVK` branch changed only with reviewed scope; no touch of `rith`, `mnss`, `main`

---

## 10. Known limitations

- **Removed-destination freshness window:** removed-destination versions are retained in the planner snapshot and re-checked just before submission via `check_freshness`, but a small race window remains between that check and the backend commit. The backend's transactional guards remain the real protection and cannot detect every change since the planner snapshot. Rith agreed to consider a contract extension only if needed after integration.
- After both preferred orders fail, the planner checks exact feasibility under both 30-key limits. This does not optimise travel distance.
- **PR02 oracle scope:** the `itertools.product` oracle covers one shelter, at most 4 requests, and small capacities, and does not exercise backend destination limits.
- **Environment:** all results are against `rith@073e955` on a local backend with DynamoDB Local on macOS; no AWS deployment was tested.

### Strict verification update — 20 December 2026

The combined run against backend 073e955 passed 196 cases including 21 HTTP scenarios and one retry fault injection. The storage fixture used Moto 5.2.7 on loopback. The 174 standalone cases include 500 deterministic comparisons with exhaustive capacity search inside one test. All 15 isolated mutation cases produced assertion failures after a clean baseline.

Run from the project root with Python and pytest:

- Standalone mutation audit: `python -B -m backend.tests.check_planner_mutations`.
- Combined checkout with the backend dependencies and DynamoDB Local installed: set `$env:PLANNER_ISOLATED='1'` in PowerShell and run `python -m pytest -q backend/tests/test_planner_integration.py backend/tests/test_planner_integration_extra.py backend/tests/test_planner_retry.py`. The integration fixtures use fresh loopback tables without an external Bash reset script.
- Browser checks C09 and I07, AWS deployment and atomic version checks for dropped shelters remain outside the planner. No API changes.
