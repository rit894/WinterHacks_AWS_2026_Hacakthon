# R6 Adversarial Review

All test references below are local `pytest` cases under `backend/tests/` executed against DynamoDB Local 3.3.1 (in-memory). Names omit the `backend/tests/` prefix. The provisional nine-route API contract is unchanged. Live AWS behavior remains UNVERIFIED and outside R3 Local.

---

## 1. Transaction Guard Review

### Common transactional guards across R6 writes (`change_need`, `reallocate`, `receive`)

| Condition | Failure if absent | Failing test |
|---|---|---|
| Verified Cognito access token (`token_use == "access"`), non-empty `sub`, single recognized group matching active `USER#<sub>` record | Forged identity, ID/refresh token accepted, disabled or mismatched user acts | `test_handler.py::test_invalid_identity_or_token_type`, `test_r6_matrix.py::test_inf02_inactive_user_with_matching_sub_denied` |
| Commit-time `ConditionCheck` on `USER#<sub>` version | User deactivated or shelter membership revoked mid-flight still commits | `test_r6_races.py::test_revocation_before_receipt_commit`, `test_r6_matrix.py::test_c17_concurrent_membership_change` |
| Idempotency scope = `(actor, action, resource, key)` + canonical payload hash + 7-day in-code expiry check (`expiresAt > now`) before transition guards | Cross-user replay leak, mismatched-payload silent acceptance, or delayed DynamoDB TTL blocking key reuse | `test_database.py::test_authenticated_replay_before_transition_guard`, `test_database.py::test_expiry_ignores_delayed_ttl`, `test_receive.py::test_partial_history_and_final_replay` |
| Receive replay verifies `stored["shelterScope"] <= user["shelterIds"]` | Manager whose shelter membership was revoked replays cached receipt data | `test_r6_matrix.py::test_r26_receive_replay_denied_after_shelter_revoked` |
| Atomic `EVENT#` insert, single `+1` version increment per changed record, unique transaction keys, 32 KiB record cap, 4 MiB / 100-action transaction cap | Lost audit trail, skipped/reused version numbers, duplicate key overwrite, or DynamoDB transaction error | `test_database.py::test_preflight_bounds`, `test_r6_matrix.py::test_inf_version_increment_exactly_once`, `test_success.py::test_success_matrix` |

### `PATCH /requests/{id}` (`change_need` — `backend/app/requests.py`, `4 + 2A` tx actions)

| Condition | Failure if absent | Failing test |
|---|---|---|
| Role is `shelter_manager` and `request["shelterId"] in user["shelterIds"]` (enforced in both `auth.py` and `requests.py`) | Foreign shelter manager or other role modifies demand | `test_handler.py::test_wrong_shelter_or_spoofed_shelter`, `test_r6_matrix.py::test_c16_inconsistent_commitments_and_direct_ownership` |
| Client `expectedVersion == request["version"]` and commit-time `#v = :v` on `REQUEST#<id>` | Stale demand update overwrites concurrent change or loses allocation updates | `test_change_need.py::test_review_and_reclaim`, `test_r6_matrix.py::test_r6_stale_commit_guards[change_need]` |
| Integer `target >= 0` and `target >= request["delivered"]` | Negative target or target below already-delivered units accepted | `test_change_need.py::test_review_and_reclaim`, `test_inventory.py::test_invalid_units[-1]`, `test_receive.py::test_partial_history_and_final_replay` |
| Full paginated `Query` of `REQUEST#<id>` / `ACTIVE#` links (following `LastEvaluatedKey`), cap `<= 30` affected assignments | Truncated first page leaves assignments unflagged; `> 30` overflows transaction budget | `test_r6_boundaries.py::test_paged_links`, `test_change_need.py::test_review_bound[31]` |
| Sum of `ACTIVE#` link quantities equals `request["allocated"]`; each link matches assignment outstanding stop, item, and active status (`reserved` or `in_transit`) | Missing/corrupted link or delivered/cancelled assignment silently accepted | `test_r6_boundaries.py::test_demand_edges`, `test_r6_matrix.py::test_c16_inconsistent_commitments_and_direct_ownership` |
| `review = target < request["allocated"] + request["delivered"]` flags **every** linked `reserved` and `in_transit` assignment (`needsReview=True`, version `+1`) with commit-time `#v = :v` on each link and assignment | Overcommitted reservation picked up or overcommitted transit stop delivered; lost update when two operations touch same assignment | `test_change_need.py::test_review_and_reclaim`, `test_reallocate.py::test_reallocate`, `test_change_need.py::test_review_bound[10]`, `test_r6_matrix.py::test_r6_stale_commit_guards[change_need]` |
| When `review` is `False`, `ConditionCheck` assignments without clearing `needsReview`; physical stock (`BUNDLE`) and `allocated`/`ACTIVE#` commitments remain unchanged | Raising one shelter's target clears review needed by another shelter, or stock/commitments are silently deleted | `test_r6_boundaries.py::test_failed_plan_and_history`, `test_r6_matrix.py::test_c11_stock_and_commitments_preserved` |

