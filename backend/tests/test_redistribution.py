from __future__ import annotations

import ast
import copy
import itertools
import json
import random
from pathlib import Path

import pytest

from backend.algorithms import (
    Limits,
    NotReady,
    RedistributionProposal,
    Snapshot,
    check_freshness,
    explain_shortage,
    materialize_reallocate_body,
    propose_redistribution,
    validate_snapshot,
)

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "planner"
ALGO_DIR = Path(__file__).parent.parent / "algorithms"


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


def _fx_partial() -> dict:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 20
    board["requests"][0]["allocated"] = 40
    board["requests"][0]["delivered"] = 10
    board["assignments"][0]["stops"][0]["quantity"] = 50
    board["assignments"][0]["stops"][0]["delivered"] = 10
    _recompute_inventory(board)
    return board


def _fx_other() -> dict:
    """Two assignments share A-blanket: AS1 owns 20 outstanding, AS2 owns 15 outstanding.
    A-blanket: target 40, delivered 5, allocated 35.
    Other = 15, cap_A for AS1 = 40 - 5 - 15 = 20.
    Ordinary open_need = max(0, 40 - 5 - 35) = 0.
    """
    return {
        "places": [
            {"id": "C1", "name": "Campus", "role": "collection"},
            {"id": "A", "name": "Shelter A", "role": "shelter"},
            {"id": "B", "name": "Shelter B", "role": "shelter"},
        ],
        "bundles": [
            {"id": "B1", "pointId": "C1", "item": "blanket", "quantity": 20, "status": "in_transit", "version": 2},
            {"id": "B2", "pointId": "C1", "item": "blanket", "quantity": 20, "status": "in_transit", "version": 2},
        ],
        "requests": [
            {"id": "A-blanket", "shelterId": "A", "item": "blanket", "target": 40, "allocated": 35, "delivered": 5, "urgency": "high", "version": 3},
            {"id": "B-blanket", "shelterId": "B", "item": "blanket", "target": 30, "allocated": 0, "delivered": 0, "urgency": "normal", "version": 1},
        ],
        "assignments": [
            {
                "id": "AS1", "bundleId": "B1", "volunteerId": "v1",
                "status": "in_transit", "needsReview": True, "version": 2,
                "stops": [{"requestId": "A-blanket", "quantity": 20, "delivered": 0}],
            },
            {
                "id": "AS2", "bundleId": "B2", "volunteerId": "v2",
                "status": "in_transit", "needsReview": False, "version": 2,
                "stops": [{"requestId": "A-blanket", "quantity": 20, "delivered": 5}],
            },
        ],
        "inventory": [
            {"item": "blanket", "available": 0, "reserved": 0, "inTransit": 35, "delivered": 5},
            {"item": "jacket", "available": 0, "reserved": 0, "inTransit": 0, "delivered": 0},
        ],
    }


def _fx_many(n_new: int, *, include_history_only: bool = False) -> dict:
    """Build a valid board with AS1 having 1 old stop (load = n_new) and n_new small requests cap=1 each."""
    load = n_new
    places = [
        {"id": "C1", "name": "Campus", "role": "collection"},
        {"id": "A", "name": "Shelter A", "role": "shelter"},
    ]
    requests = [
        {"id": "OLD", "shelterId": "A", "item": "blanket", "target": 0, "allocated": load, "delivered": 0, "urgency": "normal", "version": 1},
    ]
    stops = [{"requestId": "OLD", "quantity": load, "delivered": 0}]
    bundle_qty = load
    if include_history_only:
        requests.append(
            {"id": "HIST", "shelterId": "A", "item": "blanket", "target": 5, "allocated": 0, "delivered": 5, "urgency": "normal", "version": 1}
        )
        stops.append({"requestId": "HIST", "quantity": 5, "delivered": 5})
        bundle_qty += 5
    for i in range(n_new):
        requests.append(
            {"id": f"N{i:02d}", "shelterId": "A", "item": "blanket", "target": 1, "allocated": 0, "delivered": 0, "urgency": "normal", "version": 1}
        )
    board = {
        "places": places,
        "bundles": [{"id": "B1", "pointId": "C1", "item": "blanket", "quantity": bundle_qty, "status": "in_transit", "version": 2}],
        "requests": requests,
        "assignments": [
            {
                "id": "AS1", "bundleId": "B1", "volunteerId": "v1",
                "status": "in_transit", "needsReview": True, "version": 2,
                "stops": stops,
            }
        ],
        "inventory": [],
    }
    _recompute_inventory(board)
    return board


