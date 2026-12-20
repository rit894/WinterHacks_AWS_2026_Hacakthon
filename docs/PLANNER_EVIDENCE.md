# WarmRoute Planner Verification Evidence (Phase 3e)

- **Date:** 2026-12-19
- **Backend reference commit (`warmroute-rith`, read-only):** `073e955add99201b0f17bb20ce572d8f6e13fe5b`
- **Planner commit (`RVVK`):** `af55db324cf44d6a6683722d87d58beb05005a59`
- **Environment:** macOS, Python `3.12.16`, pytest `9.0.2`, JDK 17 (`/opt/homebrew/opt/openjdk@17/bin/java`), DynamoDB Local `3.3.2` (`-inMemory` port `8000`), `local.local_api` (`http://127.0.0.1:3000`)
- **Reset script:** `../reset_backend.sh` (outside both repos) restarts DynamoDB Local `-inMemory`, re-runs `scripts.setup_local_db` and `scripts.seed_demo`, and reuses the running stateless `local.local_api` process (starting it if absent).

## 1. Unit Suite (integration skipped without `PLANNER_API_URL`)

```text
$ python -B -m pytest -q backend/tests
............................................................sssssssssss. [ 60%]
...............................................                          [100%]
108 passed, 11 skipped in 0.78s
```

## 2. Live Integration Runs (3 consecutive runs)

Command:
```bash
for run in 1 2 3; do
  ../reset_backend.sh && PLANNER_API_URL=http://127.0.0.1:3000 python -B -m pytest -v backend/tests/test_planner_integration.py
done
```

| Run | Result | Duration |
|---|---|---|
| Run 1 | `11 passed` | `19.93s` |
| Run 2 | `11 passed` | `19.96s` |
| Run 3 | `11 passed` | `19.53s` |

## 3. Scenario Table (`a–k`)

| Scenario | Test Function | Matrix ID(s) | Planner Functions Exercised | Status |
|---|---|---|---|---|
| a | `test_scenario_a_claim_race_and_refresh` | `A08c`, `C01` | `validate_snapshot`, `recommend_claims`, `materialize_claim_body` | PASSED |
| b | `test_scenario_b_full_demo_flow` | `D01–D05` | `validate_snapshot`, `recommend_claims`, `materialize_claim_body`, `propose_redistribution`, `materialize_reallocate_body` | PASSED |
| c | `test_scenario_c_partial_delivery_then_reallocate` | `R04`, `R14` | `validate_snapshot`, `propose_redistribution`, `materialize_reallocate_body` | PASSED |
| d | `test_scenario_d_insufficient_capacity_no_body_no_change` | `R03` | `validate_snapshot`, `propose_redistribution`, `explain_shortage`, `materialize_reallocate_body` | PASSED |
| e | `test_scenario_e_zero_target_demand_change` | *(no dedicated ID)* | `validate_snapshot`, `recommend_claims` | PASSED |
| f | `test_scenario_f_stale_versions_flagged_and_rejected` | `F04–F06` | `validate_snapshot`, `propose_redistribution`, `materialize_reallocate_body`, `check_freshness` | PASSED |
| g | `test_scenario_g_concurrent_demand_change_during_approval` | *(no dedicated ID)* | `validate_snapshot`, `propose_redistribution`, `materialize_reallocate_body` | PASSED |
| h | `test_scenario_h_blanket_jacket_isolation` | `A06`, `R18` | `validate_snapshot`, `recommend_claims` | PASSED |
| i | `test_scenario_i_inventory_conservation_every_step` | `D01–D05` | `validate_snapshot`, `recommend_claims`, `propose_redistribution`, `materialize_*` | PASSED |
| j | `test_scenario_j_planner_and_cli_never_mutate_board` | `X03` | `validate_snapshot`, `recommend_claims`, `propose_redistribution`, `check_freshness`, CLI (`subprocess`) | PASSED |
| k | `test_scenario_k_validate_snapshot_every_step` | `V17–V20`, `D01–D05` | `validate_snapshot` at all 8 steps including post-delivery & replay | PASSED |

## 4. Mutation Checks (scratch copies; real files verified unchanged)

Real file hashes before and after:
- `backend/algorithms/redistribution.py`: `sha256=73c87d836fc9...` (unchanged)
- `backend/algorithms/models.py`: `sha256=f155d0512416...` (unchanged)

