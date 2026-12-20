# RVVK — WarmRoute planner work plan (PLANNED)

Winter Hacks 2026 · Blanket Run · Owner: RVVK · Branch `RVVK` · **Planning only until RVVK approves each coding phase.**
Written 2026-12-19. Status of every checkbox: unchecked. Every test: **NOT RUN**. No teammate has approved this plan.

Companions: [`docs/PLANNER_CONTRACT.md`](docs/PLANNER_CONTRACT.md) · [`docs/PLANNER_TEST_MATRIX.md`](docs/PLANNER_TEST_MATRIX.md) · [`docs/PLANNER_HANDOFF.md`](docs/PLANNER_HANDOFF.md)

---

## 0. Evidence report (V0 audit, read-only)

| Check | Result |
|---|---|
| Method | Fresh shallow clone of `rit894/WinterHacks_AWS_2026_Hacakthon`, then read-only `git fetch` of `rith`, `RVVK`, `mnss`. No checkout switch, reset, merge, cherry-pick, push, install or AWS call. `git status`: clean. |
| Heads (2026-12-19) | `rith` `073e955add99201b0f17bb20ce572d8f6e13fe5b` · `RVVK` `c94b33ed79b8beab5c11284490f4f590eee4ecb0` · `mnss` `c94b33e…` · `main` `b9868490114f8360d8f10b9a601da94ea5e71e42` |
| `RVVK` / `mnss` content | only the Andaaz README ("Initialize Andaaz AI project"). **No planner code exists.** |
| `main` content | README and one screenshot |
| `rith` content | nine-route backend (`backend/app/*`), 20+ test files, `openapi.yaml` (reconstructed draft), `examples/*`, `local/*`, `scripts/*`, `template.yaml`, docs |
| Read in full | `delivery.py`, `inventory.py`, `claims.py`, `api.py`, `requests.py`, `handler.py`, `openapi.yaml`, `examples/*`, `README.md`, `Rithvik.md`, `docs/INTEGRATION.md`, `docs/DEVIATIONS.md` |
| Read in part (re-read in V0 task 2) | `database.py`, `template.yaml`, `local/client.py`, `PROGRESS.md`, test files (names only) |
| Not available | master project plan; `PROJECT_CONTEXT.md`; `RVVK.md` (this file is the first); Rith's work after `073e955` if any |
| Tests | **NOT RUN.** `PROGRESS.md` records `223 passed` (Step 3) and `216 passed` (R6 7b): historical, unreproduced, and inconsistent with each other |
| Environment | Backend assumes Windows PowerShell, Python 3.12, Java, DynamoDB Local 3.3.1 at `D:\tools_for_aws`. Not reproducible in this sandbox |

Findings F1–F10 (ref drift, bounds beyond the brief, SAM packaging, missing fields, review flag semantics, error mapping, removed-destination gap, board consistency) are in `PLANNER_CONTRACT.md` §0.1. Highest-value ones for the plan: **F3** (more limits than the brief names), **F4** (planner not in Lambda), **F9** (removed-destination gap), **F10** (torn-read question).

Evidence precedence used throughout: current agreed contract + backend code and tests → reviewed master plan → this plan. Disagreements are raised, not silently chosen.

---

## 1. Mission and scope

Deliver **pure, deterministic recommendation functions** for WarmRoute: whole-bundle claim candidates, safe redistribution of an in-transit load, exact shortage reporting, and version-snapshot freshness checks. The backend alone decides claims and commits plans.

| In scope (RVVK) | Out of scope (RVVK) |
|---|---|
| validation, matching, redistribution, shortage text, fixtures, algorithm tests; P1: distance, weather, maps | DB writes, claims, auth, receipts, deployment, keys, new endpoints, contract/IAM/SAM/dependency changes, ML/AI, solvers |

Priorities. **P0:** V0–V4, V6 core story. **P1 (only after P0 gate):** V5 and ranking refinements. **P2 deferred.**

### Owner checklist (RVVK)