# =============================================================================
# R01 - R09: Redistribution
# =============================================================================


def test_r01_fx_transit() -> None:
    snap = _validated(load_fixture("fx_transit"))
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert prop.shortage == 0
    assert [(s.requestId, s.quantity, s.expectedRequestVersion) for s in prop.stops] == [
        ("A-blanket", 20, 3),
        ("B-blanket", 30, 1),
    ]
    assert prop.removed == ()
    assert not prop.noop


def test_r02_larger_capacity_first() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 0
    board["requests"].append(
        {"id": "C-blanket", "shelterId": "B", "item": "blanket", "target": 40, "allocated": 0, "delivered": 0, "urgency": "normal", "version": 1}
    )
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert prop.shortage == 0
    assert [(s.requestId, s.quantity) for s in prop.stops] == [
        ("C-blanket", 40),
        ("B-blanket", 10),
    ]
    assert [r.requestId for r in prop.removed] == ["A-blanket"]


def test_r03_shortage() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 0
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "INSUFFICIENT_CAPACITY"
    assert prop.shortage == 20
    assert [(s.requestId, s.quantity) for s in prop.stops] == [("B-blanket", 30)]
    with pytest.raises(NotReady):
        materialize_reallocate_body(prop)
    lines = explain_shortage(prop)
    assert any("20" in line for line in lines)


def test_r04_partial_receipt_first() -> None:
    snap = _validated(_fx_partial())
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert prop.load == 40
    assert prop.shortage == 0
    assert [(s.requestId, s.quantity) for s in prop.stops] == [
        ("A-blanket", 10),
        ("B-blanket", 30),
    ]


def test_r05_exact_capacity_sum() -> None:
    snap = _validated(load_fixture("fx_transit"))
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert prop.shortage == 0
    assert sum(s.quantity for s in prop.stops) == prop.load


def test_r06_one_short() -> None:
    board = load_fixture("fx_transit")
    board["requests"][1]["target"] = 29
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "INSUFFICIENT_CAPACITY"
    assert prop.shortage == 1
    assert sum(s.quantity for s in prop.stops) + prop.shortage == prop.load


def test_r07_zero_eligible_destinations() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 0
    board["requests"][1]["target"] = 0
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "INSUFFICIENT_CAPACITY"
    assert prop.shortage == 50
    assert prop.stops == ()


def test_r08_noop_when_unchanged() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 50
    board["assignments"][0]["needsReview"] = False
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert prop.noop is True
    assert [(s.requestId, s.quantity) for s in prop.stops] == [("A-blanket", 50)]


def test_r09_repeatable_and_pure() -> None:
    board = load_fixture("fx_transit")
    before = copy.deepcopy(board)
    snap = _validated(board)
    first = propose_redistribution(snap, "AS1")
    for _ in range(100):
        assert propose_redistribution(snap, "AS1") == first
    assert board == before


# =============================================================================
# R10 - R19b: Accounting
# =============================================================================


def test_r10_and_r11_other_assignment_and_own_old() -> None:
    snap = _validated(_fx_other())
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert prop.load == 20
    # AS1's own 20 is restored into capacity (other=15, cap_A=40-5-15=20)
    assert [(s.requestId, s.quantity) for s in prop.stops] == [("A-blanket", 20)]
    assert prop.stops[0].capacity == 20
    assert prop.noop is True