### `POST /assignments/{id}/reallocate` (`reallocate` — `backend/app/delivery.py`, `5 + 2U` tx actions)

| Condition | Failure if absent | Failing test |
|---|---|---|
| Role is `coordinator` | Volunteer or shelter manager rewrites delivery plan | `test_handler.py::test_permission_matrix[volunteer-POST-/assignments/example-id/reallocate]` |
| Assignment `status == "in_transit"` and client `expectedVersion == assignment["version"]` (checked before body validation) | Reserved/cancelled/delivered assignment reallocated; stale version returns wrong status or overwrites plan | `test_r6_boundaries.py::test_lifecycle`, `test_r6_matrix.py::test_ra02_assignment_status_isolated_from_bundle`, `test_r6_matrix.py::test_ra03_stale_assignment_version_checked_before_body_sum` |
| `BUNDLE` is `in_transit`, `activeAssignmentId == aid`, matching item/qty/delivered, and commit-time `db.guard(bundle)` | Wrong or detached bundle reallocated; concurrent bundle mutation passes | `test_r6_boundaries.py::test_broken_summaries[BUNDLE#B1-changes0-409]`, `test_r6_matrix.py::test_r6_stale_commit_guards[reallocate]` |
| Non-empty stops, positive integer quantities, unique `requestId`s, `sum(new) == quantity - deliveredQuantity`, compatible item | Duplicate stop overwrites quantity, stock invented or lost mid-transit, or jackets sent to blanket request | `test_r6_matrix.py::test_a09_reallocate_bad_stop_quantities`, `test_r6_matrix.py::test_ra06_duplicate_stop_isolated_from_sum_check`, `test_reallocate.py::test_reallocate`, `test_r6_boundaries.py::test_failed_plan_and_history` |
| Bounds: `len(old \| new) <= 30` affected requests AND `len(history \| new) <= 30` total stops | Exceeds transaction/record bounds when dropping old stop or keeping historical delivered stops | `test_r6_matrix.py::test_ra10_affected_31_while_new_stops_30`, `test_r6_boundaries.py::test_destination_bounds` |
| Client `expectedRequestVersion` on all submitted stops + strong read & commit-time version check on **all** affected requests (added, retained, zero-delta, and removed) | Stale shelter need accepted; removed request modified mid-flight suffers lost update | `test_reallocate.py::test_reallocate`, `test_reallocate.py::test_removed_request_version`, `test_r6_matrix.py::test_r6_stale_commit_guards[reallocate]` |
| Capacity math excludes this assignment's own current commitment (`others = allocated - previous`), applies net delta (`allocated + delta`), rejects total `shortage > 0` with 409 preserving `needsReview` | Double-counting blocks valid split, overwrites other assignments' allocations, or over-allocates shelter | `test_reallocate.py::test_reallocate`, `test_r6_matrix.py::test_a12_others_allocations_preserved`, `test_r6_boundaries.py::test_failed_plan_and_history`, `test_r6_matrix.py::test_a20_failed_reallocate_preserves_review` |
| Commitment updates: conditional insert (`attribute_not_exists(pk)`) for new stops, single versioned update for changed stops, `remove_link` for removed stops, `guard` for zero-delta stops | Orphan/duplicate `ACTIVE#` links or stale commitment overwritten | `test_r6_matrix.py::test_a13_net_deltas_and_zero_delta_guard`, `test_r6_matrix.py::test_a15_new_commitment_conditional`, `test_r6_matrix.py::test_a16_existing_commitment_updated_once` |
| Delivered historical stops (`delivered > 0`) retained in `assignment.stops`, receipts untouched, `needsReview` cleared only on commit | Delivery history erased on redistribution or assignment stays stuck in review | `test_receive.py::test_partial_history_and_final_replay`, `test_reallocate.py::test_reallocate` |

