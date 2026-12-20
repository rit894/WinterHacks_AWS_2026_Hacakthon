# WarmRoute planner contract (PLANNED — not implemented, not agreed)

**Owner:** RVVK · **Status:** PLANNED draft for review by Rith and MNSS · **Written:** 2026-12-19
**Nothing here is approved by a teammate. Every test named in these documents is NOT RUN.**

This document specifies the pure recommendation layer that sits beside the authoritative backend. It is read together with [`RVVK.md`](../RVVK.md) (work plan), [`PLANNER_TEST_MATRIX.md`](PLANNER_TEST_MATRIX.md) and [`PLANNER_HANDOFF.md`](PLANNER_HANDOFF.md).

---

## 0. Evidence base and its limits

| Item | Value | Source / status |
|---|---|---|
| Backend ref audited | `origin/rith` @ `073e955add99201b0f17bb20ce572d8f6e13fe5b` | read-only fetch on 2026-12-19 |
| Other heads | `origin/RVVK` = `origin/mnss` = `c94b33e` (Andaaz README only), `origin/main` = `b986849` (README + one screenshot) | `git ls-remote` |
| Contract file | `openapi.yaml` on `rith`, header says **"RECONSTRUCTED DRAFT - needs MNSS and RVVK review"** | read |
| Code read in full | `backend/app/delivery.py`, `inventory.py`, `claims.py`, `api.py`, `requests.py`, `handler.py` | read |
| Code read in part | `database.py` (limits and exception classes via grep only), `template.yaml` (packaging lines via grep only), `local/client.py` (head) | partial — re-read in V0 |
| Fixtures read | `examples/board.json`, `examples/demo_sequence.json` (first steps), `examples/zero_target.json` | read |
| Docs read | `README.md`, `Rithvik.md`, `docs/INTEGRATION.md`, `docs/DEVIATIONS.md`, `PROGRESS.md` (grep of open items) | read |
| **Not available** | The private master project plan; `PROJECT_CONTEXT.md` (not present on `rith`); `RVVK.md` (not present on any branch); Rith's possible unpushed local work after `073e955` | **Any task that depends on master-plan sections 2, 6, 8, 10, 11 is BLOCKED/UNCONFIRMED** |
| Backend tests | `PROGRESS.md` records "223 passed" (Step 3, `b18d218`) and "216 passed" (R6 7b). **I did not run them** (no DynamoDB Local, no Windows tool paths here). | NOT RUN — historical claim only |

Where this document says "backend does X", X was read in the code above at `073e955`. Where it says "backend should", it is a proposal.

### 0.1 Disagreements and discoveries to raise (do not silently resolve)

| # | Finding | Why it matters | Who decides |
|---|---|---|---|
| F1 | The brief said `rith` was at `546be39`. Remote `rith` is now `073e955`; `b18d218` is an ancestor on the remote. | The "unpushed local work" worry for `b18d218` is resolved; anything newer is still invisible. | Rith confirms nothing newer is unpushed |
| F2 | Test baseline is 223 in one place and 216 in another in `PROGRESS.md`. | Do not hard-code a baseline; re-measure at the chosen ref. | RVVK re-measures |
| F3 | Backend has **more bounds than the brief names**: reallocation `len(old ∪ new) > 30` or `len(history ∪ new) > 30` → `Capacity` (`delivery.py:61`); assignment stops `> 30` and board records `> 80` (`database.py:114,123`); per-affected-group `> 30` (`database.py:180`); record size 32 KiB. | The planner must model all bounds it can see, and treat unseen ones as "backend may still refuse". | Rith confirms exact semantics |
| F4 | `SAM CodeUri: backend/app/` (`template.yaml:36`). `backend/algorithms/` is **not** packaged into Lambda. | The planner cannot run inside the deployed Lambda without Rith's approval. | Rith |
| F5 | Public `Bundle` has no `deliveredQuantity`; public `Assignment` has no `item`; public `Place` has no coordinates. | Planner must derive delivered from stops, item from the bundle, and cannot do distance without a separate fixture. | Fact |
| F6 | `PATCH /requests` flags `needsReview` only when `target < allocated + delivered` (`requests.py`). A reduction that stays covered raises no flag. | Planner must also work on an `in_transit` assignment with `needsReview=false`. | Fact (brief already allows this) |
| F7 | `receive` and `pickup` are blocked while `needsReview` is not `false`. | Redistribution must happen before further receipts on a flagged assignment. | Fact |
| F8 | Backend recomputes shortage and refuses with `Shortage` → HTTP 409 `conflict` "Plan exceeds capacity by N units"; limits → HTTP 409 `capacity`. | Planner must not rely on this; it must never produce a plan the backend would call a shortage. | Fact |
| F9 | The removed-destination version gap is already listed in `PROGRESS.md` ("Open Contract Items") as awaiting a decision. | See §7. | Rith + MNSS + RVVK |
| F10 | `GET /board` consistency (single snapshot vs several reads) was not verified. | Determines whether a mismatch can be a torn read. See §3.4. | Rith |

---

## 1. Purpose and boundaries

The planner is a **set of pure functions**. It reads a board snapshot (plain JSON already fetched by someone authorised) and returns data. It never:

- calls the network, reads the clock, uses randomness or secrets, or holds global state;
- writes to DynamoDB, calls any WarmRoute route, or mints idempotency keys;
- reserves, claims, delivers or "approves" anything.