def test_r12_delivered_includes_other_receipts() -> None:
    board = _fx_other()
    board["requests"][0]["target"] = 30  # cap_A = 30 - 5(other's receipt) - 15(other) = 10
    board["assignments"][0]["needsReview"] = True
    board["assignments"][1]["needsReview"] = True
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert [(s.requestId, s.quantity) for s in prop.stops] == [
        ("A-blanket", 10),
        ("B-blanket", 10),
    ]


def test_r13_removed_destination_with_history() -> None:
    board = _fx_partial()
    board["requests"][0]["target"] = 10  # cap_A = 10 - 10 - 0 = 0
    board["requests"][1]["target"] = 40  # B takes all 40 remaining
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert [(s.requestId, s.quantity) for s in prop.stops] == [("B-blanket", 40)]
    assert [r.requestId for r in prop.removed] == ["A-blanket"]
    body = materialize_reallocate_body(prop)
    assert all("delivered" not in s for s in body["stops"])


def test_r14_retained_destination_with_history_outstanding_only() -> None:
    snap = _validated(_fx_partial())
    prop = propose_redistribution(snap, "AS1")
    body = materialize_reallocate_body(prop)
    assert body["stops"] == [
        {"requestId": "A-blanket", "quantity": 10, "expectedRequestVersion": 3},
        {"requestId": "B-blanket", "quantity": 30, "expectedRequestVersion": 1},
    ]


def test_r15_r16_r17_unique_positive_int_stops() -> None:
    board = _fx_many(5)
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    ids = [s.requestId for s in prop.stops]
    assert len(ids) == len(set(ids)) == 5
    for s in prop.stops:
        assert type(s.quantity) is int
        assert s.quantity >= 1


def test_r18_jacket_mirror() -> None:
    board = load_fixture("fx_transit")
    board["bundles"][0]["item"] = "jacket"
    for r in board["requests"]:
        r["item"] = "jacket"
    board["requests"].append(
        {"id": "Z-blanket", "shelterId": "B", "item": "blanket", "target": 100, "allocated": 0, "delivered": 0, "urgency": "critical", "version": 1}
    )
    _recompute_inventory(board)
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert [(s.requestId, s.quantity) for s in prop.stops] == [
        ("A-blanket", 20),
        ("B-blanket", 30),
    ]
    assert all(s.requestId != "Z-blanket" for s in prop.stops)


def test_r19_delivered_assignment_not_applicable() -> None:
    board = load_fixture("fx_transit")
    board["assignments"][0]["status"] = "delivered"
    board["assignments"][0]["needsReview"] = False
    board["assignments"][0]["stops"][0]["delivered"] = 50
    board["bundles"][0]["status"] = "delivered"
    board["requests"][0]["target"] = 50
    board["requests"][0]["delivered"] = 50
    board["requests"][0]["allocated"] = 0
    _recompute_inventory(board)
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "NOT_APPLICABLE"


def test_r19b_conservation() -> None:
    snap = _validated(load_fixture("fx_transit"))
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert sum(s.quantity for s in prop.stops) == prop.load
    old_map = {"A-blanket": 50}
    new_map = {s.requestId: s.quantity for s in prop.stops}
    deltas = sum(new_map.get(k, 0) - old_map.get(k, 0) for k in set(old_map) | set(new_map))
    assert deltas == 0


# =============================================================================
# R20 - R26: Status gates and bounds
# =============================================================================


def test_r20_non_in_transit_not_applicable() -> None:
    for st in ("reserved", "cancelled", "delivered"):
        board = load_fixture("fx_transit")
        board["assignments"][0]["status"] = st
        if st == "reserved":
            board["bundles"][0]["status"] = "reserved"
        elif st == "delivered":
            board["bundles"][0]["status"] = "delivered"
            board["assignments"][0]["needsReview"] = False
            board["assignments"][0]["stops"][0]["delivered"] = 50
            board["requests"][0]["target"] = 50
            board["requests"][0]["delivered"] = 50
            board["requests"][0]["allocated"] = 0
        else:  # cancelled
            board["bundles"][0]["status"] = "available"
            board["assignments"][0]["needsReview"] = False
            board["requests"][0]["allocated"] = 0
        _recompute_inventory(board)
        snap = _validated(board)
        prop = propose_redistribution(snap, "AS1")
        assert prop.status == "NOT_APPLICABLE"


