# WarmRoute Progress

## R7 integrated release ? 20 December 2026

Combined Rith 073e955, RVVK 6129b72 and MNSS 304fe76 in an isolated worktree based on main eb605f0. Preserved the relocated design references and the three ignore lists. The approved local preview operates outside the Lambda package. No cloud resources were provisioned.

The first combined run passed 422 tests. The expanded suite passed 424 tests in 186.37 seconds after adding the preview gate. SAM build, lint and package isolation passed. See [release evidence and remaining submission tasks](docs/RELEASE.md). Earlier checkpoints below are historical.

## R3 Local · Step 4 handoff

The nine backend routes, Windows launcher, fictional user adapter, scripted HTTP demo and documentation are complete locally. The [local plan](docs/R3_PLAN.md) supersedes deployment. No cloud account, credentials, Docker or hosting are required for this demonstration. The [contract](openapi.yaml) remains provisionally frozen until MNSS and RVVK explicitly confirm it.

| Checkpoint | Local evidence |
|---|---|
| Step 3 backend | `dbf48ae` adapter and tests, `d8f3d54` launcher, `b18d218` scripted walkthrough |
| Step 3 suite | `& D:/tools_for_aws/venvs/warmroute/bin/python.exe -B -m pytest -p no:cacheprovider -q --tb=short --basetemp=D:/tools_for_aws/pytest-tmp backend/tests -s` returned `223 passed in 280.30s (0:04:40)`. All 20 HTTP races produced one 200 and one 409 with reconciled inventory. |
| Step 3 story | `python -B -m scripts.demo_run` completed with `PASS: 50 registered = 50 delivered, 2 distinct receipts, no outstanding allocations. Replay unchanged.` |
| Step 3 packaging | Fresh SAM build and local lint passed. The artifact had 10 application modules and excluded `local/` and `X-Demo-User`. |
| Step 4 · documentation only | Starting `git status -sb` showed `## rith...origin/rith [ahead 6]` with no file changes. `git log -6 --oneline` matched the checkpoint. Static review validated 14 JSON examples against the draft, all nine README routes and PowerShell syntax in nine fenced blocks. No new runtime results or full suite rerun. |

## Model Used Per Phase

| Phase | Agent / Model | Scope |
|---|---|---|
| R0 – R6 Checkpoint 1 & early Checkpoint 2 (`..58ad65d`) | OpenAI Codex / GPT-6.3 Astra (Medium) | Draft contract reconstruction, SAM scaffold, auth, DynamoDB model, all 9 routes, R5 mutations, R6 Checkpoint 1, initial R6 races & demo/randomized tests |
| R6 Checkpoint 2 Seed 32, 7b Matrix Audit & 7c Mutations (`08edb83..546be39`) | Antigravity / Gemini Neon (High) | Step 0 Seed 32 proof, footprint-aware independent ledger, all 12 concurrent pair types, 8 ledger meta-tests, permanent seed 32 regression, 7b matrix gap tests, 7c 70-mutation data-driven runner |
| R6 Section 7d Documentation & RC-08 Defensive Test | Antigravity / Orchestrator (Neon High) | `docs/R6_REVIEW.md`, `docs/DEVIATIONS.md`, `docs/R3_PLAN.md`, `README.md`, `PROGRESS.md`, `Rithvik.md`, defensive RC-08 test |
| R3 Local | OpenAI Codex | Local demo and Step 4 documentation. Confirm team AI attribution before submission. |

## Decisions Made (and by Whom)

- **Rith:** WarmRoute as project name; Rith (V. Nagarithwik) as display name; fictional data only; authorized reconstruction of missing team kit as a draft for MNSS/RVVK review.
- **Rith:** Whole-bundle initial claims; zero-target correction (`POST /requests` requires `target >= 1`; `PATCH /requests/{id}` and returned `Request` allow `0`; below `delivered` returns `400`).
- **Rith:** Execution order `R0 → R1 → R2 → R4 → R5 → R6 → R3 Local → R7 → final audit → submission`.
- **Rith:** Cognito access tokens (`token_use == "access"`), single recognized group matching active `USER#<sub>` record, server-owned `shelterIds`, composite single-table keys (`BOARD#DEMO`, `ACTIVE#`, `RECEIPT#` under `ASSIGNMENT#`, `EVENT#`), 7-day code-checked idempotency, bounded transactions (30 affected, 80 board records, 32 KiB record, 100 actions / 4 MiB).
- **Rith:** Option B for pre-pickup demand reduction (keeps reservations, flags `needsReview=true` on reserved and in-transit assignments, blocks pickup/receive with `409`, allows authorized cancel before pickup; reviewed reservations stay blocked until cancel and reclaim; no auto-expiry; `reservedAt` stays internal; failed reallocation preserves state and never sets `needsReview`; no new API fields).
- **Rith:** Approved ledger-only fix for Seed 32 Step 69 after root-cause evidence, plus expanding the randomized generator to all 12 concurrent pair types, and using `--basetemp=D:/tools_for_aws/pytest-tmp` on this Windows machine.

## Passed Local Verification History (LOCAL ONLY — No AWS)