- [ ] V0 evidence accepted and Q1–Q12 sent
- [ ] V1 fixtures + whole-bundle matcher + validator
- [ ] V2 redistribution + freshness + materialise
- [ ] V3 integration contract reviewed with Rith and MNSS
- [ ] V4 all P0 tests executed with evidence; mutation M-rows caught
- [ ] V5 optional modules (only if P0 gate passed)
- [ ] V6 demo rehearsed and evidence split

---

## 2. File matrix (all PLANNED; none exist)

| Path | Purpose | Owner | Phase | Imports | Interfaces | Tests |
|---|---|---|---|---|---|---|
| `backend/algorithms/__init__.py` | public surface, re-exports | RVVK | V1 | package modules | `__all__` | X01 |
| `backend/algorithms/models.py` | frozen DTOs, enums, `validate_snapshot`, fingerprints | RVVK | V1 | `dataclasses`, `hashlib`, `json`, `typing` | `Snapshot`, `ValidationResult`, `Finding`, `Status`, `Scope` | V01–V16, PR03 |
| `backend/algorithms/priority.py` | urgency ranks, ordering keys, rationale strings | RVVK | V1 | `models` | `urgency_rank`, `claim_key`, `redistribution_key` | A09–A14 |
| `backend/algorithms/allocation.py` | `recommend_claims`, `materialize_claim_body` | RVVK | V1 | `models`, `priority` | see contract §4 | A01–A08d |
| `backend/algorithms/redistribution.py` | `propose_redistribution`, `check_freshness`, `materialize_reallocate_body`, `explain_shortage` | RVVK | V2 | `models`, `priority` | contract §3, §5 | R, F, PR |
| `backend/algorithms/distance.py` | Haversine (P1) | RVVK | V5 | `math` | `distance_km` | P01–P03 |
| `backend/algorithms/routing.py` | schematic route hints (P1) | RVVK | V5 | `distance` | — | P07 |
| `backend/algorithms/weather.py` | provider adapter, cache, fake (P1) | RVVK | V5 | injected clock + fetcher | — | P04–P06 |
| `backend/tests/test_algorithms.py` | P0 unit/property tests | RVVK | V1–V2 | `pytest`, `random`, `itertools`, `copy` | — | A, V, R, F, PR, X |
| `backend/tests/test_planner_integration.py` | local HTTP integration | RVVK + Rith | V3–V6 | `local/client.py` or `http.client` | — | C, I, D |
| `backend/tests/check_planner_mutations.py` | mutation runner (scratch copies) | RVVK | V4 | `subprocess`, `shutil`, `hashlib` | — | M01–M15 |
| `backend/tests/fixtures/planner/*.json` | FX-* fixtures with `_meta` | RVVK (Rith OK) | V1 | — | — | all |
| `data/locations.geojson` | ID-keyed fictional coordinates (P1) | RVVK | V5 | — | — | P01 |
| `local/planner_preview.py` | **optional** loopback preview adapter (Option A) | Rith approves | V3 | planner, stdlib `http.server` | board JSON in → proposal JSON out | I08, X03 |
| `frontend/src/maps/{MapView,RouteLayer,WeatherLayer}.tsx` | optional map UI (P1) | RVVK drafts, MNSS owns | V5 | MapLibre (needs approval) | — | P07, P08 |
| `RVVK.md`, `docs/PLANNER_*.md` | plans | RVVK | V0 | — | — | — |

Not planned (departure from the brief, with reason): `data/shelters.json`, `data/donations.json` — `examples/board.json` already supplies fictional data; duplicates risk inconsistent IDs.

**Shared / needs approval before creation:** anything under `local/`, `backend/tests/fixtures/`, `frontend/`, any dependency.

---

## 3. Sequence, estimates, dependencies

Estimates are **guesses** for one developer with a coding agent; they are not commitments and exclude waiting on teammates.

| Phase | Depends on | Effort (ESTIMATE) | Priority |
|---|---|---|---|
| V0 contract + architecture | Q1, Q2 answered | 2–3 h | P0 |
| V1 fixtures, validator, matcher | V0 gate | 4–6 h | P0 |
| V2 redistribution, freshness | V1 gate | 6–8 h | P0 (highest) |
| V3 integration contract | V2 gate + Rith/MNSS time | 3–4 h own + review | P0 |
| V4 verification | V2, V3 | 6–8 h | P0 |
| V5 distance/weather/maps | P0 gates passed | 4–10 h | P1 |
| V6 demo + handoff | V4 | 3–4 h | P0 |