| Concern | Mechanism | Owner |
|---|---|---|
| Two volunteers claim one bundle | Conditional DynamoDB transaction; one 200, one 409 | Rith (already implemented; evidence in his suite) |
| Demand drops while goods are in transit | Planner proposes; coordinator approves; backend validates and commits atomically | RVVK proposes, MNSS shows, Rith commits |
| Not enough capacity | Planner reports exact shortage; no submit; coordinator resolves | RVVK reports, MNSS blocks |
| Delivered stock changes | Only a shelter receipt (`/receive`) | Rith |

**The planner never claims to solve concurrency.** It supplies feasible, explainable candidates; the backend alone arbitrates.

---

## 2. Data dictionary (actual schema at `073e955`)

All objects in `openapi.yaml` are `additionalProperties: false`. `version` is an integer ≥ 1. Quantities are JSON integers; `bool` is **not** an integer (backend uses `type(value) is not int`).

### 2.1 Public wire objects

| Object | Field | Type | Required | Constraint | Notes |
|---|---|---|---|---|---|
| Place | `id` | string ≥1 | yes | unique | |
| | `name` | string ≥1 | yes | | |
| | `role` | `collection`\|`shelter` | yes | | No coordinates (F5) |
| Bundle | `id`, `pointId` | string ≥1 | yes | `pointId` must be a `collection` place | |
| | `item` | `blanket`\|`jacket` | yes | | |
| | `quantity` | int ≥1 | yes | **original** bundle size, immutable | Not "remaining" |
| | `status` | `available`\|`reserved`\|`in_transit`\|`delivered` | yes | | |
| | `version` | int ≥1 | yes | | |
| Request | `id`, `shelterId` | string ≥1 | yes | `shelterId` must be a `shelter` place | |
| | `item` | enum | yes | | |
| | `target` | int ≥0 | yes | `target ≥ delivered` (backend `need()`) | 0 is legal after update, illegal on create |
| | `allocated` | int ≥0 | yes | outstanding commitments across **all** active assignments | May exceed `target − delivered` (legitimate overcommit) |
| | `delivered` | int ≥0 | yes | sum of receipts, all assignments | |
| | `urgency` | `normal`\|`high`\|`critical` | yes | | |
| | `version` | int ≥1 | yes | | |
| Assignment | `id`, `bundleId`, `volunteerId` | string ≥1 | yes | `volunteerId == "redacted"` marks a manager-redacted view | |
| | `status` | `reserved`\|`in_transit`\|`cancelled`\|`delivered` | yes | | |
| | `needsReview` | bool | yes | | |
| | `version` | int ≥1 | yes | | |
| | `stops[]` | `{requestId, quantity ≥1, delivered ≥0}` | yes | `quantity` **includes** delivered units; unique `requestId` | outstanding = `quantity − delivered` |
| Board | `places, bundles, requests, assignments, inventory[]` | arrays | yes | `inventory[]`: `{item, available, reserved, inTransit, delivered}` ints ≥0 | role-scoped (below) |

### 2.2 What each role's board contains (from `api.board`)

| Role | Bundles | Requests | Assignments | Usable by planner for |
|---|---|---|---|---|
| coordinator | all | all | all | **everything**, including redistribution |
| volunteer | `available` + own | only requests with open need or own destinations | own only | claim recommendations only |
| shelter_manager | none | own shelters | own stops only, `volunteerId:"redacted"` | **nothing** (always INVALID for the planner) |

Derived values (planner-internal, never sent to the API):

```
open_need(r)        = max(0, r.target − r.delivered − r.allocated)
outstanding(stop)   = stop.quantity − stop.delivered
load L(a)           = Σ outstanding(stop)            # = bundle.quantity − Σ stop.delivered
delivered_hist(a)   = {stop.requestId: stop.delivered for stops with delivered > 0}
own_old(a, r)       = outstanding of a's stop for r, else 0
other_alloc(a, r)   = r.allocated − own_old(a, r)    # must be ≥ 0 else INVALID_SNAPSHOT
cap(a, r)           = max(0, r.target − r.delivered − other_alloc(a, r))
```

---

## 3. Planner interface (PLANNED signatures)

Python 3.12, stdlib only (backend `requirements.txt` has no hypothesis/numpy; any new dependency needs review). Frozen dataclasses. Shown as signatures, not implementation.

### 3.1 Enumerations

```python
Scope   = Literal["coordinator", "volunteer"]          # passed by the caller; a claim of scope, not proof
Status  = Literal["READY", "INSUFFICIENT_CAPACITY", "NO_ELIGIBLE_REQUEST", "INVALID_SNAPSHOT",
                  "STALE_SNAPSHOT", "NOT_APPLICABLE", "LIMIT_EXCEEDED"]
```

These are **internal proposal labels**, never API fields. `NO_ELIGIBLE_REQUEST` is used by claim recommendation only. A redistribution with zero eligible destinations returns `INSUFFICIENT_CAPACITY` with `shortage == L`.

### 3.2 Functions

| # | Function | Purpose |
|---|---|---|
| 1 | `validate_snapshot(board: Mapping, *, scope: Scope, strict_fields: bool = True) -> ValidationResult` | Never mutates; returns all findings (capped at 50) and, if clean, an immutable `Snapshot`. |
| 2 | `recommend_claims(snapshot: Snapshot, *, per_bundle_limit: int = 3) -> ClaimRecommendations` | Eligible whole-bundle candidates. Alternatives, not reservations. |
| 3 | `propose_redistribution(snapshot: Snapshot, assignment_id: str, *, limits: Limits = Limits()) -> RedistributionProposal` | One in-transit assignment. Requires `scope="coordinator"`. |
| 4 | `explain_shortage(proposal) -> tuple[str, ...]` | Human-readable lines; derived only from proposal fields. |
| 5 | `check_freshness(proposal: RedistributionProposal, fresh: Snapshot) -> FreshnessResult` | Compares captured versions to a newer coordinator snapshot. |
| 6 | `materialize_reallocate_body(proposal) -> dict` / `materialize_claim_body(candidate) -> dict` | Builds exactly the allowed API body; raises `NotReady` unless `status == READY`. |
| 7 | `rank_requests(...)`, `distance_km(...)` | P1 adapters only; absent from P0. |