| Phase & Date | Command & Local Result |
|---|---|
| **R0** (2026-12-18) | Draft contract tests (`3 passed`), `pip check` clean, OpenAPI + fixture JSON schema validation, DynamoDB Local 3.3.1 transactional rollback smoke check, `.gitignore` checks. |
| **R1** (2026-12-18) | `pytest backend/tests` → `26 passed`; `sam build --no-cached` → `Build Succeeded`; `sam validate --lint` → valid SAM Template; artifact check verified 9 routes + 9 modules. |
| **R2** (2026-12-18) | `pytest backend/tests` → `96 passed in 0.46s`; `sam build` + `sam validate --lint` passed; artifact verified missing claims return `401`. |
| **R4** (2026-12-18) | `pytest backend/tests -s` → `116 passed in 16.18s` against DynamoDB Local 3.3.1; `setup_local_db` and `seed_demo` (`created`, then `preserved`) verified; `sam build` + `sam validate --lint` passed. |
| **R5** (2026-12-18) | `pytest backend/tests -s` → `140 passed in 43.18s` (50/50 two-volunteer races: `[200, 409]`, `['ConditionalCheckFailed', 'None']`); `check_mutations.py` → `7/7 CAUGHT`, source byte-identical; `sam build` + `sam validate --lint` passed (`10` packaged modules). See `docs/R5_REVIEW.md`. |
| **R6 CP1** (2026-12-19) | `pytest backend/tests -s` → `153 passed in 51.67s`; IAM policy comparison matched all 8 key prefixes (`GetItem`, `Query`, `TransactGetItems`, `TransactWriteItems`); read counts bounded (`change_need` 7 reads / 1–30 items; `reallocate` 5 reads / 3–61 items; `receive` 7 reads / 3–32 items); `sam build` + `sam validate --lint` passed. |
| **R6 CP2 / Seed 32** (2026-12-19) | Step 0 proof (`CancellationReasons` failed ONLY on 2 shared `ASSIGNMENT#` items; loser zero writes; same-key retry returned `200` and reconciled). Footprint-aware independent ledger + all 12 concurrent pair types + 8 ledger meta-tests + scratch `change_need` mutation caught + permanent seed 32 trace (`backend/tests/fixtures/seed32_step69_trace.json`). Full suite with `--basetemp=D:/tools_for_aws/pytest-tmp` → **`193 passed in 449.72s`** (50 seeds, 5,500 primary ops, 500 concurrent pairs: `474` serial, `26` legal_conflict, `0` failures). |
| **R6 7b & 7c** (2026-12-19) | Audited `C01–C20`, `A01–A30`, `R01–R28`; added 23 tests in `backend/tests/test_r6_matrix.py`. `& D:/tools_for_aws/venvs/warmroute/bin/python.exe -B backend/tests/check_r6_mutations.py` → **`70 mutations: CAUGHT=68, NOT CAUGHT=0, EQUIVALENT=2 (RA-18a, RC-08), UNVERIFIED=0`** (`1m41s`, scratch dirs removed, `backend/app/*.py` byte-identical). Full suite (`--basetemp=D:/tools_for_aws/pytest-tmp`) → **`216 passed in 257.31s`** (50 seeds, 5,500 primary ops, 500 pairs: `469` serial, `31` legal_conflict, `0` failures). |
| **R6 7d** (2026-12-19) | Added defensive RC-08 corrupted-manifest test (`test_rc08_corrupted_assignment_delivered_quantity_rejected`, passed in `5.75s`). Authored `docs/R6_REVIEW.md`, `docs/DEVIATIONS.md`, `docs/R3_PLAN.md`; updated `README.md`, `PROGRESS.md`, `Rithvik.md`. See the later Step 3 suite above. |

## Failed & Fixed