### `POST /assignments/{id}/receive` (`receive` — `backend/app/delivery.py`, `8` tx actions)

| Condition | Failure if absent | Failing test |
|---|---|---|
| Role is `shelter_manager`, `requestId` matches a stop on the assignment (`auth.py`), and `request["shelterId"] in user["shelterIds"]` (both `auth.py` and `delivery.py`) | Unauthorized role or foreign shelter confirms another shelter's receipt | `test_handler.py::test_permission_matrix`, `test_handler.py::test_receipt_requires_matching_assignment_stop`, `test_r6_matrix.py::test_r04_direct_receive_ownership` |
| Assignment `in_transit`, client & commit `expectedVersion`, `needsReview is False`, and `remaining.get(rid) > 0` | Receive against reserved/cancelled/completed, under-review, or already-completed stop | `test_r6_boundaries.py::test_lifecycle`, `test_r6_matrix.py::test_rc05_review_block_isolated_from_target_bound`, `test_r6_matrix.py::test_rc06_non_outstanding_stop_checked_before_destinations` |
| Quantity is positive integer, `amount <= remaining[rid]`, `amount <= request["allocated"]`, `request["delivered"] + amount <= request["target"]`, matching `ACTIVE#` link | Zero/negative/fractional receipt, stop overdelivery, or delivery beyond allocation/target | `test_receive.py::test_partial_history_and_final_replay`, `test_r6_matrix.py::test_r16_split_stop_overdelivery`, `test_r6_boundaries.py::test_broken_summaries` |
| Atomic accounting: `stop.delivered += amount`, `assignment.deliveredQuantity += amount`, `bundle.deliveredQuantity += amount`, `request.allocated -= amount`, `request.delivered += amount`, `ACTIVE#` link decremented or deleted, immutable `RECEIPT#` inserted (`attribute_not_exists(pk)`), bundle/assignment version-guarded | Stock conservation drift, double counting, missing/overwritten receipt, or lost concurrent update | `test_receive.py::test_partial_history_and_final_replay`, `test_r6_boundaries.py::test_receipt_collision`, `test_r6_matrix.py::test_r6_stale_commit_guards[receive]` |
| Final receipt (`total == quantity`) sets both assignment and bundle `status = "delivered"` and removes `bundle.activeAssignmentId` exactly once | Completed bundle remains `in_transit`, stays pinned to `activeAssignmentId`, or completes twice | `test_receive.py::test_partial_history_and_final_replay`, `test_r6_races.py::test_serial_orders[finals]` |
| Response projects only stops belonging to caller's `shelterIds` with `volunteerId = "redacted"` | Shelter manager sees another shelter's stop quantities or volunteer identity | `test_success.py::test_success_matrix` |

---

## 2. Data-Driven Mutation Results (`backend/tests/check_r6_mutations.py`)

Run in one command (`& D:/tools_for_aws/venvs/warmroute/bin/python.exe -B backend/tests/check_r6_mutations.py`, 2026-12-19, LOCAL) against disposable scratch copies outside the repository (`D:/tools_for_aws/r6-mutation-scratch`, removed after completion; `backend/app/*.py` verified byte-identical). Syntax, import, and infrastructure errors are rejected as evidence (`UNVERIFIED`).