`Limits(old_new_union=30, history_new_union=30)` are parameters, defaulting to the values read at `073e955`. The implementer must re-read `delivery.py` at the approved ref before accepting them.

### 3.3 DTOs (field lists)

```text
ValidationResult   ok: bool; errors: tuple[Finding]; snapshot: Snapshot | None; retryable: bool
Finding            code: str; path: str; message: str          # e.g. E_DUP_ID, "$.requests[3].id"
Snapshot           scope; places; bundles; requests; assignments; inventory   # tuples, sorted by id
                   fingerprint: str                             # sha256 hex of canonical JSON (§3.5)
ClaimCandidate     bundleId, requestId, quantity, expectedBundleVersion, expectedRequestVersion,
                   urgency, openNeed, slack, rank, rationale: tuple[str]
ClaimRecommendations  status; perBundle: tuple[(bundleId, tuple[ClaimCandidate])]; skipped: tuple[(bundleId, reason)]
ProposedStop       requestId, quantity (outstanding only, ≥1), expectedRequestVersion,
                   previousOutstanding, capacity, retained: bool, rationale
RedistributionProposal
                   status; assignmentId; load; shortage; stops: tuple[ProposedStop];
                   removed: tuple[RemovedStop]  # old destinations dropped: requestId, previousOutstanding, version, reason
                   unplaced: int (== shortage); reasons: tuple[str]; noop: bool
                   captured: CapturedVersions; inputFingerprint; intentFingerprint | None
CapturedVersions   assignment: (id, version); bundle: (id, version);
                   requests: {requestId: version}   # old ∪ new ∪ considered (flagged by role below)
FreshnessResult    status: "FRESH" | "STALE_SNAPSHOT" | "INVALID_SNAPSHOT"
                   changes: tuple[Change]; advisory: tuple[Change]; recomputeRequired: bool
```

`intentFingerprint = sha256(canonical_json({assignmentId, body}))` where `body` is the materialised reallocate body. It lets the UI recognise "same intent" so it reuses the saved idempotency key. The planner never generates a key.

### 3.4 Validation rules (`validate_snapshot`)

Each rule has a stable code, used by tests `V01–V12`. All rules are errors unless stated. The planner **does not repair, deduplicate or truncate**.

| Code | Rule |
|---|---|
| E_TYPE | Non-object board; missing top-level key; wrong container type |
| E_UNKNOWN_FIELD | Extra field on any object when `strict_fields` (matches `additionalProperties:false`) |
| E_DUP_ID | Duplicate id within places, bundles, requests, assignments, or duplicate `requestId` in one assignment's stops |
| E_ENUM | `item`, `status`, `urgency`, `role` outside the enumerations |
| E_VERSION | `version` not an `int` ≥ 1 (reject `bool`, float, string, 0) |
| E_QTY_TYPE | Any quantity/target/allocated/delivered not an exact `int` (reject `bool`, `1.0`, `"3"`) |
| E_QTY_RANGE | negative; stop `quantity < 1`; bundle `quantity < 1`; `stop.delivered > stop.quantity`; `request.delivered > request.target` |
| E_MISSING_REF | `bundle.pointId`, `request.shelterId`, `assignment.bundleId`, `stop.requestId` not found |
| E_ROLE | `pointId` not a `collection` place; `shelterId` not a `shelter` place |
| E_ITEM_MIX | any stop's request `item` ≠ its bundle `item` |
| E_REDACTED | any `volunteerId == "redacted"`, or `scope="coordinator"` with an assignment whose bundle is absent |
| E_PARTIAL | a non-cancelled assignment references an absent bundle/request; or `scope="coordinator"` but `bundles/requests` are visibly filtered (see consistency rules) |
| E_STATUS_MISMATCH | assignment `status` ≠ its bundle `status` for `reserved/in_transit/delivered`; `available` bundle with a live assignment; two live assignments on one bundle |
| E_TOTALS | for a live assignment `Σ stop.quantity ≠ bundle.quantity` (backend "Load mismatch") |
| E_ALLOC_MISMATCH | for scope `coordinator`: `request.allocated ≠ Σ outstanding` over live (`reserved`,`in_transit`) assignments' stops for that request |
| E_DELIVERED_MISMATCH | for scope `coordinator`: `request.delivered < Σ stop.delivered` over visible live assignments (**lower-bound only**, because `GET /board` omits completed assignments), or per item `inventory.delivered ≠ Σ request.delivered` |
| E_INVENTORY_MISMATCH | for scope `coordinator`: active buckets (`available`, `reserved`, `inTransit`) ≠ totals derived from bundles + visible live assignments, or per-item conservation `available + reserved + inTransit + delivered ≠ Σ bundle.quantity` |
| E_OWN_OLD | `own_old > request.allocated` for any planned assignment (negative `other_alloc`) |
| E_UNREVIEWED_EXCESS | a request has `target < allocated + delivered` but a live assignment linked to it has `needsReview=false` (backend invariant in `inventory.reconcile`) |

**Legitimate vs corrupt.** `target < allocated + delivered` is *legitimate* overcommitment after a demand drop, provided the linked assignment is flagged. `target < delivered`, negative `other_alloc` and unflagged excess are *corrupt*.