1. **Seed 32 Step 69 randomized failure (2026-12-19):** Two concurrent `change_need` calls on different requests sharing two in-transit assignments produced `(200, 409)` due to optimistic version checks on the shared assignments. Proven to be a **reference-ledger defect**, not a backend bug (Step 0). Fixed with an independent footprint-aware ledger (`test_r6_randomized.py`, `test_r6_races.py`), 8 meta-tests, scratch mutation check, and permanent trace fixture (`fixtures/seed32_step69_trace.json`). Note: concurrent pair outcomes vary with thread timing (`474/26` vs `469/31`), so any failing seed must be reproduced from its saved trace, not by rerunning.
2. **Seven masked guards on initial R6 mutation run (2026-12-19):** First `check_r6_mutations.py` run returned `CAUGHT=61, NOT CAUGHT=7, EQUIVALENT=2` (`RA-02`, `RA-03`, `RA-06`, `RA-10`, `RC-05`, `RC-06`, and `INF-02` where `test_handler.py`'s inactive user fixture omitted `"sub"`). Added 7 targeted controlled-inconsistency tests in `test_r6_matrix.py`; rerun achieved `CAUGHT=68, NOT CAUGHT=0, EQUIVALENT=2, UNVERIFIED=0`.
3. **Windows `tmp_path` ACL error (2026-12-19):** Running pytest without `--basetemp` failed 36 `tmp_path` tests in `test_handler.py` with `WinError 5` on the default temporary folder. Resolved cleanly without modifying system temp by passing `--basetemp=D:/tools_for_aws/pytest-tmp` on every pytest run.

## Local Toolchain

- Python 3.12.12 venv at `D:/tools_for_aws/venvs/warmroute/bin/python.exe` (pip 25.0.1, boto3 1.42.0, pytest 9.0.2; pinned hashes in `backend/requirements.txt`).
- Java 25.0.1 + DynamoDB Local 3.3.1 at `D:/tools_for_aws/dynamodb-local-2026-07-31/DynamoDBLocal.jar` (Java prints harmless native-access warning).
- AWS CLI 2.32.0 (`D:/tools_for_aws/aws-cli-2.32.0`) — **credentials NOT configured**.
- SAM CLI 1.150.0 (`D:/tools_for_aws/sam-cli-1.150.0`); Docker not used.

## UNVERIFIED (cloud checks outside local scope)

- Live AWS deployment, CloudFormation change set, and `sam delete` teardown
- Real Cognito SRP login, access-token claim shape, and API Gateway JWT `client_id` vs `aud` behavior
- Real API Gateway `401`/`403`, deployed IAM `dynamodb:LeadingKeys` enforcement, and browser CORS preflight
- True cloud concurrency isolation and native AWS `TransactionConflict` retries
- Lambda cold/warm latency and 5-second timeout budget
- Physical DynamoDB TTL cleanup on `expiresAt`
- Amplify Hosting integration, browser/mobile UX, and teammate agreement from MNSS and RVVK

## Open Contract Items (Provisionally Frozen Draft — Silence Is NOT Agreement)

- **MNSS:**
  - Confirm board fields per role, volunteer identity redaction, scoped receipt assignment projection (own stops only), zero-target UI, `needsReview` display and blocking of pickup/receive, local identity selection and the exact browser origin `http://localhost:5173`.
  - Keep the **same** `Idempotency-Key` and unchanged payload until a receipt outcome is known (a new key with a new version can legitimately record a second partial receipt).
  - **Overlapping demand changes (seed 32 step 69 regression trace in `backend/tests/fixtures/seed32_step69_trace.json`):** Overlapping demand changes on requests that share assignments can return a legitimate `409`; the client should refresh and reuse the same key only for an unchanged retry.
- **RVVK:**
  - Confirm planner handoff format, units, full remaining-load coverage, own-commitment exclusion from capacity, retained delivered history, partial stops, shortage representation, and **versions for removed requests in the planner snapshot** (the backend currently guards removed requests using its own strong read version; detecting earlier planner staleness requires a contract change).
- **Proposed OPTIONAL additive contract gap (NOT implemented — awaiting Rith + MNSS + RVVK decision):**
  - The master plan expects coordinates on `PLACE` records (needed for RVVK Haversine distance and maps), whereas `openapi.yaml`, `examples/board.json`, and `backend/app/api.py` currently expose only `id`, `name`, `role`.
  - **Proposal:** Optional additive `latitude` (`-90..90`) and `longitude` (`-180..180`) fields on `Place`.
  - **Files touched if approved:** `openapi.yaml`, `examples/board.json`, `backend/app/api.py`, `scripts/seed_demo.py`, `backend/tests/test_draft_contract.py`, `backend/tests/test_success.py`.
  - **Estimated cost:** Low (additive wire fields only; no change to inventory, versions, idempotency, or transaction semantics).

## Git checkpoint

Branch `rith` started Step 4 at `b18d218d2aaec390d96c03f2a108ac2a16151763`. The local tracking ref `origin/rith` was `546be39022cc630e6e8a81d2d2df79db40a4e409`. No remote refresh or push in this step. Local commits `91c82e7` and `4f2682a` cover the walkthrough, integration guide, scope and write-up. Use `git log -3 --oneline` at handoff for the progress commit too.

## Historical plan for the next phase · R7 local verification and handoff

1. Stop here until Rith says “continue” and confirms the model. Start with `git status -sb` and `git log -3 --oneline` on `rith`. Keep branches separate.
2. Get MNSS and RVVK review of the open items above and their local run instructions. Compare actual payloads against [the handoff](docs/INTEGRATION.md). Record gaps before any contract edits or integration changes.
3. Start `.\scripts\run_local.ps1`. Run `python -B -m scripts.demo_run` in another shell. Capture the claim, split and replay output. Run `.\scripts\stop_local.ps1` and restart with a fresh seed for the browser.
4. Work through the joint checklist on the same machine using two isolated browser sessions. Include a narrow viewport, authorization failures, stale versions, cancellation, shortage, partial delivery, lost-response retry and inventory reconciliation. Mark unavailable components UNVERIFIED. Stop the launcher and check cleanup.
5. Record local results by commit, run targeted regressions for any approved fixes and rehearse the [2:30 demo](docs/DEMO.md). Report blockers before final audit. Keep cloud checks outside scope.
6. Before submission confirm local AWS tooling eligibility, deadline, student verification, [AI and third-party credits](docs/WRITEUP.md) and team sign-off. Publication, video upload, public link checks and submission remain pending separate authorization.