```text
V0 → V1 → V2 → V3 ─┐
           └──────→ V4 → V6
                    V5 (only after V4 gate)
```

Stop-and-report rule: at every phase boundary the coding agent stops, reports changed files, **actual** commands and results, blockers and next gate, then waits for RVVK to say continue.

---

## 4. Phases

Each phase lists: objective · prerequisites · files · numbered tasks · output · edge cases · tests · gate · exclusions · stop condition. Pseudocode and schemas live in the contract (§-references).

### V0 — Contract analysis and architecture (P0)

**Objective.** Confirm the real contract and behaviour, freeze the planner interface, raise unknowns.
**Prerequisites.** Read access to `rith@073e955` (Q1, Q2); master plan (Q11) or marked BLOCKED.
**Files.** `RVVK.md`, `docs/PLANNER_CONTRACT.md` (this set). No source code.
**Tasks.**
1. Create a **read-only worktree** of the approved Rith ref (no merge into `RVVK`). Record `git rev-parse HEAD`, `git status --short`, `git log -5 --oneline`.
2. Re-read in full what was only partly read: `database.py` (limits, `Shortage`, `Capacity`, idempotency), `template.yaml` (packaging), `auth.py`, `local/*`, `scripts/demo_run.py`, `PROGRESS.md` open items, existing reallocation/receipt/demand tests.
3. Diff the data dictionary in the contract §2 against `openapi.yaml` and `api.py`; list differences.
4. Re-measure the backend test baseline at that ref with the repo's own command (`PLANNER_TEST_MATRIX.md` §1.3), recording environment. If the environment cannot run, state BLOCKED.
5. Confirm bounds (Q4), board consistency (Q3), transport (Q6), file placement (Q7).
6. Send Q1–Q12 (handoff §2) to Rith and MNSS; record answers or assumptions.
**Output.** Evidence report v2; frozen function signatures; open-question log.
**Edge cases.** Contract differs from code → code wins, raise it. Rith has unpushed work → ask for a ref.
**Tests.** None run. Baseline re-measurement only.
**Gate (V0).** evidence report; contract mapping; scope and interface proposal; unresolved questions raised. **No production code.**
**Exclusions.** No planner source, no installs, no AWS.
**Stop.** Any statement that cannot be traced to a read file or marked UNCONFIRMED.

### V1 — Fixtures, validation, baseline matching (P0)

**Objective.** Strict snapshot validation and whole-bundle claim recommendation, proven compatible with Rith's claim route.
**Prerequisites.** V0 gate; Q7 answered.
**Files.** `models.py`, `priority.py`, `allocation.py`, `__init__.py`, `test_algorithms.py` (A, V parts), `fixtures/planner/*`.
**Tasks.**
1. Create FX-SEED copy (reference `examples/board.json`, do not edit it) and the FX-* set with `_meta` (purpose, provenance, expected, units).
2. Write tests **first** for A01–A08d, A09–A14, V01–V16 (red).
3. Implement DTOs and `validate_snapshot` per contract §3.4: type-exact ints (`type(x) is int`), enums, unique IDs, references, roles, item match, global-total checks, scope handling, no mutation.
4. Implement deterministic `canonical_json` + `fingerprint`.
5. Implement ranking keys (contract §4.2) and `recommend_claims`; produce rationale text; `materialize_claim_body` returning only the three allowed fields.
6. Run A and V tests; record evidence. Run **A08c** against the local backend to prove planner-eligible ⇔ backend-200.
7. Run mutation checks M09, M11, M12, M14, M15 early.
**Output.** Validator + matcher; green A/V tests; evidence record.
**Edge cases.** exact fit 50/50; 49; 25+25; target 0; fully committed; mixed item; non-available bundle; empty request list; legitimate overcommit must **not** be rejected.
**Gate (V1).** fixture map and expected outputs documented; matching pseudocode implemented; validation rules tested; A08c passes against the real claim route.
**Exclusions.** No redistribution, no distance/weather, no batch optimisation (alternatives only).
**Stop.** Any validator that repairs input; any claim candidate backend rejects in A08c.

