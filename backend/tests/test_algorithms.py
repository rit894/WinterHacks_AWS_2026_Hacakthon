from __future__ import annotations

import copy
import json
import random
from pathlib import Path

import pytest

from backend.algorithms import (
    ClaimCandidate,
    ClaimRecommendations,
    Finding,
    Snapshot,
    ValidationResult,
    materialize_claim_body,
    recommend_claims,
    validate_snapshot,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "planner"


def load_fixture(name: str) -> dict:
    with (FIXTURES_DIR / f"{name}.json").open("r", encoding="utf-8") as f:
        return json.load(f)["board"]


def _recompute_inventory(board: dict) -> None:
    items = ("blanket", "jacket")
    inv = []
    for item in items:
        avail = sum(
            b["quantity"]
            for b in board["bundles"]
            if b["item"] == item and b["status"] == "available"
        )
        res = sum(
            b["quantity"]
            for b in board["bundles"]
            if b["item"] == item and b["status"] == "reserved"
        )
        delivered_by_bundle: dict[str, int] = {}
        for a in board["assignments"]:
            if a["status"] != "cancelled":
                delivered_by_bundle[a["bundleId"]] = sum(
                    s["delivered"] for s in a["stops"]
                )
        in_transit = sum(
            b["quantity"] - delivered_by_bundle.get(b["id"], 0)
            for b in board["bundles"]
            if b["item"] == item and b["status"] == "in_transit"
        )
        delivered = sum(
            delivered_by_bundle.get(b["id"], 0)
            for b in board["bundles"]
            if b["item"] == item and b["status"] in ("in_transit", "delivered")
        )
        inv.append(
            {
                "item": item,
                "available": avail,
                "reserved": res,
                "inTransit": in_transit,
                "delivered": delivered,
            }
        )
    board["inventory"] = inv


def _validated(board: dict, scope: str = "coordinator") -> Snapshot:
    res = validate_snapshot(board, scope=scope)
    assert res.ok, f"Unexpected validation errors: {res.errors}"
    assert res.snapshot is not None
    return res.snapshot


# =============================================================================
# A01 - A08d: Initial whole-bundle match
# =============================================================================


def test_a01_exact_fit() -> None:
    board = load_fixture("fx_seed")
    snap = _validated(board)
    recs = recommend_claims(snap)
    assert recs.status == "READY"
    assert len(recs.perBundle) == 1
    bundle_id, candidates = recs.perBundle[0]
    assert bundle_id == "B1"
    assert len(candidates) == 1
    cand = candidates[0]
    assert cand.requestId == "A-blanket"
    assert cand.quantity == 50
    assert cand.openNeed == 50
    assert cand.slack == 0
    body = materialize_claim_body(cand)
    assert body == {
        "requestId": "A-blanket",
        "expectedBundleVersion": 1,
        "expectedRequestVersion": 1,
    }


def test_a02_open_need_49() -> None:
    board = load_fixture("fx_seed")
    board["requests"] = [r for r in board["requests"] if r["id"] == "A-blanket"]
    board["requests"][0]["target"] = 49
    snap = _validated(board)
    recs = recommend_claims(snap)
    assert recs.status == "NO_ELIGIBLE_REQUEST"
    assert recs.perBundle == ()
    assert ("B1", "insufficient_open_need") in recs.skipped


def test_a03_no_split_25_25() -> None:
    board = load_fixture("fx_seed")
    board["requests"][0]["target"] = 25
    board["requests"][1]["target"] = 25
    snap = _validated(board)
    recs = recommend_claims(snap)
    assert recs.status == "NO_ELIGIBLE_REQUEST"
    assert recs.perBundle == ()
    assert ("B1", "insufficient_open_need") in recs.skipped


def test_a04_zero_target() -> None:
    board = load_fixture("fx_seed")
    board["requests"][0]["target"] = 0
    board["requests"][1]["target"] = 0
    snap = _validated(board)
    recs = recommend_claims(snap)
    assert recs.status == "NO_ELIGIBLE_REQUEST"
    assert recs.perBundle == ()


def test_a05_fully_committed() -> None:
    board = load_fixture("fx_seed")
    board["requests"][0]["target"] = 50
    board["requests"][0]["allocated"] = 50
    board["requests"][1]["target"] = 0
    # Volunteer scope skips global-total checks so we can test open_need=0 directly
    snap = _validated(board, scope="volunteer")
    recs = recommend_claims(snap)
    assert recs.status == "NO_ELIGIBLE_REQUEST"
    assert recs.perBundle == ()


def test_a06_mixed_item() -> None:
    board = load_fixture("fx_seed")
    board["bundles"][0]["item"] = "jacket"
    _recompute_inventory(board)
    snap = _validated(board)
    recs = recommend_claims(snap)
    assert recs.status == "NO_ELIGIBLE_REQUEST"
    assert recs.perBundle == ()


def test_a07_bundle_not_available() -> None:
    for status in ("reserved", "in_transit", "delivered"):
        board = load_fixture("fx_seed")
        board["bundles"][0]["status"] = status
        snap = _validated(board, scope="volunteer")
        recs = recommend_claims(snap)
        assert recs.perBundle == ()
        assert ("B1", "bundle_not_available") in recs.skipped


def test_a08_no_requests() -> None:
    board = load_fixture("fx_seed")
    board["requests"] = []
    snap = _validated(board)
    recs = recommend_claims(snap)
    assert recs.status == "NO_ELIGIBLE_REQUEST"
    assert recs.perBundle == ()


def test_a08b_seed_b_blanket_not_eligible() -> None:
    board = load_fixture("fx_seed")
    snap = _validated(board)
    recs = recommend_claims(snap)
    candidate_ids = [c.requestId for _, cands in recs.perBundle for c in cands]
    assert "B-blanket" not in candidate_ids
    assert candidate_ids == ["A-blanket"]


def test_a08d_planner_never_reserves() -> None:
    board = load_fixture("fx_seed")
    before = copy.deepcopy(board)
    snap = _validated(board)
    recs1 = recommend_claims(snap)
    recs2 = recommend_claims(snap)
    assert board == before
    assert recs1 == recs2


# =============================================================================
# A09 - A14: Ranking
# =============================================================================


def test_a09_urgency_order() -> None:
    board = load_fixture("fx_seed")
    board["requests"] = [
        {
            "id": "R-norm",
            "shelterId": "A",
            "item": "blanket",
            "target": 50,
            "allocated": 0,
            "delivered": 0,
            "urgency": "normal",
            "version": 1,
        },
        {
            "id": "R-crit",
            "shelterId": "A",
            "item": "blanket",
            "target": 50,
            "allocated": 0,
            "delivered": 0,
            "urgency": "critical",
            "version": 1,
        },
        {
            "id": "R-high",
            "shelterId": "A",
            "item": "blanket",
            "target": 50,
            "allocated": 0,
            "delivered": 0,
            "urgency": "high",
            "version": 1,
        },
    ]
    snap = _validated(board)
    recs = recommend_claims(snap)
    ids = [c.requestId for c in recs.perBundle[0][1]]
    assert ids == ["R-crit", "R-high", "R-norm"]


def test_a10_tie_break_by_id() -> None:
    board = load_fixture("fx_seed")
    board["requests"] = [
        {
            "id": rid,
            "shelterId": "A",
            "item": "blanket",
            "target": 50,
            "allocated": 0,
            "delivered": 0,
            "urgency": "high",
            "version": 1,
        }
        for rid in ("R-c", "R-a", "R-b")
    ]
    snap = _validated(board)
    for _ in range(100):
        recs = recommend_claims(snap)
        ids = [c.requestId for c in recs.perBundle[0][1]]
        assert ids == ["R-a", "R-b", "R-c"]


def test_a11_shuffled_input() -> None:
    board = load_fixture("fx_seed")
    board["requests"] = [
        {
            "id": f"R-{i}",
            "shelterId": "A" if i % 2 == 0 else "B",
            "item": "blanket",
            "target": 50 + (i * 5),
            "allocated": 0,
            "delivered": 0,
            "urgency": ["normal", "high", "critical"][i % 3],
            "version": 1,
        }
        for i in range(6)
    ]
    baseline = recommend_claims(_validated(board))
    rng = random.Random(42)
    for _ in range(50):
        shuffled = copy.deepcopy(board)
        rng.shuffle(shuffled["places"])
        rng.shuffle(shuffled["bundles"])
        rng.shuffle(shuffled["requests"])
        rng.shuffle(shuffled["assignments"])
        rng.shuffle(shuffled["inventory"])
        assert recommend_claims(_validated(shuffled)) == baseline


def test_a12_slack_ordering() -> None:
    board = load_fixture("fx_seed")
    board["requests"] = [
        {
            "id": "R-80",
            "shelterId": "A",
            "item": "blanket",
            "target": 80,
            "allocated": 0,
            "delivered": 0,
            "urgency": "high",
            "version": 1,
        },
        {
            "id": "R-50",
            "shelterId": "A",
            "item": "blanket",
            "target": 50,
            "allocated": 0,
            "delivered": 0,
            "urgency": "high",
            "version": 1,
        },
        {
            "id": "R-55",
            "shelterId": "A",
            "item": "blanket",
            "target": 55,
            "allocated": 0,
            "delivered": 0,
            "urgency": "high",
            "version": 1,
        },
    ]
    snap = _validated(board)
    recs = recommend_claims(snap)
    ids = [c.requestId for c in recs.perBundle[0][1]]
    assert ids == ["R-50", "R-55", "R-80"]


def test_a13_missing_optional_signals() -> None:
    board = load_fixture("fx_seed")
    snap = _validated(board)
    recs = recommend_claims(snap)
    assert recs.status == "READY"
    rationale = " ".join(recs.perBundle[0][1][0].rationale).lower()
    assert "km" not in rationale
    assert "distance" not in rationale


def test_a14_all_equivalent() -> None:
    board = load_fixture("fx_seed")
    board["requests"] = [
        {
            "id": rid,
            "shelterId": "A",
            "item": "blanket",
            "target": 60,
            "allocated": 0,
            "delivered": 0,
            "urgency": "normal",
            "version": 1,
        }
        for rid in ("Z-1", "A-1", "M-1")
    ]
    snap = _validated(board)
    recs = recommend_claims(snap)
    ids = [c.requestId for c in recs.perBundle[0][1]]
    assert ids == ["A-1", "M-1", "Z-1"]


# =============================================================================
# V01 - V16: Snapshot validation
# =============================================================================


def _assert_invalid(board: dict, expected_code: str, *, scope: str = "coordinator", retryable: bool | None = None) -> ValidationResult:
    before = copy.deepcopy(board)
    res = validate_snapshot(board, scope=scope)
    assert board == before, "validate_snapshot mutated input"
    assert not res.ok
    assert res.snapshot is None
    codes = {e.code for e in res.errors}
    assert expected_code in codes, f"Expected {expected_code}, got {res.errors}"
    assert all(e.path for e in res.errors)
    if retryable is not None:
        assert res.retryable is retryable
    return res


def test_v01_duplicate_ids() -> None:
    for key in ("places", "bundles", "requests", "assignments"):
        board = load_fixture("fx_transit")
        board[key].append(copy.deepcopy(board[key][0]))
        _assert_invalid(board, "E_DUP_ID")

    board = load_fixture("fx_transit")
    stop = copy.deepcopy(board["assignments"][0]["stops"][0])
    board["assignments"][0]["stops"].append(stop)
    _assert_invalid(board, "E_DUP_ID")


def test_v02_missing_refs() -> None:
    board = load_fixture("fx_transit")
    board["assignments"][0]["stops"][0]["requestId"] = "NO_SUCH_REQ"
    _assert_invalid(board, "E_MISSING_REF")

    board = load_fixture("fx_transit")
    board["assignments"][0]["bundleId"] = "NO_SUCH_BUNDLE"
    _assert_invalid(board, "E_MISSING_REF")

    board = load_fixture("fx_transit")
    board["requests"][0]["shelterId"] = "NO_SUCH_SHELTER"
    _assert_invalid(board, "E_MISSING_REF")

    board = load_fixture("fx_transit")
    board["bundles"][0]["pointId"] = "NO_SUCH_POINT"
    _assert_invalid(board, "E_MISSING_REF")


def test_v03_wrong_roles() -> None:
    board = load_fixture("fx_transit")
    board["bundles"][0]["pointId"] = "A"  # shelter
    _assert_invalid(board, "E_ROLE")

    board = load_fixture("fx_transit")
    board["requests"][0]["shelterId"] = "C1"  # collection
    _assert_invalid(board, "E_ROLE")


@pytest.mark.parametrize("bad_ver", [0, -1, 1.0, "1", True, None])
def test_v04_bad_versions(bad_ver: object) -> None:
    for section in ("bundles", "requests", "assignments"):
        board = load_fixture("fx_transit")
        board[section][0]["version"] = bad_ver
        _assert_invalid(board, "E_VERSION", retryable=False)


@pytest.mark.parametrize("bad_qty,code", [
    (-1, "E_QTY_RANGE"),
    (2.5, "E_QTY_TYPE"),
    (True, "E_QTY_TYPE"),
    ("3", "E_QTY_TYPE"),
    (None, "E_QTY_TYPE"),
])
def test_v05_bad_quantities(bad_qty: object, code: str) -> None:
    board = load_fixture("fx_transit")
    board["bundles"][0]["quantity"] = bad_qty
    _assert_invalid(board, code)


def test_v05_zero_stop_quantity() -> None:
    board = load_fixture("fx_transit")
    board["assignments"][0]["stops"][0]["quantity"] = 0
    _assert_invalid(board, "E_QTY_RANGE")


def test_v06_stop_delivered_gt_quantity() -> None:
    board = load_fixture("fx_transit")
    board["assignments"][0]["stops"][0]["delivered"] = 51
    _assert_invalid(board, "E_QTY_RANGE")


def test_v07_request_delivered_gt_target() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 0
    board["requests"][0]["delivered"] = 5
    _assert_invalid(board, "E_QTY_RANGE")


def test_v08_own_old_gt_allocated() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["allocated"] = 10
    _assert_invalid(board, "E_OWN_OLD")


def test_v09_item_mix() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["item"] = "jacket"
    _assert_invalid(board, "E_ITEM_MIX")


def test_v10_schema_and_enums() -> None:
    board = load_fixture("fx_transit")
    del board["requests"]
    _assert_invalid(board, "E_TYPE", retryable=False)

    board = load_fixture("fx_transit")
    board["requests"] = {}
    _assert_invalid(board, "E_TYPE", retryable=False)

    board = load_fixture("fx_transit")
    board["assignments"][0]["item"] = "blanket"
    _assert_invalid(board, "E_UNKNOWN_FIELD", retryable=False)

    board = load_fixture("fx_transit")
    board["requests"][0]["urgency"] = "urgent"
    _assert_invalid(board, "E_ENUM", retryable=False)


def test_v11_redacted_and_partial() -> None:
    board = load_fixture("fx_transit")
    board["assignments"][0]["volunteerId"] = "redacted"
    board["bundles"] = []
    _assert_invalid(board, "E_REDACTED")

    # Volunteer view passed with coordinator scope (missing bundle or mismatch)
    board = load_fixture("fx_transit")
    board["requests"] = [r for r in board["requests"] if r["id"] != "B-blanket"]
    # Removing a request with allocated=0 still leaves a valid board unless referenced;
    # removing A-blanket breaks both ref and alloc.
    board2 = load_fixture("fx_transit")
    board2["requests"] = [r for r in board2["requests"] if r["id"] != "A-blanket"]
    _assert_invalid(board2, "E_MISSING_REF")


def test_v12_consistency_and_torn_read() -> None:
    # Σ stop.quantity != bundle.quantity
    board = load_fixture("fx_transit")
    board["assignments"][0]["stops"][0]["quantity"] = 40
    _assert_invalid(board, "E_TOTALS")

    # bundle in_transit, assignment reserved
    board = load_fixture("fx_transit")
    board["assignments"][0]["status"] = "reserved"
    _assert_invalid(board, "E_STATUS_MISMATCH", retryable=True)

    # two live assignments on one bundle
    board = load_fixture("fx_transit")
    a2 = copy.deepcopy(board["assignments"][0])
    a2["id"] = "AS2"
    board["assignments"].append(a2)
    _assert_invalid(board, "E_STATUS_MISMATCH", retryable=True)

    # inventory[] off by 1
    board = load_fixture("fx_transit")
    board["inventory"][0]["inTransit"] = 49
    _assert_invalid(board, "E_INVENTORY_MISMATCH", retryable=True)

    # request allocated != Σ outstanding
    board = load_fixture("fx_transit")
    board["requests"][1]["allocated"] = 5
    _assert_invalid(board, "E_ALLOC_MISMATCH", retryable=True)

    # unreviewed excess
    board = load_fixture("fx_transit")
    board["assignments"][0]["needsReview"] = False
    _assert_invalid(board, "E_UNREVIEWED_EXCESS", retryable=True)


def test_v13_legitimate_overcommit_accepted() -> None:
    board = load_fixture("fx_transit")
    snap = _validated(board, scope="coordinator")
    assert snap.requests[0].target == 20
    assert snap.requests[0].allocated == 50


def test_v14_boundary_target_equals_delivered() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 50
    board["requests"][0]["delivered"] = 50
    board["requests"][0]["allocated"] = 0
    board["assignments"][0]["status"] = "delivered"
    board["assignments"][0]["needsReview"] = False
    board["assignments"][0]["stops"][0]["delivered"] = 50
    board["bundles"][0]["status"] = "delivered"
    _recompute_inventory(board)
    snap = _validated(board, scope="coordinator")
    assert snap.requests[0].target == snap.requests[0].delivered == 50


def test_v15_purity_no_mutation_on_errors() -> None:
    board = load_fixture("fx_transit")
    board["bundles"][0]["quantity"] = -5
    before = copy.deepcopy(board)
    res = validate_snapshot(board, scope="coordinator")
    assert not res.ok
    assert board == before


def test_v16_retryable_flag_distinction() -> None:
    # Torn-read -> retryable=True
    board_torn = load_fixture("fx_transit")
    board_torn["inventory"][0]["inTransit"] = 49
    _assert_invalid(board_torn, "E_INVENTORY_MISMATCH", retryable=True)

    # Schema error -> retryable=False
    board_schema = load_fixture("fx_transit")
    board_schema["bundles"][0]["version"] = 0
    _assert_invalid(board_schema, "E_VERSION", retryable=False)


# =============================================================================
# Phase 3d: Coordinator board without completed assignments (T1-T4 & negatives)
# =============================================================================


def _completed_delivery_board() -> dict:
    """Real backend shape after B1 (50 blankets) is fully delivered to A-blanket.
    Completed assignment is absent from assignments[]; bundle has status='delivered'.
    """
    return {
        "places": [
            {"id": "C1", "name": "Campus", "role": "collection"},
            {"id": "A", "name": "Shelter A", "role": "shelter"},
            {"id": "B", "name": "Shelter B", "role": "shelter"},
        ],
        "bundles": [
            {"id": "B1", "pointId": "C1", "item": "blanket", "quantity": 50, "status": "delivered", "version": 4},
        ],
        "requests": [
            {"id": "A-blanket", "shelterId": "A", "item": "blanket", "target": 50, "allocated": 0, "delivered": 50, "urgency": "high", "version": 4},
            {"id": "B-blanket", "shelterId": "B", "item": "blanket", "target": 30, "allocated": 0, "delivered": 0, "urgency": "normal", "version": 1},
        ],
        "assignments": [],
        "inventory": [
            {"item": "blanket", "available": 0, "reserved": 0, "inTransit": 0, "delivered": 50},
            {"item": "jacket", "available": 0, "reserved": 0, "inTransit": 0, "delivered": 0},
        ],
    }


def test_v17_t1_completed_delivery_assignment_gone() -> None:
    board = _completed_delivery_board()
    snap = _validated(board, scope="coordinator")
    assert snap.assignments == ()
    assert snap.inventory[0].delivered == 50


def test_v18_t2_new_donation_after_completed_delivery() -> None:
    board = _completed_delivery_board()
    board["bundles"].append(
        {"id": "B2", "pointId": "C1", "item": "blanket", "quantity": 25, "status": "available", "version": 1}
    )
    board["inventory"][0]["available"] = 25
    snap = _validated(board, scope="coordinator")
    assert len(snap.bundles) == 2
    assert snap.inventory[0].available == 25
    assert snap.inventory[0].delivered == 50


def test_v19_t3_completed_plus_partial_live_assignment() -> None:
    board = _completed_delivery_board()
    board["bundles"].append(
        {"id": "B2", "pointId": "C1", "item": "blanket", "quantity": 30, "status": "in_transit", "version": 2}
    )
    board["requests"][1]["allocated"] = 20
    board["requests"][1]["delivered"] = 10
    board["assignments"].append(
        {
            "id": "AS2",
            "bundleId": "B2",
            "volunteerId": "v1",
            "status": "in_transit",
            "needsReview": False,
            "version": 3,
            "stops": [{"requestId": "B-blanket", "quantity": 30, "delivered": 10}],
        }
    )
    board["inventory"][0]["inTransit"] = 20
    board["inventory"][0]["delivered"] = 60  # 50 completed + 10 partial live
    snap = _validated(board, scope="coordinator")
    assert len(snap.assignments) == 1
    assert snap.inventory[0].inTransit == 20
    assert snap.inventory[0].delivered == 60


def test_v20_t4_historical_delivered_plus_overcommitted_live() -> None:
    board = _completed_delivery_board()
    board["bundles"].append(
        {"id": "B2", "pointId": "C1", "item": "blanket", "quantity": 30, "status": "in_transit", "version": 2}
    )
    board["requests"][0]["target"] = 60  # delivered 50 + allocated 30 = 80 > 60 (overcommit)
    board["requests"][0]["allocated"] = 30
    board["assignments"].append(
        {
            "id": "AS2",
            "bundleId": "B2",
            "volunteerId": "v1",
            "status": "in_transit",
            "needsReview": True,
            "version": 3,
            "stops": [{"requestId": "A-blanket", "quantity": 30, "delivered": 0}],
        }
    )
    board["inventory"][0]["inTransit"] = 30
    board["inventory"][0]["delivered"] = 50
    snap = _validated(board, scope="coordinator")
    assert snap.requests[0].delivered == 50
    assert snap.requests[0].allocated == 30


def test_v21_negative_allocated_mismatch() -> None:
    board = _completed_delivery_board()
    board["requests"][0]["allocated"] = 5  # no live assignments exist
    _assert_invalid(board, "E_ALLOC_MISMATCH", retryable=True)


def test_v22_negative_inventory_buckets_mismatch() -> None:
    # available mismatch
    board = _completed_delivery_board()
    board["inventory"][0]["available"] = 10
    _assert_invalid(board, "E_INVENTORY_MISMATCH", retryable=True)

    # reserved mismatch
    board = _completed_delivery_board()
    board["inventory"][0]["reserved"] = 10
    _assert_invalid(board, "E_INVENTORY_MISMATCH", retryable=True)

    # inTransit mismatch
    board = _completed_delivery_board()
    board["inventory"][0]["inTransit"] = 10
    _assert_invalid(board, "E_INVENTORY_MISMATCH", retryable=True)


def test_v23_negative_per_item_conservation_broken() -> None:
    # available + reserved + inTransit + delivered (49) != sum(bundle.quantity) (50)
    board = _completed_delivery_board()
    board["inventory"][0]["delivered"] = 49
    _assert_invalid(board, "E_INVENTORY_MISMATCH", retryable=True)


def test_v24_negative_request_delivered_less_than_live_stops() -> None:
    board = _completed_delivery_board()
    board["bundles"].append(
        {"id": "B2", "pointId": "C1", "item": "blanket", "quantity": 30, "status": "in_transit", "version": 2}
    )
    board["requests"][1]["allocated"] = 20
    board["requests"][1]["delivered"] = 5  # live stop already shows 10 delivered
    board["assignments"].append(
        {
            "id": "AS2",
            "bundleId": "B2",
            "volunteerId": "v1",
            "status": "in_transit",
            "needsReview": False,
            "version": 3,
            "stops": [{"requestId": "B-blanket", "quantity": 30, "delivered": 10}],
        }
    )
    board["inventory"][0]["inTransit"] = 20
    board["inventory"][0]["delivered"] = 60
    _assert_invalid(board, "E_DELIVERED_MISMATCH", retryable=True)


def test_v25_negative_inventory_delivered_ne_sum_request_delivered() -> None:
    # Conservation holds (50 == 50) but request.delivered sum (40) != inventory.delivered (50)
    board = _completed_delivery_board()
    board["requests"][0]["delivered"] = 40
    _assert_invalid(board, "E_DELIVERED_MISMATCH", retryable=True)


def test_v26_negative_live_assignment_missing_bundle_and_duplicate_live() -> None:
    # Live in_transit assignment with missing bundle
    board = load_fixture("fx_transit")
    board["bundles"] = []
    _assert_invalid(board, "E_MISSING_REF", retryable=False)

    # Two live assignments on one bundle
    board = load_fixture("fx_transit")
    a2 = copy.deepcopy(board["assignments"][0])
    a2["id"] = "AS2"
    board["assignments"].append(a2)
    _assert_invalid(board, "E_STATUS_MISMATCH", retryable=True)