def test_r21_needs_review_false_allowed() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 50
    board["assignments"][0]["needsReview"] = False
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"


def test_r22_old_new_union_limit_30_vs_31() -> None:
    snap30 = _validated(_fx_many(29))  # 1 old + 29 new = 30
    prop30 = propose_redistribution(snap30, "AS1")
    assert prop30.status == "READY"

    snap31 = _validated(_fx_many(30))  # 1 old + 30 new = 31
    prop31 = propose_redistribution(snap31, "AS1")
    assert prop31.status == "LIMIT_EXCEEDED"


def test_r23_history_new_union_limit_30_vs_31() -> None:
    snap30 = _validated(_fx_many(29, include_history_only=True))  # 1 hist + 29 new = 30
    prop30 = propose_redistribution(snap30, "AS1")
    assert prop30.status == "READY"

    snap31 = _validated(_fx_many(30, include_history_only=True))  # 1 hist + 30 new = 31
    prop31 = propose_redistribution(snap31, "AS1")
    assert prop31.status == "LIMIT_EXCEEDED"


def test_r24_second_pass_reorder_fits_limits() -> None:
    # Policy order picks 2 critical tiny (cap=1 each) + 1 normal big (cap=2) => 3 new + 1 old = 4 (>3)
    # Limit-minimising order picks 1 normal big (cap=2) => 1 new + 1 old = 2 (<=3)
    board = {
        "places": [
            {"id": "C1", "name": "Campus", "role": "collection"},
            {"id": "A", "name": "Shelter A", "role": "shelter"},
        ],
        "bundles": [{"id": "B1", "pointId": "C1", "item": "blanket", "quantity": 2, "status": "in_transit", "version": 2}],
        "requests": [
            {"id": "OLD", "shelterId": "A", "item": "blanket", "target": 0, "allocated": 2, "delivered": 0, "urgency": "normal", "version": 1},
            {"id": "C1", "shelterId": "A", "item": "blanket", "target": 1, "allocated": 0, "delivered": 0, "urgency": "critical", "version": 1},
            {"id": "C2", "shelterId": "A", "item": "blanket", "target": 1, "allocated": 0, "delivered": 0, "urgency": "critical", "version": 1},
            {"id": "BIG", "shelterId": "A", "item": "blanket", "target": 2, "allocated": 0, "delivered": 0, "urgency": "normal", "version": 1},
        ],
        "assignments": [
            {
                "id": "AS1", "bundleId": "B1", "volunteerId": "v1",
                "status": "in_transit", "needsReview": True, "version": 2,
                "stops": [{"requestId": "OLD", "quantity": 2, "delivered": 0}],
            }
        ],
        "inventory": [],
    }
    _recompute_inventory(board)
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1", limits=Limits(old_new_union=2, history_new_union=2))
    assert prop.status == "READY"
    assert [(s.requestId, s.quantity) for s in prop.stops] == [("BIG", 2)]
    assert any("reordered to fit backend limits" in r for r in prop.reasons)


def test_r25_limit_exceeded_distinguishes_from_shortage() -> None:
    snap = _validated(_fx_many(30))
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "LIMIT_EXCEEDED"
    msg = " ".join(prop.reasons + explain_shortage(prop)).lower()
    assert "no capacity" not in msg
    assert "limit" in msg or "bound" in msg


def test_r26_invalid_snapshot_proposal() -> None:
    snap = _validated(load_fixture("fx_transit"), scope="volunteer")
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "INVALID_SNAPSHOT"
    assert prop.stops == ()
    with pytest.raises(NotReady):
        materialize_reallocate_body(prop)


# =============================================================================
# Examples 1 - 7 from docs/PLANNER_CONTRACT.md section 5.4
# =============================================================================


def test_example_1_canonical() -> None:
    test_r01_fx_transit()


def test_example_2_partial_receipt() -> None:
    test_r04_partial_receipt_first()


def test_example_3_shortage() -> None:
    test_r03_shortage()