### V2 — Safe redistribution (P0, highest priority)

**Objective.** Propose a feasible plan for an in-transit load, report exact shortage, enforce bounds, expose freshness.
**Prerequisites.** V1 gate; Q4 answered.
**Files.** `redistribution.py`, `test_algorithms.py` (R, F, PR, X parts), fixtures FX-TRANSIT/PARTIAL/ZERO/SHORT/JACKET/OTHER/MANY.
**Tasks.**
1. Tests first: R01–R26, F01–F09, PR01–PR05, X01–X04, Examples 1–7.
2. Implement `propose_redistribution` exactly as contract §5.2: preconditions, `old`/`history`/`L`, `own_old`, `other`, `cap`, ordering, `greedy_fill`, bound check, second pass, status rules, immutable result with captured versions of **old ∪ new ∪ considered**.
3. Implement `explain_shortage`, `check_freshness` (involved vs considered sets), `materialize_reallocate_body` (exact keys, versions only from capture, raises `NotReady`).
4. Write the independent oracles (examples + seeded generator + exhaustive enumerator that does not import planner code).
5. Write the invariant proof sketch into the contract (done in draft; update if behaviour changes).
6. Run all P0 tests and record evidence; run the mutation runner M01–M15 on scratch copies; verify `backend/app/*.py` byte-identical.
**Output.** Redistribution module; green R/F/PR/X; M-rows CAUGHT.
**Edge cases.** partial receipt; target 0; target = delivered; request overcommitted by other assignments; destinations > 30; zero load; wrong status; no eligible destination; unchanged plan (`noop`); removed destination stale.
**Gate (V2).** pseudocode implemented; invariants checked by two independent methods; examples 1–7 each have a passing test; mapping and snapshot strategy implemented; limits, shortages and failures return distinct statuses.
**Exclusions.** No rerouting of other assignments, no initial split, no cross-item, no delivered-history edits, no fabricated destinations/versions, no multi-transaction workarounds.
**Stop.** Any READY with shortage > 0; any stop quantity ≤ 0; any version not copied from input; any M-row NOT CAUGHT.

### V3 — Coordinator/MNSS and backend integration (P0)

**Objective.** Agree and verify how a proposal reaches the coordinator and becomes an approved reallocate request.
**Prerequisites.** V2 gate; Q5, Q6, Q9, Q10 answered.
**Files.** `docs/PLANNER_HANDOFF.md` (finalise), optional `local/planner_preview.py` (Rith approves), `test_planner_integration.py`.
**Tasks.**
1. Review handoff with Rith and MNSS; record decisions (transport, packaging, key storage, removed-version policy).
2. If Option A approved: draft the loopback adapter (board JSON in, proposal JSON out, no credentials, no calls out) and the test X03/I08.
3. Write integration tests C01–C09, I01–I08 against the **actual local backend** using `X-Demo-User` identities, with the flow: coordinator `GET /board` → planner → fresh read → approve → `POST /assignments/{id}/reallocate`.
4. Confirm UI states and messages (handoff §5) with MNSS.
5. Run baseline suite **after** adding planner files; compare with V0 baseline.
**Output.** Signed-off interface; integration tests; before/after counts.
**Edge cases.** 409 conflict vs ambiguous success; same key different body; lost response; role mismatch; shortage never submitted; C06 gap documented by observation.
**Gate (V3).** jointly reviewed handoff; local HTTP tests demonstrate the full story and bounded failures; **no AWS call**.
**Exclusions.** No new WarmRoute endpoint (adapter is not one of the nine routes and is local-only); no spoofed identity; no credentials in files.
**Stop.** Backend suite count drops or a baseline test is edited; any planner path that writes.

### V4 — Mandatory verification (P0)