| Mutant | Unit Suite (Phase 3b) | Live Integration Suite (Phase 3e) |
|---|---|---|
| M1: ignore shortage (`READY`) | CAUGHT (`7 failed, 41 passed`) | CAUGHT (`1 failed, 10 passed` — `test_scenario_d`) |
| M2: drop `own_old` correction | CAUGHT (`21 failed, 27 passed`) | CAUGHT (`7 failed, 4 passed` — `b, c, f, g, i, j, k`) |
| M3: ignore delivered history (`load = bundle.quantity`) | CAUGHT (`6 failed, 42 passed`) | CAUGHT (`1 failed, 10 passed` — `test_scenario_c`) |
| M4: freshness ignores removed destinations | CAUGHT (`2 failed, 46 passed`) | CAUGHT (`1 failed, 10 passed` — `test_scenario_f`) |
| M5: validator requires `request.delivered == live` | CAUGHT (`5 failed, 47 passed`) | CAUGHT (`1 failed, 10 passed` — `test_scenario_k`) |

## 5. Findings
None. No planner bugs and no backend/contract disagreements were observed.

## 6. Remaining `NOT RUN` Items (exact matrix ID comparison)

Automated scan of `docs/PLANNER_TEST_MATRIX.md` IDs against `backend/tests/test_*.py`:
- **Total IDs parsed:** `139`
- **Matched by name/tag in test files (`90`):** `A01–A14`, `C01`, `D01`, `D05`, `F01–F09`, `PR01–PR05`, `R01–R10`, `R12–R15`, `R18–R26`, `V01–V26`, `X01–X04` (plus gate labels `V1`, `V2`).
- **Covered by combined test functions (not individually named):** `R11` (`test_r10_and_r11_other_assignment_and_own_old`), `R16`, `R17` (`test_r15_r16_r17_unique_positive_int_stops`), `D02–D04` (`test_scenario_b_full_demo_flow`).
- **Genuinely `NOT RUN` (no dedicated test in this repo):**
  - `C02 C03 C04 C05 C06 C07 C08 C09` — additional concurrency/approval matrix cases beyond `C01` and scenario `g`
  - `D06` — additional demo variant not yet automated
  - `I01 I02 I03 I04 I05 I06 I07 I08` — additional retry/auth/error-handling matrix cases
  - `P01 P02 P03 P04 P05 P06 P07 P08` — P1 optional modules (`distance`, `routing`, `weather`, maps) deferred
  - `V3 V4 V6` — phase gate rows in the matrix
- **Not tested:** AWS deployment (all results are local DynamoDB Local on macOS).

---

## 7. Phase 4b Live Concurrency, Retry, Authorization & Parallel Item Results

- **Date:** 2026-12-19
- **Backend reference:** `rith@073e955add99201b0f17bb20ce572d8f6e13fe5b`
- **Unit suite (without `PLANNER_API_URL`):** `140 passed, 21 skipped in 1.82s`
- **Full live suite (3 consecutive runs, `test_planner_integration.py` + `test_planner_integration_extra.py`, reset before each run):**
  - Run 1: `21 passed in 33.57s`
  - Run 2: `21 passed in 33.75s`
  - Run 3: `21 passed in 34.12s`

| ID | Status | Evidence / Note |
|---|---|---|
| `C02` | PASSED | `test_c02_reallocate_vs_demand_edit` — backend `409`, board unchanged, `check_freshness` = `STALE_SNAPSHOT` |
| `C03` | PASSED | `test_c03_reallocate_vs_receipt` — backend `409` after receipt moved assignment version |
| `C04` | PASSED | `test_c04_other_assignment_consumes_b_capacity` — backend `409`, no partial write, conserved (`80` blankets) |
| `C05` | PASSED | `test_c05_new_destination_version_changed` — backend `409`, state unchanged |
| `C06` | PASSED | `test_c06_removed_destination_changed_before_commit` — `check_freshness` flags `STALE_SNAPSHOT`; observed backend returns `409` because `PATCH target 0->1` also bumps the linked assignment version while `A` is overcommitted |
| `C07` | PASSED | `test_c07_assignment_version_changed` — backend `409` |
| `C08` | PASSED | `test_c08_two_coordinators_approve_different_plans` — `[200, 409]`, conserved |
| `C09` | NOT RUN | MNSS browser UI test (requires renewed explicit approval in UI) |
| `I01` | PASSED | `test_i01_i02_i03_i05_idempotency_and_retries` — identical replay returns same `200` body |
| `I02` | PASSED | `test_i01_i02_i03_i05_idempotency_and_retries` — same key with different body returns `409` |
| `I03` | PASSED | `test_i01_i02_i03_i05_idempotency_and_retries` — simulated lost reply + retry = single commit |
| `I04` | NOT RUN | Transient DynamoDB `503` overlap fault injection not simulated in local harness |
| `I05` | PASSED | `test_i01_i02_i03_i05_idempotency_and_retries` — refresh then new key succeeds |
| `I06` | PASSED | `test_i06_authorization_and_non_coordinator_boards` — volunteer/manager reallocate `403`; manager board `E_REDACTED`; volunteer board `INVALID_SNAPSHOT` |
| `I07` | NOT RUN | MNSS frontend UI error-handling matrix |
| `I08` | NOT RUN | Runtime credential/network isolation check for planner process (static AST check `X01` already passes) |
| `D06` | PASSED | `test_d06_jackets_parallel_to_blankets` — independent ledgers (`blanket=50 available`, `jacket=20 delivered`) |