def test_example_4_own_reservation_subtracted_once() -> None:
    test_r10_and_r11_other_assignment_and_own_old()


def test_example_5_rejected_history() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 0
    board["requests"][0]["delivered"] = 5
    res = validate_snapshot(board, scope="coordinator")
    assert not res.ok
    assert any(e.code == "E_QTY_RANGE" for e in res.errors)


def test_example_6_jackets() -> None:
    test_r18_jacket_mirror()


def test_example_7_removed_destination_changed() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 0
    board["requests"][1]["target"] = 50
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    assert prop.status == "READY"
    assert [r.requestId for r in prop.removed] == ["A-blanket"]

    fresh_board = copy.deepcopy(board)
    fresh_board["requests"][0]["version"] = 4
    fresh_snap = _validated(fresh_board)
    freshness = check_freshness(prop, fresh_snap)
    assert freshness.status == "STALE_SNAPSHOT"
    assert freshness.recomputeRequired is True
    assert any(c.id == "A-blanket" for c in freshness.changes)


# =============================================================================
# F01 - F09: Freshness and body materialisation
# =============================================================================


def test_f01_materialize_exact_keys() -> None:
    snap = _validated(load_fixture("fx_transit"))
    prop = propose_redistribution(snap, "AS1")
    body = materialize_reallocate_body(prop)
    assert set(body.keys()) == {"expectedVersion", "stops"}
    assert body["expectedVersion"] == 3
    for stop in body["stops"]:
        assert set(stop.keys()) == {"requestId", "quantity", "expectedRequestVersion"}


def test_f02_materialize_raises_not_ready() -> None:
    board = load_fixture("fx_transit")
    board["requests"][0]["target"] = 0
    prop = propose_redistribution(_validated(board), "AS1")
    assert prop.status == "INSUFFICIENT_CAPACITY"
    with pytest.raises(NotReady):
        materialize_reallocate_body(prop)

    prop_lim = propose_redistribution(_validated(_fx_many(30)), "AS1")
    assert prop_lim.status == "LIMIT_EXCEEDED"
    with pytest.raises(NotReady):
        materialize_reallocate_body(prop_lim)


def test_f03_fresh_identical() -> None:
    snap = _validated(load_fixture("fx_transit"))
    prop = propose_redistribution(snap, "AS1")
    res = check_freshness(prop, snap)
    assert res.status == "FRESH"
    assert res.recomputeRequired is False
    assert res.changes == ()


def test_f04_assignment_version_changed() -> None:
    board = load_fixture("fx_transit")
    prop = propose_redistribution(_validated(board), "AS1")
    board["assignments"][0]["version"] = 4
    res = check_freshness(prop, _validated(board))
    assert res.status == "STALE_SNAPSHOT"
    assert res.recomputeRequired is True


def test_f05_new_destination_version_changed() -> None:
    board = load_fixture("fx_transit")
    prop = propose_redistribution(_validated(board), "AS1")
    board["requests"][1]["version"] = 2
    res = check_freshness(prop, _validated(board))
    assert res.status == "STALE_SNAPSHOT"
    assert res.recomputeRequired is True


def test_f06_removed_old_destination_version_changed() -> None:
    test_example_7_removed_destination_changed()


def test_f07_unrelated_considered_request_advisory() -> None:
    board = load_fixture("fx_transit")
    board["requests"].append(
        {"id": "C-blanket", "shelterId": "B", "item": "blanket", "target": 10, "allocated": 0, "delivered": 0, "urgency": "normal", "version": 1}
    )
    prop = propose_redistribution(_validated(board), "AS1")
    assert prop.status == "READY"
    assert all(s.requestId != "C-blanket" for s in prop.stops)
    board["requests"][2]["version"] = 2
    res = check_freshness(prop, _validated(board))
    assert res.status == "FRESH"
    assert res.recomputeRequired is False
    assert any(c.id == "C-blanket" for c in res.advisory)


