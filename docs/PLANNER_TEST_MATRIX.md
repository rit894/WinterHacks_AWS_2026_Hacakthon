# WarmRoute planner — test matrix (PLANNED)

**Owner:** RVVK · **Written:** 2026-12-19 · **Result column for every row: `NOT RUN`.**
Nothing below has been executed. A test is "passed" only when a future run records command, environment and output in the evidence record (§1.4). Import errors, syntax errors and infrastructure failures are **not** correctness evidence.

Companion documents: [`PLANNER_CONTRACT.md`](PLANNER_CONTRACT.md) (rules, arithmetic), [`PLANNER_HANDOFF.md`](PLANNER_HANDOFF.md), [`../RVVK.md`](../RVVK.md).

Priorities: **P0** must pass before integration; **P1** only after P0.

---

## 1. Conventions

### 1.1 Files (all PLANNED, proposals not facts)

| File | Contents | Phase |
|---|---|---|
| `backend/tests/test_algorithms.py` | A, V, R, F, PR, O, X families (pure; no DynamoDB, no network) — may split into `test_planner_*.py` with Rith's approval | V1–V2 |
| `backend/tests/test_planner_integration.py` | C, I, D families against the **actual local backend** (HTTP) | V3–V6 |
| `backend/tests/check_planner_mutations.py` | M family, copy-to-scratch mutation runner modelled on Rith's `check_r6_mutations.py` | V4 |
| `backend/tests/fixtures/planner/*.json` | planner fixtures (new RVVK-owned subfolder; needs Rith's OK because `tests/fixtures` exists) | V1 |

The brief proposed `data/shelters.json` and `data/donations.json`. They are **not planned**: `examples/board.json` already provides the fictional seed, and a duplicate with inconsistent IDs would be worse. Only `data/locations.geojson` (P1, ID-keyed) is planned.

### 1.2 Fixture catalogue

Existing, authoritative (read-only): `examples/board.json` (**FX-SEED**), `examples/demo_sequence.json`, `examples/zero_target.json`. New fixtures are small JSON boards using the **same field names**. `*` = versions derived by reading backend code (claim bumps bundle and request to v2; pickup bumps assignment to v2 and bundle to v3; the reduction bumps request to v3 and assignment to v3). They must be **cross-checked against a captured real run** (test D02) before being trusted.

| ID | Purpose | State |
|---|---|---|
| FX-SEED | initial claim | B1 blanket 50 available v1; A-blanket target 50 high v1; B-blanket target 30 normal v1; places C1, A, B |
| FX-TRANSIT | canonical reduction | B1 in_transit v3*; run-1 in_transit needsReview true v3, stops `[A 50/0]`; A target 20 alloc 50 high v3; B target 30 alloc 0 normal v1 |
| FX-PARTIAL | partial receipt first | FX-TRANSIT but stops `[A 50/10]`, A target 20 alloc 40 delivered 10; L=40 |
| FX-ZERO | A target 0 | FX-TRANSIT with A target 0 |
| FX-SHORT | shortage 20 | FX-ZERO (B cap 30 for L=50) |
| FX-JACKET | jackets | FX-TRANSIT with `item: jacket` everywhere, plus a blanket request to prove no substitution |
| FX-OTHER | other assignment holds allocation | A target 40 delivered 5 alloc 35; run-1 own 20, run-2 own 15 |
| FX-MANY | bound tests | N shelter requests; parametrised 29/30/31 affected |
| FX-REDACTED / FX-VOLUNTEER | role views | copies of manager and volunteer projections |
| FX-GEO (P1) | coordinates | fictional ID-keyed GeoJSON, no real sites |

Every fixture file carries `purpose`, `provenance`, `expected` and `units: "whole items"` keys in a sibling `_meta` object that the planner ignores (kept out of the board object so `strict_fields` still passes).

### 1.3 Proposed commands (adapt to the checkout; no global installs)

Planner-only tests need neither Java nor DynamoDB. In Rith's PowerShell convention (paths from `README.md`):

```powershell
$py = "D:\tools_for_aws\venvs\warmroute\bin\python.exe"      # or ...\Scripts\python.exe
& $py -B -m pytest -p no:cacheprovider -q --tb=short --basetemp=D:/tools_for_aws/pytest-tmp backend/tests/test_algorithms.py
& $py -B backend/tests/check_planner_mutations.py
# integration (needs the launcher from scripts\run_local.ps1 running in another terminal)
& $py -B -m pytest -p no:cacheprovider -q --tb=short --basetemp=D:/tools_for_aws/pytest-tmp backend/tests/test_planner_integration.py -s
# regression: the whole backend suite, count re-measured at the approved ref, not assumed
& $py -B -m pytest -p no:cacheprovider -q --tb=short --basetemp=D:/tools_for_aws/pytest-tmp backend/tests -s
```

Python 3.12 and pytest 9.0.2 are what `requirements.txt` pins. Property tests use `random.Random(seed)`; `hypothesis` is **not** a dependency and must not be added without review.

### 1.4 Evidence record (one per run; required before any "passed")

`date/time · operator · repo path · branch · HEAD SHA · backend ref SHA · OS · Python version · exact command · counts (passed/failed/skipped/blocked) · seeds used · failing test IDs with output · scratch dirs removed (Y/N) · `git status` clean for `backend/app/` (Y/N) · note "LOCAL — DynamoDB Local, not deployed AWS"`.

Baseline: run the full backend suite **before** and **after** adding planner files at the same ref. Record both counts. Never edit an existing test to make a number match.

---

## 2. A — Initial whole-bundle match (module `allocation`)

| ID | Pri | Target | Fixture | Operation | Expected | Invariant |
|---|---|---|---|---|---|---|
| A01 | P0 | `test_algorithms.py::test_a01_exact_fit` | FX-SEED | `recommend_claims` | B1 → `A-blanket` (open need 50, qty 50, slack 0), body = `{requestId, expectedBundleVersion:1, expectedRequestVersion:1}` | whole-bundle |
| A02 | P0 | `…::test_a02_open_need_49` | FX-SEED, A target 49 | recommend | no candidate; status `NO_ELIGIBLE_REQUEST`; skipped reason `insufficient_open_need` | 49<50 |
| A03 | P0 | `…::test_a03_no_split_25_25` | two requests open need 25 each | recommend | no candidate for either; no combined suggestion | no initial split |
| A04 | P0 | `…::test_a04_zero_target` | A target 0 | recommend | A not a candidate | cap 0 |
| A05 | P0 | `…::test_a05_fully_committed` | A target 50 allocated 50 | recommend | A not a candidate (open need 0) | `open_need=max(0,…)` |
| A06 | P0 | `…::test_a06_mixed_item` | jacket bundle, blanket request open need 50 | recommend | not a candidate | item match |
| A07 | P0 | `…::test_a07_bundle_not_available` | bundles `reserved`, `in_transit`, `delivered` | recommend | no candidates; skipped reason `bundle_not_available` each | status gate |
| A08 | P0 | `…::test_a08_no_requests` | board with bundle, no requests | recommend | `NO_ELIGIBLE_REQUEST`, no exception | empty list safe |
| A08b | P0 | `…::test_a08b_seed_b_blanket_not_eligible` | FX-SEED | recommend | `B-blanket` (target 30) absent although it has open need 30 | 30<50 |
| A08c | P0 | `…::test_a08c_matches_backend_claim_rule` | FX-SEED variants | for each variant also call the **local backend** `POST /bundles/B1/claim` | planner says eligible ⇔ backend returns 200 (one claim per fresh board) | compatibility with Rith's claim route |
| A08d | P0 | `…::test_a08d_planner_never_reserves` | FX-SEED | recommend twice | input deep-equal before/after; output identical | purity |

## 3. A09–A14 — Ranking

| ID | Pri | Target | Fixture | Expected |
|---|---|---|---|---|
| A09 | P0 | `test_a09_urgency_order` | 3 requests identical except urgency | `critical, high, normal` |
| A10 | P0 | `test_a10_tie_break_by_id` | identical urgency and open need | ascending `id`, repeatable 100× |
| A11 | P0 | `test_a11_shuffled_input` | permute lists (seeded, 50 shuffles) | byte-identical output |
| A12 | P0 | `test_a12_slack_ordering` | same urgency, open need 50/55/80 for qty 50 | 50, 55, 80 (best fit first) |
| A13 | P0 | `test_a13_missing_optional_signals` | board without coordinates/weather | ranking works; no exception; rationale omits proximity |
| A14 | P0 | `test_a14_all_equivalent` | three clones with different ids | order by id only |

## 4. V — Snapshot validation (`models.validate_snapshot`)

Each row is a parametrised group; every sub-case must return `ok=False`, the stated code and a `path`, leave the input deep-equal, and (for P0) never produce a READY proposal.

| ID | Pri | Cases (mutate FX-TRANSIT) | Code |
|---|---|---|---|
| V01 | P0 | duplicate request id; bundle id; assignment id; place id; duplicate stop `requestId` | E_DUP_ID |
| V02 | P0 | stop references absent request; assignment references absent bundle; request references absent shelter; bundle references absent point | E_MISSING_REF |
| V03 | P0 | `pointId` is a shelter; `shelterId` is a collection | E_ROLE |
| V04 | P0 | version 0, −1, `1.0`, `"1"`, `true`, `null` (each field) | E_VERSION |
| V05 | P0 | quantity −1, `2.5`, `true`, `"3"`, `null`; stop quantity 0 | E_QTY_TYPE / E_QTY_RANGE |
| V06 | P0 | stop `delivered` > `quantity` | E_QTY_RANGE |
| V07 | P0 | request `delivered` > `target` (e.g. target 0, delivered 5) | E_QTY_RANGE |
| V08 | P0 | `own_old` > `allocated` (allocated 10, stop outstanding 50) | E_OWN_OLD |
| V09 | P0 | blanket stop pointing at a jacket request | E_ITEM_MIX |
| V10 | P0 | missing top-level key; `requests` is an object; extra field `item` on Assignment; unknown enum `"urgent"` | E_TYPE / E_UNKNOWN_FIELD / E_ENUM |
| V11 | P0 | manager-redacted view (`volunteerId:"redacted"`, no bundles); volunteer view passed with `scope="coordinator"`; board with one request removed | E_REDACTED / E_PARTIAL / E_ALLOC_MISMATCH |
| V12 | P0 | `Σ stop.quantity ≠ bundle.quantity`; bundle `in_transit` but assignment `reserved`; two live assignments on one bundle; `inventory[]` off by 1; request `allocated` ≠ Σ outstanding; unreviewed excess | E_TOTALS / E_STATUS_MISMATCH / E_INVENTORY_MISMATCH / E_ALLOC_MISMATCH / E_UNREVIEWED_EXCESS |
| V13 | P0 | **legitimate** overcommit (A target 20 allocated 50, assignment flagged) | `ok=True` (must **not** be rejected) |
| V14 | P0 | boundary: target = delivered (cap 0) | `ok=True` |
| V15 | P0 | no mutation, no dedupe, no truncation: deep-copy before; `==` after for every V-case | purity |
| V16 | P0 | torn-read cases (V12 mismatch group) set `retryable=True`; schema errors set `False` | F10 behaviour |
| V17 | P0 | T1: board after fully completed delivery (assignment gone, bundle `delivered`, request & inventory carry delivered totals) | `ok=True` |
| V18 | P0 | T2: new donation after a previous completed delivery | `ok=True` |
| V19 | P0 | T3: completed assignment (gone) plus partially delivered live assignment simultaneously | `ok=True` |
| V20 | P0 | T4: historical delivered totals combined with active overcommitted live assignment flagged `needsReview` | `ok=True` |
| V21 | P0 | negative: `allocated ≠ Σ(live outstanding)` | `E_ALLOC_MISMATCH`, `retryable=True` |
| V22 | P0 | negative: `inventory.available`, `reserved`, or `inTransit` off from bundles/live stops | `E_INVENTORY_MISMATCH`, `retryable=True` |
| V23 | P0 | negative: per-item conservation broken (`available+reserved+inTransit+delivered ≠ Σ bundle.quantity`) | `E_INVENTORY_MISMATCH`, `retryable=True` |
| V24 | P0 | negative: `request.delivered < Σ(live stop.delivered)` | `E_DELIVERED_MISMATCH`, `retryable=True` |
| V25 | P0 | negative: `inventory.delivered ≠ Σ(request.delivered)` for an item | `E_DELIVERED_MISMATCH`, `retryable=True` |
| V26 | P0 | negative: live `in_transit` assignment missing bundle (`E_MISSING_REF`); two live assignments on one bundle (`E_STATUS_MISMATCH`) | rejected |
| V27 | P0 | P0-1: empty/incomplete/malformed `captured` metadata in `check_freshness` & CLI `freshness` | `INVALID_PROPOSAL` (CLI exit 1) |
| V28 | P0 | P0-2: overcommitted request with fully delivered stop (`outstanding=0`) and `needsReview=false` accepted; outstanding stop with `needsReview=false` rejected | `ok=True` / `E_UNREVIEWED_EXCESS` |
| V29 | P1 | P1-3: missing (`E_INVENTORY_MISSING`), duplicate (`E_INVENTORY_DUP`), unknown (`E_ENUM`) inventory rows rejected (`retryable=False`); both `blanket` & `jacket` accepted | rejected / `ok=True` |
| V30 | P1 | P1-4: unhashable/non-string enum fields (`None`, `bool`, `int`, `float`, `[]`, `{}`) and seeded fuzz test across `validate_snapshot` & CLI subprocess | structured error, never traceback |

*(Integration items `A08c`, `X03`, `C*`, `I*`, `D*` remain **NOT RUN**.)*

## 5. R01–R09 — Redistribution

| ID | Pri | Fixture | Expected stops (outstanding only) | Status / shortage |
|---|---|---|---|---|
| R01 | P0 | FX-TRANSIT | `A:20 (v3)`, `B:30 (v1)` | READY / 0 |
| R02 | P0 | FX-ZERO + a third request C (normal, target 40, allocated 0) | same urgency as B, none retained, so larger capacity first: `C:40`, `B:10`; A removed | READY / 0 |
| R03 | P0 | FX-SHORT | `B:30` | INSUFFICIENT_CAPACITY / 20; no body materialised |
| R04 | P0 | FX-PARTIAL | `A:10`, `B:30` | READY / 0; **never `A:20`** |
| R05 | P0 | caps sum exactly = L | all caps used | READY / 0 |
| R06 | P0 | caps sum = L−1 | all caps used | INSUFFICIENT_CAPACITY / 1 |
| R07 | P0 | no request of that item with cap>0 | none | INSUFFICIENT_CAPACITY / L (not NO_ELIGIBLE_REQUEST) |
| R08 | P0 | FX-TRANSIT after A target raised back to 50 | A:50 only | READY, `noop=true` (identical to current stops) |
| R09 | P0 | any | call 100×; deep-compare input and outputs | identical, no side effects |

## 6. R10–R19 — Accounting

| ID | Pri | Fixture | Expected |
|---|---|---|---|
| R10 | P0 | FX-OTHER | other assignment's 15 excluded from this plan's moves; cap_A = 20 |
| R11 | P0 | FX-OTHER | own previous 20 restored into capacity (cap_A uses `other=15`, not `35`) — mutation M01 must fail this |
| R12 | P0 | FX-OTHER | `request.delivered` includes other assignments' receipts; cap uses it |
| R13 | P0 | FX-PARTIAL | removed destination with history: no stop emitted; history untouched (planner emits no `delivered`) |
| R14 | P0 | FX-PARTIAL variant, A retained | body quantity = new outstanding only; resulting A total = outstanding + delivered computed in the oracle |
| R15 | P0 | 5 destinations | unique `requestId`s |
| R16 | P0 | any READY | every stop `quantity ≥ 1`; no zero stop |
| R17 | P0 | any READY | each `quantity` is `int` (not bool/float) |
| R18 | P0 | FX-JACKET | jacket plan equals the blanket mirror; blanket request never selected |
| R19 | P0 | assignment `status:"delivered"` or `L=0` | `NOT_APPLICABLE` |
| R19b | P0 | any READY | conservation: `Σ x = L`, Σ Δallocated = 0, inventory totals unchanged |

## 7. R20–R26 — Status gates and bounds

| ID | Pri | Fixture | Expected |
|---|---|---|---|
| R20 | P0 | assignments `reserved`, `cancelled`, `delivered` | `NOT_APPLICABLE` each |
| R21 | P0 | `in_transit`, `needsReview=false`, valid | READY allowed (coordinator may revise) |
| R22 | P0 | FX-MANY: `|old ∪ new| = 30` vs `31` | READY at 30; `LIMIT_EXCEEDED` at 31 |
| R23 | P0 | FX-MANY: `|history ∪ new| = 30` vs `31` | same |
| R24 | P0 | caps sum ≥ L but 31 keys needed by policy order, 30 by capacity order | second pass READY with note "reordered to fit backend limits" |
| R25 | P0 | caps sum ≥ L but unreachable within bounds after exact fallback | `LIMIT_EXCEEDED`, message distinguishes from shortage, **never** says "no capacity" |
| R26 | P0 | any INVALID snapshot | `INVALID_SNAPSHOT`, `stops=()`, no body |

## 8. F — Freshness and body materialisation (added; not in brief)

| ID | Pri | Operation | Expected |
|---|---|---|---|
| F01 | P0 | `materialize_reallocate_body` on READY | exact keys `{expectedVersion, stops[{requestId, quantity, expectedRequestVersion}]}`; no extras; versions equal captured |
| F02 | P0 | materialise on INSUFFICIENT_CAPACITY / LIMIT_EXCEEDED / INVALID / STALE | raises `NotReady`; no dict |
| F03 | P0 | fresh board identical | `FRESH` |
| F04 | P0 | assignment version +1 | `STALE_SNAPSHOT`, `recomputeRequired` |
| F05 | P0 | new destination version +1 | `STALE_SNAPSHOT` |
| F06 | P0 | **removed old destination** version +1 (Example 7) | `STALE_SNAPSHOT` |
| F07 | P0 | unrelated considered request version +1 | `FRESH` with `advisory` entry |
| F08 | P0 | fresh board invalid/redacted | `INVALID_SNAPSHOT` |
| F09 | P0 | no code path invents a version (grep for literals in planner source; every `expected*Version` traceable to input) | static check |

## 9. PR — Property and oracle tests (two independent arithmetic checks)

Oracle 1 is **example-based** (R-family with hand-computed expected values). Oracle 2 is **seeded generation + independent exhaustive enumeration**. The oracle must not call planner code.

| ID | Pri | Method | Assertions |
|---|---|---|---|
| PR01 | P0 | `Random(seed)` generates valid complete coordinator snapshots (≥ 1,000 per seed; seeds 1..20 recorded) | non-mutation; determinism; `0 ≤ x ≤ cap`; stops positive ints; items equal; unique ids; versions copied from input; `Σ x + shortage = L`; READY ⇔ shortage 0 and bounds ok; Σ Δallocated = 0 |
| PR02 | P0 | tiny cases (≤ 5 requests, caps ≤ 6, L ≤ 15): brute-force `itertools.product` | `READY ⇔ ∃ allocation with Σ=L`; planner's allocation is one of them |
| PR03 | P0 | generator also emits corrupt variants (one mutation each from V01–V12) | never READY; never exception other than a returned finding |
| PR04 | P0 | independent ledger: apply the READY plan to a copy of the board using a tiny separate reference model (not planner code) | after applying, `allocated' ≤ target − delivered` for every changed request; inventory conservation holds |
| PR05 | P0 | shuffle input order | output identical |

A scratch version of PR02 was already run on 2026-12-19 (20,000 cases, seed 7, all agreed). That scratch is **not** evidence for the repository; the repository test still must be written and run.

## 10. X — Purity and boundaries

| ID | Pri | Check |
|---|---|---|
| X01 | P0 | module imports contain no `socket`, `http`, `urllib`, `requests`, `boto3`, `random`, `time`, `datetime.now`, `os.environ` (AST check) |
| X02 | P0 | planner functions return new objects; input `deepcopy` equals input after every call |
| X03 | P0 | planner cannot write: running the integration suite, `GET /board` before and after calling the planner is identical |
| X04 | P0 | planner never emits an `Idempotency-Key` |

## 11. C — Concurrency and approval (integration; actual local backend)

Backend suites that already exist on `rith` (race tests, HTTP claim races) are **evidence for Rith's claim**; RVVK cites them and adds only the planner-specific cases. Re-running them is NOT RUN here.

| ID | Pri | Scenario | Expected |
|---|---|---|---|
| C01 | P0 | two volunteers `POST /bundles/B1/claim` concurrently with separate keys, both picked from the planner's top candidate | exactly one 200, one 409; one assignment; inventory `reserved=50`, available 0; the loser refreshes and the planner then returns `NO_ELIGIBLE_REQUEST` for B1 |
| C02 | P0 | reallocation vs demand edit: plan on v3; manager changes target before commit | backend 409; board unchanged; planner `check_freshness` = STALE on refetch |
| C03 | P0 | reallocation vs receipt: manager receives before commit | backend 409 (assignment version changed) |
| C04 | P0 | another assignment consumes capacity in B between plan and commit | backend 409 (version) or `Shortage` 409; no partial write |
| C05 | P0 | `expectedRequestVersion` of a new destination changed | 409; state unchanged |
| C06 | P0 | removed destination A changed to v4 before the backend read | **documents the gap**: backend commits if still arithmetically valid; test records actual behaviour, planner `check_freshness` before approval would have flagged it. Expected result written by observation, not assumed |
| C07 | P0 | assignment version changed | 409 |
| C08 | P0 | two coordinators approve different plans for the same assignment | one 200, one 409; final state equals exactly one plan; inventory conserved |
| C09 | P0 | any stale result | UI requires renewed explicit approval (MNSS browser test; planner side asserts STALE) |

## 12. I — Retries, authorisation and error handling

| ID | Pri | Scenario | Expected |
|---|---|---|---|
| I01 | P0 | replay same key + identical body | same 200 body; no second change |
| I02 | P0 | same key, different body | 409 key reuse; no change |
| I03 | P0 | lost response simulated (client drops reply), retry same key/body | single commit |
| I04 | P0 | transient overlap/503 retry | same key/body; never a new plan |
| I05 | P0 | refresh then different intent | **new** key |
| I06 | P0 | planner fed manager/volunteer board for redistribution | `INVALID_SNAPSHOT`/`NOT_APPLICABLE`; no proposal |
| I07 | P0 | UI handling matrix for 400/401/403/404/409/409-capacity/503 | one message each, no state fabricated (MNSS) |
| I08 | P0 | planner process holds no credentials and issues no HTTP | static + runtime check |

## 13. D — End-to-end demonstration (local HTTP; ledger from the brief)

| ID | Pri | Scenario | Pass condition |
|---|---|---|---|
| D01 | P0 | full story: register 50 → concurrent claim → pickup → A lowers 50→20 → planner 20/30 → coordinator approves → A receives 20 → B receives 30 | ledger rows exactly: Donate 50/0/0/0; Claim 0/50/0/0; Pickup 0/0/50/0; Reduction 0/0/50/0; Approve 0/0/50/0; A recv 0/0/30/20; B recv 0/0/0/50; replay 0/0/0/50 — **at every step** `available+reserved+inTransit+delivered = 50` |
| D02 | P0 | captured board after step "reduction" equals FX-TRANSIT field-for-field | validates `*` versions |
| D03 | P0 | partial receipt (A 10) then reduction then plan | `A:10, B:30`; total delivered ends 50 |
| D04 | P0 | exactly two distinct receipts; replay of the first receipt body+key unchanged | receipts = 2 |
| D05 | P0 | shortage scenario (FX-SHORT) | planner INSUFFICIENT_CAPACITY; no reallocate sent; 50 still in transit; review still true; no fabricated receipt |
| D06 | P0 | jackets scenario in parallel to blankets | independent ledgers; no cross-item |

All D tests are **LOCAL** (DynamoDB Local via `scripts/run_local.ps1`). They are labelled "local, not deployed AWS". Evidence is split into: backend evidence (Rith), planner evidence (RVVK), frontend evidence (MNSS).

## 14. P — Optional (P1)

| ID | Pri | Check | Expected |
|---|---|---|---|
| P01 | P1 | missing coordinates for a place | proximity omitted; ranking still works |
| P02 | P1 | NaN, ±Inf, lat 91, lon −181, strings | rejected with finding; no crash |
| P03 | P1 | identical coordinates; equal distances | distance 0; tie-break by id |
| P04 | P1 | weather fresh / stale (>30 min, injected clock) / timeout / invalid payload | labelled; stale never shown as live; failure continues without weather |
| P05 | P1 | severe weather alone | never produces an "emergency" label; urgency unchanged |
| P06 | P1 | tests run with network disabled | all pass; fake adapter only |
| P07 | P1 | map tile/basemap fails | accessible fallback list shown; core approve flow unaffected |
| P08 | P1 | attribution and "schematic route" label present | present on every map |

## 15. M — Negative / mutation checks (disposable scratch only)

Runner copies the planner files to a temp directory, applies **one** change at a time, runs the A/R/V/PR tests and expects a failure. Real files must be byte-identical afterwards (record SHA-256 before and after). Result vocabulary: CAUGHT / NOT CAUGHT / EQUIVALENT (with justification) / UNVERIFIED.

| ID | Mutation | Must be caught by |
|---|---|---|
| M01 | omit `own_old` correction (`other = allocated`) | R04, R10, R11, Ex.4 |
| M02 | use full bundle quantity instead of remaining `L` | R04, R19b |
| M03 | remove item check | R18, A06, V09 |
| M04 | ignore shortage (return READY with shortage>0) | R03, R06, D05 |
| M05 | fabricate/hard-code a version | F01, F09 |
| M06 | drop removed-destination versions from capture | F06 |
| M07 | include `delivered` in stop quantity | R04, R14 |
| M08 | allow zero-quantity stop | R16 |
| M09 | accept `bool` as int | V05 |
| M10 | remove the 30-key bound | R22, R23 |
| M11 | unstable sort (drop id tie-break) | A10, A11, PR05 |
| M12 | mutate the input | X02, V15 |
| M13 | allow `reserved` assignments | R20 |
| M14 | treat legit overcommit as invalid | V13 |
| M15 | skip `E_ALLOC_MISMATCH` | V11, V12 |

Targets: all M-rows CAUGHT, or EQUIVALENT with written justification. Any NOT CAUGHT blocks the phase gate.

## 16. Gates

| Gate | Condition |
|---|---|
| V1 | A, A09–A14, V, R-fixtures designed; A08c compatibility test written |
| V2 | R01–R26, F, PR, X, M written; Examples 1–7 each have a test |
| V3 | C, I run against local backend; baseline suite before/after recorded |
| V4 | all P0 rows executed with evidence; all M CAUGHT |
| V6 | D01–D06 with split evidence (backend / planner / frontend), all labelled local |

Critical blockers from the brief map to: double claim (C01), inventory loss (D01, R19b, PR04), incomplete snapshot (V11, V12), vanishing delivered history (R13, M07), shortage committed (R03, D05, F02), stale accepted (F03–F08), planner writes (X03), cloud claim from local run (evidence note).

---

## 17. Status Alignment (`RVVK` tested code `de680a9` vs `docs/PLANNER_EVIDENCE.md`)

- **PASSED (unit & property):** `A01–A08b`, `A08d`, `A09–A14`, `V01–V30`, `R01–R26` (`R11` in `test_r10_and_r11_other_assignment_and_own_old`; `R16`, `R17` in `test_r15_r16_r17_unique_positive_int_stops`), `F01–F09`, `PR01–PR05`, `X01`, `X02`, `X04`.
- **PASSED (live HTTP integration against `rith@073e955`):** `A08c`, `C01–C08`, `D01–D06` (`D02–D04` covered inside `test_scenario_b_full_demo_flow` / `test_scenario_c_partial_delivery_then_reallocate`), `I01–I03`, `I05`, `I06`, `X03`.
- **Mutation checks (scratch copies, 9/9 caught):** `M1–M5`, `P0-1`, `P0-2`, `P1-3`, `P1-4`.
- **NOT RUN:**
  - `C09`, `I07` — MNSS browser UI tests
  - `P01–P08` — P1 optional modules (`distance`, `routing`, `weather`, maps) deferred
  - `V3`, `V4`, `V6` — phase gate rows in `RVVK.md`, not individual pytest functions
  - AWS deployment (all results are local DynamoDB Local `3.3.2` on macOS)

### Follow-up verification against rith 073e955

182 passed in a combined scratch checkout. The 140 prior unit/property cases and 20 new safety cases ran alongside 21 existing HTTP cases and one new HTTP fault test. The HTTP run used the real local API with loopback Moto 5.2.7 storage and a temporary per-reset seeded table harness replacing the external reset script. This is separate from the earlier DynamoDB Local results. No AWS deployment or browser coverage is implied.

- I04 passed on Moto. `test_planner_retry.py` injects transaction conflicts through the backend retry budget, checks 503 and unchanged board, then retries and replays the identical claim once each. Run with the backend store fixture in a combined checkout using `python -m pytest -q backend/tests/test_planner_retry.py`. Standalone RVVK skips this backend-dependent test.
- I08 passed. `python -m pytest -q backend/tests/test_planner_safety.py` exercises all three CLI commands in clean subprocesses with an empty home, no AWS environment and a Python socket audit guard. It also tests malformed and incomplete approvals.
- C09 and I07 require MNSS browser verification. The removed-destination race window remains as described in the contract.

### Strict verification update — 20 December 2026

The combined run against backend 073e955 passed 196 cases including 21 HTTP scenarios and one retry fault injection. The storage fixture used Moto 5.2.7 on loopback. The 174 standalone cases include 500 deterministic comparisons with exhaustive capacity search inside one test. All 15 isolated mutation cases produced assertion failures after a clean baseline.

Run from the project root with Python and pytest:

- Standalone mutation audit: `python -B -m backend.tests.check_planner_mutations`.
- Combined checkout with the backend dependencies and DynamoDB Local installed: set `$env:PLANNER_ISOLATED='1'` in PowerShell and run `python -m pytest -q backend/tests/test_planner_integration.py backend/tests/test_planner_integration_extra.py backend/tests/test_planner_retry.py`. The integration fixtures use fresh loopback tables without an external Bash reset script.
- Browser checks C09 and I07, AWS deployment and atomic version checks for dropped shelters remain outside the planner. No API changes.