---

## 8. Phase 4c Final Verification

- **Date (UTC):** `2026-12-19T17:44:50Z`
- **Tested code commit (`RVVK`):** `de680a97248389c3afed8a334f627dca46b1da68` (later commits are docs only)
- **Backend reference commit (`warmroute-rith`, read-only):** `073e955add99201b0f17bb20ce572d8f6e13fe5b`
- **Environment:** macOS, `Python 3.12.16`, `pytest 9.0.2`, DynamoDB Local `Version: 3.3.2` (`-inMemory` port `8000`), `local.local_api` (`http://127.0.0.1:3000`)

### Final Test Results on `de680a97248389c3afed8a334f627dca46b1da68`
- **Unit suite (`python -B -m pytest -q backend/tests`):** `140 passed, 21 skipped in 1.79s`
- **Live suite (3 consecutive runs, reset before each):**
  - Run 1: `21 passed in 34.75s`
  - Run 2: `21 passed in 34.78s`
  - Run 3: `21 passed in 33.95s`
- **Demo script (`../reset_backend.sh && python -B -m scripts.planner_demo`):** `PASS: 50 registered = 50 delivered, replay unchanged, validate_snapshot ok at every step.`
- **CLI example diffs (`docs/planner_examples/*.json`):** all 8 examples regenerated with exact byte match and expected exit codes (`0`, `2`, `1`).

### Important Clarifications (`C06` and `I01/I02/I03/I05`)
- **`C06`:** the client-side `check_freshness` flags `STALE_SNAPSHOT`; the backend `409` in this scenario occurred only because the `PATCH` also flagged the linked assignment (`target < allocated + delivered`), so it does not show the removed-destination version gap is closed.
- **`I01`, `I02`, `I03`, `I05`:** these four IDs share one test function (`test_i01_i02_i03_i05_idempotency_and_retries`), and `I03` is a client-side replay of the same `Idempotency-Key`, not a network fault.

### Scratch Mutation Checks on `de680a97248389c3afed8a334f627dca46b1da68` (9/9 caught)
- `M1_ignore_shortage`: `exit=1 | 7 failed, 41 passed in 0.11s`
- `M2_drop_own_old`: `exit=1 | 21 failed, 27 passed in 0.29s`
- `M3_ignore_delivered_history`: `exit=1 | 6 failed, 42 passed in 0.13s`
- `M4_freshness_ignore_removed`: `exit=1 | 2 failed, 46 passed in 0.20s`
- `M5_validator_delivered_equality`: `exit=1 | 5 failed, 47 passed in 0.08s`
- `P0-1_empty_captured_allowed`: `exit=1 | 1 failed, 31 deselected in 0.03s`
- `P0-2_revert_outstanding_stop_check`: `exit=1 | 1 failed, 1 passed, 30 deselected in 0.03s`
- `P1-3_drop_missing_inventory_check`: `exit=1 | 1 failed, 3 passed, 28 deselected in 0.03s`
- `P1-4_drop_str_check_before_role_enum`: `exit=1 | 4 failed, 5 passed, 23 deselected in 0.06s`
- Real file hashes unchanged:
  - `backend/algorithms/models.py`: `c998941ef80e5d3fd1e252a4054e80abc011ce758783d8d8f3ca1130a2684feb`
  - `backend/algorithms/redistribution.py`: `1b50bcf1e0ee4be307fb2cb2d78ba46c29ad815a5883d048e8f0eaf4b3ddf462`

### Remaining `NOT RUN` Matrix IDs
- `C09`, `I07` (MNSS browser UI tests)
- `P01–P08` (P1 optional modules deferred)
- AWS deployment (all results are local DynamoDB Local on macOS)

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