**Torn-read caveat (F10).** `E_ALLOC_MISMATCH`, `E_DELIVERED_MISMATCH`, `E_INVENTORY_MISMATCH`, `E_UNREVIEWED_EXCESS` and `E_STATUS_MISMATCH` may be produced by a non-atomic board read. Such results set `retryable=True`. The caller refetches once; a second failure is shown as an error. The planner never "tolerates" the mismatch.

**Scope handling.** `scope="volunteer"` skips the three global-total checks (those need the whole board) and supports `recommend_claims` only; `propose_redistribution` on a volunteer-scope snapshot returns `NOT_APPLICABLE`. The scope is **asserted by the caller**; the planner cannot prove it. This is why redistribution additionally requires the global-total checks to pass, which a filtered board cannot satisfy.

### 3.5 Fingerprints and determinism

- Inputs are sorted by `id` before any computation. Output order depends only on ranking keys with `id` as the final tie-break, so shuffling input lists cannot change output.
- `fingerprint`: `sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True))` over the **relevant subset** (assignment, its bundle, and every request that is old, new, or eligible) — not wall-clock, not object identity.
- Python hash randomisation is irrelevant because `hashlib` is used, never `hash()`.

---

## 4. Initial claim recommendation (P0)

### 4.1 Eligibility — mirrors `claims.claim`

For each bundle with `status == "available"`, a request `r` is a candidate only if **all** hold:

1. `r.item == bundle.item` (backend: `ValueError` otherwise);
2. `r.shelterId` is a `shelter` place (validated);
3. `open_need(r) ≥ bundle.quantity` (backend: `need() < quantity` → `Conflict`). No splitting: a 50-bundle cannot go to 25+25 or to open need 49.

Bundles that are `reserved`, `in_transit`, `delivered` are skipped with reason `bundle_not_available`.

### 4.2 Ranking (P0, deterministic)

```
key(r) = ( −urgency_rank(r),   # critical=3, high=2, normal=1
           slack(r),           # open_need − bundle.quantity, ascending (best fit first)
           r.id )              # final stable tie-break
```

Trade-off (documented, not hidden): best-fit-first keeps large open needs available for large bundles but can leave a mid-size shelter waiting behind several small exact fits. Urgency is first so score never overrides a stated urgency. Nothing claims global optimality or "emergency".

Bundles are listed by `(−best_candidate_urgency, −bundle.quantity, bundle.id)`.

### 4.3 Output and API body

`ClaimCandidate` carries rationale text such as "Fits whole bundle (50 of open need 50); urgency high; slack 0". The claim API body contains **only**:

```json
{"requestId": "A-blanket", "expectedBundleVersion": 1, "expectedRequestVersion": 1}
```

Suggestions from one snapshot are **alternatives**. Two volunteers can be shown the same top candidate; the backend decides. A later batch preview (not P0) must use a temporary capacity ledger so one bundle or one request's open need is not double-counted, and must still revalidate before each independent commit.

---

## 5. Safe redistribution (P0, highest priority)

### 5.1 Preconditions (else no READY)

| Check | Result if it fails |
|---|---|
| snapshot valid with `scope="coordinator"` | `INVALID_SNAPSHOT` |
| assignment exists | `INVALID_SNAPSHOT` (E_MISSING_REF) |
| `assignment.status == "in_transit"` | `NOT_APPLICABLE` (reserved/cancelled/delivered), reason text per status |
| `L > 0` | `NOT_APPLICABLE` ("nothing left to move") |
| bundle `in_transit`, same assignment, items consistent | `INVALID_SNAPSHOT` |

`needsReview` is **not** a precondition: backend `load()` requires only `in_transit` and the right version, so a coordinator may revise a valid route.

### 5.2 Pseudocode

```text
function propose_redistribution(S, aid, limits):
    a      ← S.assignment(aid);  b ← S.bundle(a.bundleId)
    require S.scope == coordinator and validation ok               # else INVALID_SNAPSHOT
    if a.status ≠ in_transit: return NOT_APPLICABLE
    old      ← { s.requestId: s.quantity − s.delivered  for s in a.stops if s.quantity − s.delivered > 0 }
    history  ← { s.requestId: s.delivered               for s in a.stops if s.delivered > 0 }
    L        ← Σ old.values()                                    # assert L == b.quantity − Σ history.values()
    if L == 0: return NOT_APPLICABLE

    cands ← []
    for r in S.requests where r.item == b.item and shelter(r.shelterId):
        own   ← old.get(r.id, 0)
        other ← r.allocated − own                                # assert other ≥ 0 (validated)
        cap   ← max(0, r.target − r.delivered − other)
        if cap > 0: cands.append((r, own, cap))

    order1 ← sort cands by ( −urgency_rank, retained_first(own>0 →0 else 1), −cap, r.id )   # policy order
    plan1  ← greedy_fill(order1, L)
    result ← plan1
    if not within_limits(plan1, old, history, limits):
        order2 ← sort cands by ( retained_or_history_first, −cap, r.id )                    # limit-minimising order
        plan2  ← greedy_fill(order2, L)
        if not within_limits(plan2, old, history, limits) and Σ cap ≥ L: plan2 ← greedy_fill(bounded_order(order1, old, history, limits, L), L)
        if plan2.shortage == 0 and within_limits(plan2, old, history, limits): result ← plan2 (note "reordered to fit backend limits")
        else: status ← LIMIT_EXCEEDED  if (Σ cap ≥ L) else INSUFFICIENT_CAPACITY
    status ← READY iff result.shortage == 0 and within limits
    removed ← [ (rid, old[rid], version(rid)) for rid in old if rid not in result.stops ]
    return immutable proposal (stops sorted by planned order; captured versions of old ∪ new ∪ cands)

function greedy_fill(order, L):
    remaining ← L;  stops ← []
    for (r, own, cap) in order while remaining > 0:
        x ← min(remaining, cap)
        if x > 0: stops.append(Stop(r.id, x, r.version)); remaining −= x
    return (stops, shortage = remaining)

function within_limits(plan, old, history, limits):
    return |old.keys ∪ plan.ids| ≤ limits.old_new_union  and  |history.keys ∪ plan.ids| ≤ limits.history_new_union
```