- **Initial run:** `CAUGHT=61, NOT CAUGHT=7, EQUIVALENT=2, UNVERIFIED=0`. Seven guards were masked by outer checks (`RA-02`, `RA-03`, `RA-06`, `RA-10`, `RC-05`, `RC-06`, and `INF-02` where `test_handler.py`'s inactive user fixture omitted `"sub"`). Seven targeted controlled-inconsistency tests were added to `backend/tests/test_r6_matrix.py`.
- **Final rerun (`1m41s`, exit 0):** **`70 mutations: CAUGHT=68, NOT CAUGHT=0, EQUIVALENT=2, UNVERIFIED=0`**.

| ID | Group | Guard / Update | Status | Test / Explanation |
|---|---|---|---|---|
| CN-01 | `change_need` | Direct shelter ownership guard | CAUGHT | `test_c16_inconsistent_commitments_and_direct_ownership` |
| CN-02 | `change_need` | Client `expectedVersion` check | CAUGHT | `test_review_and_reclaim` |
| CN-03 | `change_need` | Transaction request version condition | CAUGHT | `test_r6_stale_commit_guards[change_need]` |
| CN-04 | `change_need` | Negative target integer check | CAUGHT | `test_invalid_units[-1]` |
| CN-05 | `change_need` | Target below delivered check | CAUGHT | `test_partial_history_and_final_replay` |
| CN-06 | `change_need` | Include `allocated` in review trigger | CAUGHT | `test_review_and_reclaim` |
| CN-07 | `change_need` | Paginated `ACTIVE#` link query traversal | CAUGHT | `test_paged_links` |
| CN-08 | `change_need` | Sum of `ACTIVE#` links equals `allocated` | CAUGHT | `test_demand_edges` |
| CN-09 | `change_need` | Bound 31/30 affected assignments | CAUGHT | `test_review_bound[31]` |
| CN-10 | `change_need` | Linked assignment status/item guard | CAUGHT | `test_c16_inconsistent_commitments_and_direct_ownership` |
| CN-11 | `change_need` | Flag `reserved` assignments on reduction | CAUGHT | `test_review_and_reclaim` |
| CN-12 | `change_need` | Flag `in_transit` assignments on reduction | CAUGHT | `test_reallocate` |
| CN-13 | `change_need` | Flag all linked assignments (not only first) | CAUGHT | `test_review_bound[10]` |
| CN-14 | `change_need` | Preserve `needsReview` when `review=False` | CAUGHT | `test_failed_plan_and_history` |
| CN-15 | `change_need` | Transaction assignment version condition (`review=True`) | CAUGHT | `test_r6_stale_commit_guards[change_need]` |
| CN-16 | `change_need` | Transaction `ACTIVE#` link version guard | CAUGHT | `test_r6_stale_commit_guards[change_need]` |
| CN-17 | `change_need` | Preserve `allocated` stock on demand reduction | CAUGHT | `test_c11_stock_and_commitments_preserved` |
| RA-01 | `reallocate` | Coordinator-only role permission | CAUGHT | `test_permission_matrix[volunteer-POST-/assignments/example-id/reallocate]` |
| RA-02 | `reallocate` | In-transit lifecycle guard | CAUGHT | `test_ra02_assignment_status_isolated_from_bundle` |
| RA-03 | `reallocate` | Client assignment `expectedVersion` guard | CAUGHT | `test_ra03_stale_assignment_version_checked_before_body_sum` |
| RA-04 | `reallocate` | Bundle `activeAssignmentId` and status check | CAUGHT | `test_broken_summaries[BUNDLE#B1-changes0-409]` |
| RA-05 | `reallocate` | Transaction bundle version guard | CAUGHT | `test_r6_stale_commit_guards[reallocate]` |
| RA-06 | `reallocate` | Duplicate destination rejection | CAUGHT | `test_ra06_duplicate_stop_isolated_from_sum_check` |
| RA-07 | `reallocate` | Full outstanding coverage sum check | CAUGHT | `test_reallocate` |
| RA-08 | `reallocate` | Compatible item check | CAUGHT | `test_failed_plan_and_history` |
| RA-09 | `reallocate` | Stop positive integer quantity type check | CAUGHT | `test_a09_reallocate_bad_stop_quantities` |
| RA-10 | `reallocate` | Bound `> 30` affected requests | CAUGHT | `test_ra10_affected_31_while_new_stops_30` |
| RA-11 | `reallocate` | Bound `> 30` retained + new stops | CAUGHT | `test_destination_bounds` |
| RA-12 | `reallocate` | Client `expectedRequestVersion` check on stops | CAUGHT | `test_reallocate` |
| RA-13 | `reallocate` | Transaction request version condition (incl. removed) | CAUGHT | `test_removed_request_version` |
| RA-14 | `reallocate` | Transaction zero-delta request version guard | CAUGHT | `test_r6_stale_commit_guards[reallocate]` |
| RA-15 | `reallocate` | Own-commitment exclusion in capacity math | CAUGHT | `test_reallocate` |
| RA-16 | `reallocate` | Shortage capacity rejection | CAUGHT | `test_failed_plan_and_history` |
| RA-17 | `reallocate` | Net delta allocation arithmetic | CAUGHT | `test_a12_others_allocations_preserved` |
| **RA-18a** | `reallocate` | New commitment pre-check (`if link is not None: raise db.Conflict`) | **EQUIVALENT** | `db.put(db.commitment(...))` enforces `attribute_not_exists(pk)` atomically in the transaction, yielding the identical 409 Conflict with zero writes (never counted as caught). |
| RA-18b | `reallocate` | New commitment conditional insert (`attribute_not_exists`) | CAUGHT | `test_a15_new_commitment_conditional` |
| RA-19 | `reallocate` | Obsolete commitment removal (`remove_link`) | CAUGHT | `test_a16_existing_commitment_updated_once` |
| RA-20 | `reallocate` | Existing commitment update (`quantity` + `version`) | CAUGHT | `test_a16_existing_commitment_updated_once` |
| RA-21 | `reallocate` | Delivered historical stop retention | CAUGHT | `test_partial_history_and_final_replay` |
| RA-22 | `reallocate` | Clear `needsReview` on successful reallocation | CAUGHT | `test_reallocate` |
| RC-01 | `receive` | Shelter manager role permission | CAUGHT | `test_permission_matrix[volunteer-POST-/assignments/example-id/receive]` |
| RC-02 | `receive` | Auth stop-matching check | CAUGHT | `test_receipt_requires_matching_assignment_stop` |
| RC-03 | `receive` | Direct shelter ownership check in `delivery.receive` | CAUGHT | `test_r04_direct_receive_ownership` |
| RC-04 | `receive` | Commit-time `USER` membership/version guard | CAUGHT | `test_revocation_before_receipt_commit[changes1]` |
| RC-05 | `receive` | Unresolved review block | CAUGHT | `test_rc05_review_block_isolated_from_target_bound` |
| RC-06 | `receive` | Non-outstanding stop block | CAUGHT | `test_rc06_non_outstanding_stop_checked_before_destinations` |
| RC-07 | `receive` | Stop-level overdelivery bound (`amount > remaining[rid]`) | CAUGHT | `test_r16_split_stop_overdelivery` |
| **RC-08** | `receive` | Assignment-level overdelivery bound (`amount > quantity - deliveredQuantity`) | **EQUIVALENT** | Unreachable even under corrupted DynamoDB records: `load()` calls `inventory.outstanding(assignment)` first, which enforces `left >= 0` for every stop and `sum(remaining.values()) == quantity - deliveredQuantity`, so `remaining[rid] <= quantity - deliveredQuantity` always holds if `load()` succeeds (`test_rc08_corrupted_assignment_delivered_quantity_rejected` confirms a corrupted `deliveredQuantity` is rejected with 409 inside `outstanding()`). Never counted as caught. |
| RC-09 | `receive` | Beyond request `allocated` bound | CAUGHT | `test_broken_summaries[REQUEST#A-blanket-changes1-409]` |
| RC-10 | `receive` | Beyond request `target` bound | CAUGHT | `test_broken_summaries[REQUEST#A-blanket-changes2-409]` |
| RC-11 | `receive` | Stop `delivered` quantity increment | CAUGHT | `test_partial_history_and_final_replay` |
| RC-12 | `receive` | Assignment `deliveredQuantity` increment | CAUGHT | `test_partial_history_and_final_replay` |
| RC-13 | `receive` | Bundle `deliveredQuantity` increment | CAUGHT | `test_partial_history_and_final_replay` |
| RC-14 | `receive` | Request `allocated` decrement | CAUGHT | `test_partial_history_and_final_replay` |
| RC-15 | `receive` | Request `delivered` increment | CAUGHT | `test_partial_history_and_final_replay` |
| RC-16 | `receive` | Final receipt transitions status to `delivered` | CAUGHT | `test_partial_history_and_final_replay` |
| RC-17 | `receive` | Final receipt removes bundle `activeAssignmentId` | CAUGHT | `test_partial_history_and_final_replay` |
| RC-18 | `receive` | Immutable receipt insertion in transaction | CAUGHT | `test_partial_history_and_final_replay` |
| RC-19 | `receive` | Duplicate receipt ID conditional insert | CAUGHT | `test_receipt_collision` |
| RC-20 | `receive` | Scoped receipt response (own stops only) | CAUGHT | `test_success_matrix` |
| RC-21 | `receive` | Transaction bundle version guard on receive | CAUGHT | `test_r6_stale_commit_guards[receive]` |
| RC-22 | `receive` | Receive replay `shelterScope` revocation check | CAUGHT | `test_r26_receive_replay_denied_after_shelter_revoked` |
| INF-01 | `shared` | Access token `token_use == "access"` check | CAUGHT | `test_invalid_identity_or_token_type[token_use-id]` |
| INF-02 | `shared` | Active user record check | CAUGHT | `test_inf02_inactive_user_with_matching_sub_denied` |
| INF-03 | `shared` | Idempotency actor isolation | CAUGHT | `test_authenticated_replay_before_transition_guard` |
| INF-04 | `shared` | Idempotency payload hash check | CAUGHT | `test_partial_history_and_final_replay` |
| INF-05 | `shared` | Idempotency 7-day code expiry check | CAUGHT | `test_expiry_ignores_delayed_ttl` |
| INF-06 | `shared` | Single version increment check in `db.put` | CAUGHT | `test_inf_version_increment_exactly_once` |
| INF-07 | `shared` | 32 KiB record size preflight limit | CAUGHT | `test_preflight_bounds` |
| INF-08 | `shared` | Duplicate transaction key preflight check | CAUGHT | `test_preflight_bounds` |

---

## 3. Matrix Audit Summary (`C01–C20`, `A01–A30`, `R01–R28`)

- **Change-need (`C01–C20`):** 20/20 implemented across `test_change_need.py`, `test_r6_boundaries.py`, `test_r6_races.py`, `test_handler.py`, `test_receive.py`, `test_operations.py`, and `test_r6_matrix.py` (`C11`, `C16` expansion, `C17` added).
- **Reallocate (`A01–A30`):** 30/30 implemented across `test_reallocate.py`, `test_r6_boundaries.py`, `test_receive.py`, `test_handler.py`, `test_success.py`, and `test_r6_matrix.py` (`A09`/`A12`/`A13`/`A15`/`A16`/`A20` and isolated `RA-02`/`RA-03`/`RA-06`/`RA-10` added).
- **Receive (`R01–R28`):** 27/28 implemented directly (`R16` split stop, `R04` direct ownership, `R26` replay revocation, and corrupted `RC-08` added in `test_r6_matrix.py`); 1 (`R17` / `RC-08` assignment-level overdelivery clause at `delivery.py:111`) is mathematically implied by `inventory.outstanding()` + `R16` and verified unreachable even under corrupted records.

---

## 4. Seed 32 Finding & Resolution

- **Failure:** Initial randomized testing failed at Seed 32, Step 69 when `demo-manager-B` (`PATCH /requests/32-blanket-B`, `target=12, expectedVersion=12`) and `demo-manager-A` (`PATCH /requests/32-blanket-A`, `target=0, expectedVersion=13`) ran concurrently while sharing two in-transit assignments. One committed (`200`) and the other returned `409`.
- **Step 0 root-cause proof (no backend edits):**
  - Capturing `CancellationReasons` with `ReturnValuesOnConditionCheckFailure="ALL_OLD"` showed `Code: ConditionalCheckFailed` on **only** the two shared `ASSIGNMENT#` items (version `11 -> 12` and `4 -> 5`); all 6 other transaction items (`USER`, `REQUEST`, 2× `ACTIVE`, `EVENT`, `IDEMP`) had `Code: None`.
  - Loser made zero writes: loser `REQUEST` and `ACTIVE#` links byte-identical before/after, event count delta `+1` (winner only), no `IDEMP` record for the loser's key.
  - Retrying the loser with the **exact same `Idempotency-Key`** returned `200`, reconciled all inventory totals, wrote the loser's `IDEMP` record, and replayed identically with zero writes.
- **Resolution:** Fixed the independent reference ledger in `backend/tests/test_r6_randomized.py` (and applied to `backend/tests/test_r6_races.py`) to compute entity footprints and write sets strictly from its own state (no backend version copying, no production reconciliation imports). A concurrent pair is legal only if either (a) final state matches a legal serial order, or (b) exactly one returned `200` and one `409`, pre-pair `winner_writes & loser_footprint` is non-empty, the DB matches winner-only state (zero loser writes, zero loser events, zero loser `IDEMP` key), and a refreshed same-key retry behaves per the ledger and reconciles.
- **Ledger self-verification:** 8 ledger meta-tests (`test_ledger_meta_*`) confirm fabricated disjoint-footprint `409`s, loser partial writes, impossible dual-successes, lost updates, and broken retries all fail. A disposable scratch mutation removing the assignment version guard from `requests.py::change_need` was caught by both `test_seed32_step69_regression` and `test_random_sequences` (Seed 6 Step 29 `change_need_vs_pickup` lost update).
- **Permanent regression:** Saved fictional-IDs-only trace at `backend/tests/fixtures/seed32_step69_trace.json`, replayed with deterministic commit overlap in `test_r6_randomized.py::test_seed32_step69_regression`.
- **MNSS client implication:** Overlapping demand changes on requests that share assignments can return a legitimate `409`; the client should refresh and retry with the same `Idempotency-Key`.

---

## 5. Randomized Verification Summary & Limits

- **Coverage (`test_r6_randomized.py::test_random_sequences`, 50 seeds `0..49`):** 5,000 steps, 5,500 primary operations, 500 concurrent pairs spanning all 12 pair types (`change_need_vs_change_need`, `change_need_vs_claim`, `change_need_vs_pickup`, `change_need_vs_cancel`, `change_need_vs_receive`, `change_need_vs_reallocate`, `receive_vs_receive`, `reallocate_vs_reallocate`, `reallocate_vs_receive`, `cancel_vs_pickup`, `claim_same_bundle`, `claim_same_request`), 0 failures.
- **Thread-timing variability:** Concurrent outcomes vary with OS/JVM thread scheduling across runs (for example, observed `474` serial / `26` legal-conflict `409`s on one 50-seed run and `469` serial / `31` legal-conflict `409`s on the next). Because schedules are non-deterministic, **any failing seed must be reproduced from its saved trace, not by rerunning the seed**.
- **Limits (UNVERIFIED locally):** DynamoDB Local threaded runs test conditional guards only for observed local schedules; they do not establish true cloud concurrency isolation, native AWS `TransactionConflict` retry behavior, real Cognito JWT validation, deployed IAM, browser CORS preflight, Lambda latency/5s timeout, or physical DynamoDB TTL deletion.

---

## 6. API Fields R6 Depends On (Provisional Draft Contract)

- **`PATCH /requests/{id}`:** request body `target` (`integer >= 0`, `>= delivered`), `expectedVersion` (`integer >= 1`), header `Idempotency-Key`; response `Request` (`id`, `shelterId`, `item`, `target`, `allocated`, `delivered`, `urgency`, `version`).
- **`POST /assignments/{id}/reallocate`:** request body `expectedVersion`, `stops[]` (`requestId`, `quantity >= 1`, `expectedRequestVersion`), header `Idempotency-Key`; response `Assignment` (`id`, `bundleId`, `volunteerId`, `status`, `needsReview`, `version`, `stops[]` with `requestId`, `quantity`, `delivered`). Note: removed requests are not in `stops[]`, so the backend guards them using its own strong read version (open RVVK item).
- **`POST /assignments/{id}/receive`:** request body `expectedVersion`, `requestId`, `quantity >= 1`, header `Idempotency-Key`; response `ReceiveResult` (`assignment` scoped to caller's shelters with `volunteerId: "redacted"`, plus immutable `receipt` with `id`, `assignmentId`, `requestId`, `receivedBy`, `quantity`, `receivedAt`).