**Objective.** Execute every P0 row with evidence.
**Prerequisites.** V2, V3 gates.
**Tasks.**
1. Execute `PLANNER_TEST_MATRIX.md` families A, V, R, F, PR, X, C, I (D in V6) using the exact commands; fill an evidence record per run.
2. Run the mutation runner; expected all CAUGHT/EQUIVALENT with justification.
3. Run seeds 1..20 for PR01 and record seeds.
4. Record before/after backend suite counts; confirm `backend/app/` unchanged.
5. List any NOT RUN / BLOCKED rows honestly.
**Gate (V4).** all P0 rows executed or explicitly BLOCKED with reason; no import/syntax error counted as pass.
**Stop.** Any critical release blocker (§6).

### V5 — Optional distance, weather, maps (P1, only after V4)

**Objective.** Additive signals that never block the core flow.
**Prerequisites.** V4 gate; Q8, Q12; MNSS agreement; provider terms verified.
**Tasks.** 1) `distance.py` Haversine with validation and id tie-break (P01–P03). 2) Optional weighted ranking, reweighting over available signals, documented units and thresholds; keep urgency visible. 3) `weather.py` with injected clock/fetcher, 30-min TTL proposal, timeout, fake adapter; no secrets; no network in tests (P04–P06). 4) Map components reviewed with MNSS; approved basemap + attribution; accessible fallback list; schematic route label (P07–P08).
**Gate (V5).** P01–P08 executed; optional failures proven non-blocking.
**Exclusions.** No GPS, no road distance, no travel time, no paid routing, no volunteer live location, no emergency claims from weather.
**Stop.** Any P0 regression; any network call in tests.

### V6 — Demonstration, handoff, review (P0)

**Objective.** Rehearsed end-to-end story with split evidence.
**Tasks.** 1) Run `PLANNER_HANDOFF.md` §7 steps 1–13 on a fresh board. 2) Check the ledger after each step. 3) Collect evidence: backend / planner / frontend, each labelled local. 4) Final completion checklist. 5) Team sign-off recorded; no claim of AWS deployment unless real approved evidence exists.
**Gate (V6).** D01–D06 pass with evidence; checklist complete.
**Stop.** Ledger deviates at any step.

---

## 5. Rollback and stop criteria

- Work happens only on `RVVK` (or a scratch worktree). If a phase fails its gate: stop, record, revert only RVVK-owned files (`git restore` on files RVVK created), never touch `rith`, `mnss`, `main`.
- Mutation experiments run only in disposable scratch directories; originals verified byte-identical (SHA-256) afterwards.
- No force-push, reset or merge. Pushing `RVVK` happens only with RVVK's explicit say-so.
- The private master plan is never committed.

## 6. Critical release blockers (do not mark done if any occurs)

Double claim or two plans committed with inconsistent stock · any inventory loss, double counting, negative quantity, incompatible item or over-allocation · planner accepts incomplete/redacted/corrupt state · partial delivery history lost or resent as fresh load · shortage/invalid/limited plan committed as complete · missing versions, stale proposal silently accepted, removed-request risk concealed · recommendation writes or bypasses authorisation · wrong role/shelter, unapproved API/schema change, leaked data/credentials · test declared passed without execution, or AWS deployment claimed from a local check · optional map/weather failure blocks the core flow.

---

## 7. Final summary

| Item | State |
|---|---|
| Phases planned | V0–V6 (V5 optional) |
| Documents produced | this file, `PLANNER_CONTRACT.md`, `PLANNER_TEST_MATRIX.md`, `PLANNER_HANDOFF.md` |
| Executed | read-only audit only; one scratch arithmetic check (not part of the repo) |
| Tests | **all NOT RUN** |
| Known blockers | master plan and `PROJECT_CONTEXT.md` unavailable (Q11); Rith's ref/worktree arrangement (Q1–Q2); local Windows/Java/DynamoDB environment not reproducible here |
| Highest risk | the **removed-destination version gap** (approval can rest on stale data; backend stays safe) plus the possibility that the board read is not atomic |
| Proposed first coding task | **V1 task 2–3:** write the A and V tests first, then `models.validate_snapshot` — the foundation every later function depends on. Do not start before Q1, Q2 and Q7 are answered and RVVK says continue |