**Why greedy is enough here.** One item, splittable load, independent per-request capacities (capacities do not interact because `other_alloc` is fixed by *other* assignments). Then a full allocation exists iff `Σ cap ≥ L`, and greedy finds one whenever it exists. This was cross-checked on 20,000 small random cases against exhaustive enumeration in a scratch script (not delivered; the test plan requires a repository equivalent). No travel optimisation, no optimality claim.

**Exact feasibility fallback.** For each possible count of entirely new stops, reserve one slot in each union per new stop. Old-only destinations consume history slots, history-only destinations consume old slots, and destinations in both consume neither. Choosing the largest capacities within those separate budgets maximises placeable quantity for each count. Greedy fill on the selected subset preserves the policy order. This assumes one splittable item and independent capacities.

### 5.3 Arithmetic and invariants

For stop `i`: `old_i = quantity_i − delivered_i`, `0 ≤ delivered_i ≤ quantity_i`.

| ID | Invariant | Where enforced |
|---|---|---|
| I1 | `x_r` integer, `0 ≤ x_r ≤ cap_r` | `min(remaining, cap)`; test R-prop |
| I2 | `Σ x_r + shortage = L`, `shortage ≥ 0` | loop invariant `remaining ≥ 0` |
| I3 | `READY ⇒ shortage = 0 ⇒ Σ x_r = L` | status rule |
| I4 | every emitted stop `quantity ≥ 1`; unique `requestId` | only `x>0` appended; candidates keyed by id |
| I5 | for each r: `allocated' = allocated − own + x ≤ target − delivered` when `x>0` | from I1 and `cap` definition |
| I6 | `Σ_r (x_r − own_r) = L − L = 0` ⇒ total allocation across the board unchanged; bundle, `inTransit`, `delivered` unchanged | arithmetic; ledger test D01 |
| I7 | confirmed history untouched: planner emits **outstanding only**, never `delivered` | body schema |
| I8 | no cross-item, no allocation to `target=0` (cap = 0) | candidate filter |
| I9 | removed destination `r`: `allocated' = allocated − own ≥ 0` | `other ≥ 0` validated |

**Proof sketch.** I5: `x ≤ cap = target − delivered − other` ⇒ `other + x ≤ target − delivered`, and `allocated' = other + x`. I6: sum of deltas telescopes to `L − Σ own = L − L = 0`. I2/I3: the loop subtracts exactly `x` from `remaining` each time, starting at `L`; it ends with `remaining = shortage`. The sketch is on the snapshot only; the backend re-proves it on strongly read rows at commit. A request that stays overcommitted because of **other** assignments is flagged on those assignments; the planner does not touch it.

### 5.4 Worked examples (before / after)

All numbers re-computed in a scratch script on 2026-12-19. Versions are illustrative.

**Ex.1 — canonical (50 → A20 / B30).** `L=50`, A: target 20, allocated 50, delivered 0, own_old 50. B: target 30, allocated 0.

| Request | target | delivered | allocated | own_old | other | cap | x | allocated' |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| A-blanket | 20 | 0 | 50 | 50 | 0 | 20 | 20 | 20 |
| B-blanket | 30 | 0 | 0 | 0 | 0 | 30 | 30 | 30 |

Shortage 0, `READY`. In transit stays 50 until receipts.

**Ex.2 — partial receipt first (A10 / B30).** A already received 10; stops `[{A, quantity 50, delivered 10}]`, A: target 20, allocated 40, delivered 10; `L=40`, own_old 40.

| Request | target | delivered | allocated | own_old | other | cap | x |
|---|---:|---:|---:|---:|---:|---:|---:|
| A | 20 | 10 | 40 | 40 | 0 | 10 | 10 |
| B | 30 | 0 | 0 | 0 | 0 | 30 | 30 |

Body sends `A:10, B:30`. Backend rebuilds A stop as `quantity 20, delivered 10`. **Never submit A:20.**

**Ex.3 — shortage (NOT READY).** A target 0 before any receipt (allowed by `PATCH`); B cap 30; `L=50`. `cap_A = 0`, `x_B = 30`, **shortage 20**. Status `INSUFFICIENT_CAPACITY`. Nothing is committed; 50 stay in transit; `needsReview` stays true; the coordinator resolves (new request, new bundle elsewhere, manual).

**Ex.4 — why own reservation is subtracted once.** A: target 40, delivered 5, allocated 35, own_old 20 ⇒ other 15, `cap = 40 − 5 − 15 = 20`. Ordinary open need is `max(0, 40 − 5 − 35) = 0`. Using open need would wrongly say A can take nothing; using full `allocated` would count the assignment's own 20 twice.

**Ex.5 — rejected history.** A target 0 with `delivered > 0` violates backend rule (`need()` raises). → `INVALID_SNAPSHOT` (`E_QTY_RANGE`). A target equal to delivered is valid; `cap = 0`.

**Ex.6 — jackets** use identical arithmetic on `item="jacket"` rows; a blanket request is never a candidate for a jacket load (I8, `E_ITEM_MIX` on corrupted input).