def test_f08_fresh_snapshot_volunteer_scope_invalid() -> None:
    snap = _validated(load_fixture("fx_transit"))
    prop = propose_redistribution(snap, "AS1")
    vol_snap = _validated(load_fixture("fx_transit"), scope="volunteer")
    res = check_freshness(prop, vol_snap)
    assert res.status == "INVALID_SNAPSHOT"
    assert res.recomputeRequired is True


def test_f09_no_literal_expected_versions() -> None:
    for py_file in sorted(ALGO_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg in (
                "expectedVersion",
                "expectedBundleVersion",
                "expectedRequestVersion",
            ):
                assert not isinstance(node.value, ast.Constant), (
                    f"Literal version in {py_file.name}:{node.lineno}"
                )


# =============================================================================
# PR01 - PR05: Property and oracle tests
# =============================================================================


def test_pr01_seeded_properties() -> None:
    rng = random.Random(1)
    for trial in range(1000):
        n_req = rng.randint(1, 5)
        L = rng.randint(1, 20)
        delivered = rng.randint(0, 5)
        reqs = []
        for i in range(n_req):
            own = L if i == 0 else 0
            deliv_i = delivered if i == 0 else 0
            other_i = rng.randint(0, 5)
            min_target = deliv_i
            target_i = rng.randint(min_target, min_target + 15)
            reqs.append(
                {
                    "id": f"R{i}",
                    "shelterId": "A",
                    "item": "blanket",
                    "target": target_i,
                    "allocated": own + other_i,
                    "delivered": deliv_i,
                    "urgency": rng.choice(["normal", "high", "critical"]),
                    "version": rng.randint(1, 5),
                }
            )
        board = {
            "places": [
                {"id": "C1", "name": "Campus", "role": "collection"},
                {"id": "A", "name": "Shelter A", "role": "shelter"},
            ],
            "bundles": [
                {
                    "id": "B1", "pointId": "C1", "item": "blanket",
                    "quantity": L + delivered, "status": "in_transit", "version": 2,
                }
            ],
            "requests": reqs,
            "assignments": [
                {
                    "id": "AS1", "bundleId": "B1", "volunteerId": "v1",
                    "status": "in_transit", "needsReview": True, "version": 2,
                    "stops": [{"requestId": "R0", "quantity": L + delivered, "delivered": delivered}],
                }
            ],
            "inventory": [],
        }
        # Add dummy other assignments to satisfy coordinator global-total checks
        for i, r in enumerate(reqs):
            other_i = r["allocated"] - (L if i == 0 else 0)
            if other_i > 0:
                bid = f"BX{i}"
                board["bundles"].append(
                    {"id": bid, "pointId": "C1", "item": "blanket", "quantity": other_i, "status": "reserved", "version": 1}
                )
                board["assignments"].append(
                    {
                        "id": f"AX{i}", "bundleId": bid, "volunteerId": "v2",
                        "status": "reserved", "needsReview": True, "version": 1,
                        "stops": [{"requestId": r["id"], "quantity": other_i, "delivered": 0}],
                    }
                )
        _recompute_inventory(board)
        before = copy.deepcopy(board)
        snap = _validated(board)
        prop = propose_redistribution(snap, "AS1")
        assert board == before
        assert sum(s.quantity for s in prop.stops) + prop.shortage == L
        for s in prop.stops:
            assert type(s.quantity) is int
            assert 1 <= s.quantity <= s.capacity
        assert prop.status in ("READY", "INSUFFICIENT_CAPACITY", "LIMIT_EXCEEDED")
        if prop.status == "READY":
            assert prop.shortage == 0


def test_pr02_exhaustive_product_oracle() -> None:
    """Independent oracle using itertools.product without calling planner internals."""
    rng = random.Random(7)
    for _ in range(500):
        n_req = rng.randint(1, 4)
        L = rng.randint(1, 10)
        caps = [rng.randint(0, 5) for _ in range(n_req)]
        exists_solution = any(
            sum(combo) == L for combo in itertools.product(*(range(c + 1) for c in caps))
        )

        # Build matching board (R0 owns L, others own 0)
        reqs = []
        for i, cap in enumerate(caps):
            own = L if i == 0 else 0
            reqs.append(
                {
                    "id": f"R{i}",
                    "shelterId": "A",
                    "item": "blanket",
                    "target": cap,
                    "allocated": own,
                    "delivered": 0,
                    "urgency": rng.choice(["normal", "high", "critical"]),
                    "version": 1,
                }
            )
        board = {
            "places": [
                {"id": "C1", "name": "Campus", "role": "collection"},
                {"id": "A", "name": "Shelter A", "role": "shelter"},
            ],
            "bundles": [{"id": "B1", "pointId": "C1", "item": "blanket", "quantity": L, "status": "in_transit", "version": 1}],
            "requests": reqs,
            "assignments": [
                {
                    "id": "AS1", "bundleId": "B1", "volunteerId": "v1",
                    "status": "in_transit", "needsReview": True, "version": 1,
                    "stops": [{"requestId": "R0", "quantity": L, "delivered": 0}],
                }
            ],
            "inventory": [],
        }
        _recompute_inventory(board)
        prop = propose_redistribution(_validated(board), "AS1")
        assert (prop.status == "READY") == exists_solution
        if exists_solution:
            alloc = {s.requestId: s.quantity for s in prop.stops}
            assert sum(alloc.values()) == L
            for i, cap in enumerate(caps):
                assert 0 <= alloc.get(f"R{i}", 0) <= cap


def test_pr03_corrupt_never_ready() -> None:
    board = load_fixture("fx_transit")
    board["assignments"][0]["stops"][0]["quantity"] = 40
    res = validate_snapshot(board, scope="coordinator")
    assert not res.ok


def test_pr04_independent_ledger_apply() -> None:
    board = load_fixture("fx_transit")
    prop = propose_redistribution(_validated(board), "AS1")
    assert prop.status == "READY"
    body = materialize_reallocate_body(prop)

    # Tiny independent ledger apply
    new_map = {s["requestId"]: s["quantity"] for s in body["stops"]}
    old_map = {"A-blanket": 50}
    for r in board["requests"]:
        r["allocated"] = r["allocated"] - old_map.get(r["id"], 0) + new_map.get(r["id"], 0)
        if r["id"] in new_map:
            assert r["allocated"] <= r["target"] - r["delivered"]


def test_pr05_shuffled_input_identical() -> None:
    board = load_fixture("fx_transit")
    baseline = propose_redistribution(_validated(board), "AS1")
    rng = random.Random(123)
    for _ in range(30):
        shuffled = copy.deepcopy(board)
        rng.shuffle(shuffled["places"])
        rng.shuffle(shuffled["bundles"])
        rng.shuffle(shuffled["requests"])
        rng.shuffle(shuffled["assignments"])
        rng.shuffle(shuffled["inventory"])
        assert propose_redistribution(_validated(shuffled), "AS1") == baseline


# =============================================================================
# X01 - X04: Purity and boundaries
# =============================================================================


def test_x01_forbidden_imports() -> None:
    forbidden = {"socket", "http", "urllib", "requests", "boto3", "random", "time", "datetime"}
    for py_file in sorted(ALGO_DIR.glob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name.split(".")[0] not in forbidden, f"{alias.name} in {py_file.name}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                assert node.module.split(".")[0] not in forbidden, f"{node.module} in {py_file.name}"


def test_x02_returns_new_objects_no_mutation() -> None:
    board = load_fixture("fx_transit")
    before = copy.deepcopy(board)
    snap = _validated(board)
    prop = propose_redistribution(snap, "AS1")
    body = materialize_reallocate_body(prop)
    body["stops"].append({"requestId": "FAKE", "quantity": 1, "expectedRequestVersion": 1})
    assert board == before
    assert len(prop.stops) == 2


def test_x04_no_idempotency_key_emitted() -> None:
    snap = _validated(load_fixture("fx_transit"))
    prop = propose_redistribution(snap, "AS1")
    body = materialize_reallocate_body(prop)
    assert "Idempotency-Key" not in body
    assert "idempotencyKey" not in body