**Ex.7 — removed destination changed after planning.** Plan removes A (old outstanding 50) and sends B30 + C20 with their versions. Before approval A's version moves 3→4. `check_freshness` lists `A` (a removed old destination) as a material change → `STALE_SNAPSHOT`. See §7 for what the **server** can and cannot detect.

---

## 6. Mapping to the API

For a `READY` proposal only, `materialize_reallocate_body` returns exactly:

```json
{
  "expectedVersion": 3,
  "stops": [
    {"requestId": "A-blanket", "quantity": 20, "expectedRequestVersion": 3},
    {"requestId": "B-blanket", "quantity": 30, "expectedRequestVersion": 1}
  ]
}
```

(Values here are the ones the demo sequence expects at that point; they come from the captured snapshot in practice, never from constants.)

Forbidden in the body: `rationale`, `shortage`, `delivered`, `item`, weather, rank, any extra key (`api.parse_fields` requires an exact key set and rejects extras). Delivered units are **not** included in stop quantities.

Required request header (set by MNSS, not the planner): `Idempotency-Key: <unique string>`. Local demo identity header: `X-Demo-User: demo-coordinator` (local-only; production token is Rith/MNSS).

READY and shortage output examples:

```json
{
  "status": "READY", "assignmentId": "run-1", "load": 50, "shortage": 0, "noop": false,
  "stops": [
    {"requestId": "A-blanket", "quantity": 20, "expectedRequestVersion": 3, "previousOutstanding": 50, "capacity": 20, "retained": true,
     "rationale": "Shelter A reduced its target to 20; keeps 20 of its original 50."},
    {"requestId": "B-blanket", "quantity": 30, "expectedRequestVersion": 1, "previousOutstanding": 0, "capacity": 30, "retained": false,
     "rationale": "Shelter B has room for 30 blankets."}
  ],
  "removed": [], "reasons": ["30 units move from A to B so no blankets are lost."],
  "captured": {"assignment": ["run-1", 3], "bundle": ["B1", 3], "requests": {"A-blanket": 3, "B-blanket": 1}},
  "inputFingerprint": "<sha256>", "intentFingerprint": "<sha256>"
}
```

```json
{
  "status": "INSUFFICIENT_CAPACITY", "assignmentId": "run-1", "load": 50, "shortage": 20,
  "stops": [{"requestId": "B-blanket", "quantity": 30, "expectedRequestVersion": 1, "previousOutstanding": 0, "capacity": 30, "retained": false,
             "rationale": "Shelter B has room for 30 blankets."}],
  "removed": [{"requestId": "A-blanket", "previousOutstanding": 50, "version": 3, "reason": "Target is 0; capacity 0."}],
  "reasons": ["20 blankets have no suitable destination. Review stays pending. Nothing was changed."],
  "captured": {"assignment": ["run-1", 3], "bundle": ["B1", 3], "requests": {"A-blanket": 3, "B-blanket": 1}},
  "intentFingerprint": null
}
```

Both are PLANNED shapes, not API responses. The shortage plan has no materialised body.

---

## 7. Stale-plan hazard and the removed-destination gap

**What the backend does (read in `delivery.py`).** It reads, in one strongly consistent step, the bundle, every request in `old ∪ new`, and every commitment link; it compares `expectedRequestVersion` **only for the stops you submit**; and it guards every affected row in the transaction (`db.guard`). A request changed between that read and the commit makes the transaction fail → 409.

**The gap.** The body has **no version for removed old destinations**. Suppose the planner removed A on the basis of A's version 3. If A changes to version 4 *before the backend's read*, the backend reads v4, has nothing to compare against, and recomputes A's capacity from v4. If the plan is still arithmetically valid it commits — even though the coordinator approved it looking at A's v3. The coordinator saw different data from what was committed. The backend remains **safe** (no over-allocation, no loss); the gap is that approval can be of stale information. A client check **narrows** this window, it cannot close it.

**Planned mitigation without any contract change:**

1. Keep `CapturedVersions` for assignment, bundle, **old destinations (including removed)**, new destinations, and every considered candidate.
2. Immediately before showing the approve button, and again at click, fetch a fresh coordinator board and call `check_freshness`.
3. Any version difference in the **involved set** (assignment, bundle, old stops' requests, proposed stops' requests) → `STALE_SNAPSHOT`; recompute and require a fresh explicit approval. Differences only in *considered* candidates → `advisory` (plan still valid; offer "recompute").
4. Never present a stale plan as approved; never auto-submit.
5. Raise the gap with Rith. Request a **reviewed** decision on an optional additive field (for example `removedVersions` on `Reallocate`) if a stronger guarantee is wanted. RVVK does not edit `openapi.yaml`.

**Residual race.** Between the last client check and the backend read there is still a window. State this honestly in the UI copy and the demo.

---

## 8. UI/backend boundary and integration options

No new WarmRoute endpoint is authorised. The planner output is never itself a mutation.

| Option | How | Pros | Cons / needs |
|---|---|---|---|
| **A (recommended for local demo)** | Planner module in `backend/algorithms/`; a tiny **loopback-only preview adapter** in `local/` (separate port, e.g. 127.0.0.1:3001, **not** one of the nine routes) that accepts a board JSON posted by the browser and returns a proposal. No credentials, no DB, no calls to the API. | Simplest; MNSS does not duplicate logic; planner stays pure | Rith must approve the adapter file; not part of Lambda; labelled **non-authoritative preview** |
| B | Run the planner as a CLI: board JSON in → proposal JSON out; MNSS shells to it or the demo script uses it | No new server | Awkward for a browser |
| C | Port the planner to TypeScript in the frontend | No transport | Duplicates logic, two oracles to maintain; MNSS "not responsible for planner logic" |
| D | Move the module under `backend/app/` and add a preview route | Deployable | New endpoint, SAM packaging change, IAM review — **needs Rith's explicit approval; out of P0** |

**Packaging fact (F4).** `template.yaml` builds `backend/app/` only. Putting Python in `backend/algorithms/` does not ship it to Lambda. Option D would require Rith's change. The Lambda build must be re-checked by his SAM isolation tests if D is ever chosen.

**Flow** (unchanged from the brief): authenticate coordinator → `GET /board` → detect `needsReview` → planner proposal → show original vs new stops and exact shortage/rationale → fresh read + `check_freshness` → coordinator explicit approve (READY only) → `POST /assignments/{id}/reallocate` with a new idempotency key saved with the body → reconcile response and refetch board. Volunteers see the new route only after commit; while `needsReview` is true the volunteer sees a blocked handoff and managers cannot confirm receipt.

**Error handling (for MNSS)**

| HTTP | Meaning in this flow | Action |
|---|---|---|
| 200 | committed | show returned assignment, refresh board; **not approved until this** |
| 400 | invalid input | stop; show message; do not retry |
| 401/403 | wrong/no identity or scope | do not switch actor; show auth error |
| 404 | missing resource | refresh |
| 409 `conflict` | stale version / review / key reuse / shortage | refresh, recompute, new intent ⇒ **new key**; unchanged intent after uncertainty ⇒ **same key and body** |
| 409 `capacity` | limit reached | manual coordinator resolution; no resubmit |
| 503 / lost response | outcome unknown | retry with **exactly the same** key and body; never a different plan |

**Role/file ownership (planned)**

| Area | Owner |
|---|---|
| `backend/algorithms/*`, planner tests, fixtures, docs | RVVK |
| Preview adapter (Option A) | Rith approves; RVVK drafts |
| Coordinator review screen, approval, conflict UX, key handling | MNSS |
| Optional `frontend/src/maps/*` | RVVK drafts, MNSS reviews and places |
| All writes, keys, versions, authorisation | Rith |

---

## 9. Optional modules (P1, after P0 only)

- **Haversine** `distance_km(lat1, lon1, lat2, lon2)`: finite floats, lat ∈ [−90, 90], lon ∈ [−180, 180], clamp the `asin` argument to ≤ 1; return km; ties broken by id. Straight-line only: no travel time, no road distance, no navigation safety. Origin for unclaimed stock is the collection point; an in-transit load has no live position in the MVP, so proximity uses a labelled last-known/collection reference or is omitted. No volunteer location is collected.
- **Provisional weights** from the master plan (urgency 35 %, cold 25 %, shortage 20 %, proximity 10 %, waiting 10 %) are **UNCONFIRMED** (master plan not available). Treat as P1 candidates; reweight over available signals only; missing timestamps/coordinates reduce the signal set; urgency context stays visible.
- **Weather**: external, optional. Provider terms/attribution unverified. Cache by area with explicit timestamp, proposed TTL 30 min, injected clock, bounded timeout, fake adapter in tests, no secrets in Git/frontend. Never presented as an emergency by itself. No network calls in tests/demo by default.
- **Maps** (MapLibre) only after MNSS review; fictional ID-keyed coordinates in a separate `data/locations.geojson`; attribution shown; accessible fallback list; failure must never block the core flow.

---

## 10. Explicit exclusions

No writes, claims, receipts, deployments or AWS calls from the planner. No change to `openapi.yaml`, DynamoDB model, IAM, SAM, runtime or dependencies without approval. No model training, paid AI API, Bedrock, autonomous agents or solver. No automatic diversion of goods. No fabricated versions, destinations or receipts. No claim of deployed-AWS verification from local runs.

---

## 11. CLI transport (Phase 3a)

Run as:

```text
python -B -m backend.algorithms.cli <subcommand> [options]
```

Pure local transport: no network calls, no file writes, no idempotency-key creation. Reads JSON from a file path or `-` (stdin) and prints canonical JSON (sorted keys, ASCII, compact separators) to `stdout`. On error, prints canonical JSON to `stderr`.

### 11.1 Subcommands

- `recommend-claims --board FILE [--volunteer ID]` — recommends whole-bundle claim candidates (`scope="volunteer"` when `--volunteer` is provided, else `scope="coordinator"`).
- `redistribute --board FILE --assignment ID` — proposes safe redistribution for an in-transit assignment (`scope="coordinator"`).
- `freshness --proposal FILE --board FILE` — checks freshness of a `redistribute` JSON proposal against a newer coordinator board (`scope="coordinator"`).

### 11.2 Exit codes

| Code | Meaning |
|---:|---|
| `0` | `READY` or `FRESH` |
| `2` | Valid input, non-ready outcome (`NO_ELIGIBLE_REQUEST`, `INSUFFICIENT_CAPACITY`, `LIMIT_EXCEEDED`, `NOT_APPLICABLE`, or `STALE_SNAPSHOT`) |
| `1` | Invalid snapshot, invalid proposal, I/O or JSON error, or bad arguments (canonical JSON error emitted on `stderr`) |

### 11.3 Output fields

All subcommands emit canonical JSON containing `status`, `reasons`, `stops`, `shortage`, `removed` (with versions), `captured` versions, `inputFingerprint`, and `intentFingerprint`. `requestBody` is included **only** when `status == "READY"` (built via `materialize_claim_body` / `materialize_reallocate_body`).

### 11.4 Real example outputs

`recommend-claims --board backend/tests/fixtures/planner/fx_seed.json` (exit `0`):

```json
{"captured":{"bundles":[["B1",1]],"requests":[["A-blanket",1]]},"inputFingerprint":"8773f076cc6c3b28703ee43c9b471aeefe1517434d52554913f62e6f284188c1","intentFingerprint":"45e261c61ec4946a9ef43dbb6dc42be30311cfde6d9393b8c27a9d27aadb2d5f","perBundle":[{"bundleId":"B1","candidates":[{"body":{"expectedBundleVersion":1,"expectedRequestVersion":1,"requestId":"A-blanket"},"bundleId":"B1","expectedBundleVersion":1,"expectedRequestVersion":1,"openNeed":50,"quantity":50,"rank":1,"rationale":["Fits whole bundle (50 of open need 50); urgency high; slack 0"],"requestId":"A-blanket","slack":0,"urgency":"high"}]}],"reasons":[],"removed":[],"requestBody":{"expectedBundleVersion":1,"expectedRequestVersion":1,"requestId":"A-blanket"},"shortage":0,"skipped":[],"status":"READY","stops":[]}
```

`redistribute --board backend/tests/fixtures/planner/fx_transit.json --assignment AS1` (exit `0`):

```json
{"assignmentId":"AS1","captured":{"assignment":["AS1",3],"bundle":["B1",3],"involvedRequests":["A-blanket","B-blanket"],"requests":[["A-blanket",3],["B-blanket",1]]},"inputFingerprint":"213245067cfae013b658f471ff15d54f1533d2aa8379dbfcd9bc827cf6f5ea11","intentFingerprint":"f58bf3b1fc4d867ffc8a30a6a3acceb60c20b40d3e7586eb1fa974e527d44244","load":50,"noop":false,"reasons":["Ready: full load 50 placed across 2 stop(s)."],"removed":[],"requestBody":{"expectedVersion":3,"stops":[{"expectedRequestVersion":3,"quantity":20,"requestId":"A-blanket"},{"expectedRequestVersion":1,"quantity":30,"requestId":"B-blanket"}]},"shortage":0,"status":"READY","stops":[{"capacity":20,"expectedRequestVersion":3,"previousOutstanding":50,"quantity":20,"rationale":"Allocated 20 of capacity 20 (retained; urgency high)","requestId":"A-blanket","retained":true},{"capacity":30,"expectedRequestVersion":1,"previousOutstanding":0,"quantity":30,"rationale":"Allocated 30 of capacity 30 (new; urgency normal)","requestId":"B-blanket","retained":false}],"unplaced":0}
```

`freshness --proposal <output-above> --board backend/tests/fixtures/planner/fx_transit.json` (exit `0`):

```json
{"advisory":[],"captured":{"assignment":["AS1",3],"bundle":["B1",3],"involvedRequests":["A-blanket","B-blanket"],"requests":[["A-blanket",3],["B-blanket",1]]},"changes":[],"inputFingerprint":"213245067cfae013b658f471ff15d54f1533d2aa8379dbfcd9bc827cf6f5ea11","intentFingerprint":"f58bf3b1fc4d867ffc8a30a6a3acceb60c20b40d3e7586eb1fa974e527d44244","reasons":[],"recomputeRequired":false,"removed":[],"shortage":0,"status":"FRESH","stops":[]}
```

---

## 12. Known limitations

- **Removed-destination freshness window:** removed-destination versions are retained in the planner snapshot and re-checked just before submission via `check_freshness`, but a small race window remains between that check and the backend commit. The backend's transactional guards remain the real protection and cannot detect every change since the planner snapshot. Rith agreed to consider a contract extension only if needed after integration.
- After both preferred orders fail, the planner checks exact feasibility under both 30-key limits. This does not optimise travel distance.
- **PR02 oracle scope:** the `itertools.product` oracle covers one shelter, at most 4 requests, and small capacities, and does not exercise backend destination limits.
- **Environment:** all results are against `rith@073e955` on a local backend with DynamoDB Local on macOS; no AWS deployment was tested.

---

## 13. Phase 4a audit hardening

- **`INVALID_PROPOSAL` status:** added to `Status` and `FreshnessResult.status`. `check_freshness` and CLI `freshness` require `assignmentId` (non-empty string equal to `captured.assignment[0]`), `captured.assignment` and `captured.bundle` as `(non-empty str, exact int >= 1)`, `captured.requests` as a non-empty list of unique `(non-empty str, exact int >= 1)` pairs, and `captured.involvedRequests` as a non-empty list of unique strings all present in `captured.requests`. Incomplete/malformed proposals return `INVALID_PROPOSAL` (library: `recomputeRequired=True`; CLI: exit `1` with JSON on `stderr`).
- **`E_UNREVIEWED_EXCESS`:** requires `(stop.quantity - stop.delivered) > 0` on the matching stop (aligned with `requests.py` `ACTIVE#` links). Fully delivered stops are not flagged.
- **Inventory completeness:** coordinator scope requires **exactly one** inventory row per supported item (`blanket`, `jacket`): `E_INVENTORY_MISSING` (`retryable=False`) if missing, `E_INVENTORY_DUP` (`retryable=False`) if duplicated, `E_ENUM` for unknown items.
- **Malformed enum types:** every enum field checks `isinstance(value, str)` before set membership, returning `E_TYPE` instead of raising `TypeError: unhashable type`.

### Approval validation update

Freshness accepts the complete READY redistribution output only. It checks the typed stops, removed records, exact involved set, versions, outstanding load, noop, request body and intent fingerprint. With an unchanged assignment version it also checks the actual bundle, prior outstanding quantities and history limits. Unchanged involved versions require matching capacity and item. Unrelated considered alternatives remain advisory. A fingerprint is a consistency check, not proof of authorship. The backend remains authoritative.
