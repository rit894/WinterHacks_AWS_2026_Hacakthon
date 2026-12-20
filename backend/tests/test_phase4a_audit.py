from __future__ import annotations

import copy
import json
import random
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from backend.algorithms import (
    CapturedVersions,
    RedistributionProposal,
    check_freshness,
    propose_redistribution,
    validate_snapshot,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


def _valid_board() -> dict[str, Any]:
    return {
        "places": [
            {"id": "C1", "name": "Campus", "role": "collection"},
            {"id": "A", "name": "Shelter A", "role": "shelter"},
            {"id": "B", "name": "Shelter B", "role": "shelter"},
        ],
        "bundles": [
            {"id": "B1", "pointId": "C1", "item": "blanket", "quantity": 50, "status": "in_transit", "version": 3},
        ],
        "requests": [
            {"id": "A-blanket", "shelterId": "A", "item": "blanket", "target": 20, "allocated": 50, "delivered": 0, "urgency": "high", "version": 3},
            {"id": "B-blanket", "shelterId": "B", "item": "blanket", "target": 30, "allocated": 0, "delivered": 0, "urgency": "normal", "version": 1},
        ],
        "assignments": [
            {
                "id": "AS1",
                "bundleId": "B1",
                "volunteerId": "v1",
                "status": "in_transit",
                "needsReview": True,
                "version": 3,
                "stops": [{"requestId": "A-blanket", "quantity": 50, "delivered": 0}],
            }
        ],
        "inventory": [
            {"item": "blanket", "available": 0, "reserved": 0, "inTransit": 50, "delivered": 0},
            {"item": "jacket", "available": 0, "reserved": 0, "inTransit": 0, "delivered": 0},
        ],
    }


def _run_cli(*args: str, stdin_data: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "backend.algorithms.cli", *args],
        cwd=REPO_ROOT,
        input=stdin_data,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _valid_proposal_dict() -> dict[str, Any]:
    return {
        "assignmentId": "AS1",
        "captured": {
            "assignment": ["AS1", 3],
            "bundle": ["B1", 3],
            "requests": [["A-blanket", 3], ["B-blanket", 1]],
            "involvedRequests": ["A-blanket", "B-blanket"],
        },
        "inputFingerprint": "abc",
        "intentFingerprint": "def",
        "load": 50,
        "noop": False,
        "reasons": [],
        "removed": [],
        "shortage": 0,
        "status": "READY",
        "stops": [],
        "unplaced": 0,
    }


# =============================================================================
# P0-1: Freshness rejects incomplete / malformed captured-version metadata
# =============================================================================


def test_p01_empty_captured_rejected_library() -> None:
    snap = validate_snapshot(_valid_board(), scope="coordinator").snapshot
    assert snap is not None
    bad_prop = RedistributionProposal(
        status="READY",
        assignmentId="AS1",
        load=50,
        shortage=0,
        stops=(),
        removed=(),
        unplaced=0,
        reasons=(),
        noop=False,
        captured=CapturedVersions(assignment=None, bundle=None, requests=(), involvedRequests=()),
        inputFingerprint="",
        intentFingerprint=None,
    )
    res = check_freshness(bad_prop, snap)
    assert res.status == "INVALID_PROPOSAL"
    assert res.recomputeRequired is True
    assert len(res.changes) > 0


@pytest.mark.parametrize("mutator", [
    lambda p: p.update({"captured": {}}),
    lambda p: p["captured"].update({"assignment": ["AS1", True]}),
    lambda p: p["captured"].update({"assignment": ["AS1", 0]}),
    lambda p: p["captured"].update({"assignment": ["AS1", 1.0]}),
    lambda p: p["captured"].update({"assignment": ["AS1", "1"]}),
    lambda p: p["captured"].update({"bundle": None}),
    lambda p: p["captured"].update({"requests": []}),
    lambda p: p["captured"].update({"requests": [["A-blanket", 3], ["A-blanket", 3]]}),
    lambda p: p["captured"].update({"requests": [["A-blanket"]]}),
    lambda p: p["captured"].update({"requests": [["A-blanket", True]]}),
    lambda p: p["captured"].update({"involvedRequests": []}),
    lambda p: p["captured"].update({"involvedRequests": ["A-blanket", "A-blanket"]}),
    lambda p: p["captured"].update({"involvedRequests": ["NOT-IN-REQS"]}),
    lambda p: p.update({"assignmentId": "OTHER"}),
    lambda p: p.update({"assignmentId": ""}),
])
def test_p01_cli_rejects_malformed_proposal(tmp_path: Path, mutator: Any) -> None:
    board = _valid_board()
    prop = _valid_proposal_dict()
    mutator(prop)
    board_path = tmp_path / "board.json"
    prop_path = tmp_path / "prop.json"
    board_path.write_text(json.dumps(board), encoding="utf-8")
    prop_path.write_text(json.dumps(prop), encoding="utf-8")

    res = _run_cli("freshness", "--proposal", str(prop_path), "--board", str(board_path))
    assert res.returncode == 1
    assert "Traceback" not in res.stderr
    err = json.loads(res.stderr)
    assert err["status"] == "INVALID_PROPOSAL"


# =============================================================================
# P0-2: E_UNREVIEWED_EXCESS only applies when stop has outstanding > 0
# =============================================================================


def test_p02_fully_delivered_stop_no_needs_review_accepted() -> None:
    # A-blanket: target=20, delivered=10, allocated=30 (overcommitted by AS2).
    # AS1 has a fully delivered stop for A-blanket (10/10, outstanding=0) and needsReview=False.
    # AS2 has an outstanding stop for A-blanket (30/30, outstanding=30) and needsReview=True.
    board = {
        "places": [
            {"id": "C1", "name": "Campus", "role": "collection"},
            {"id": "A", "name": "Shelter A", "role": "shelter"},
            {"id": "B", "name": "Shelter B", "role": "shelter"},
        ],
        "bundles": [
            {"id": "B1", "pointId": "C1", "item": "blanket", "quantity": 30, "status": "in_transit", "version": 3},
            {"id": "B2", "pointId": "C1", "item": "blanket", "quantity": 30, "status": "in_transit", "version": 2},
        ],
        "requests": [
            {"id": "A-blanket", "shelterId": "A", "item": "blanket", "target": 20, "allocated": 30, "delivered": 10, "urgency": "high", "version": 4},
            {"id": "B-blanket", "shelterId": "B", "item": "blanket", "target": 20, "allocated": 20, "delivered": 0, "urgency": "normal", "version": 2},
        ],
        "assignments": [
            {
                "id": "AS1",
                "bundleId": "B1",
                "volunteerId": "v1",
                "status": "in_transit",
                "needsReview": False,  # A-blanket stop is fully delivered (0 outstanding)
                "version": 3,
                "stops": [
                    {"requestId": "A-blanket", "quantity": 10, "delivered": 10},
                    {"requestId": "B-blanket", "quantity": 20, "delivered": 0},
                ],
            },
            {
                "id": "AS2",
                "bundleId": "B2",
                "volunteerId": "v2",
                "status": "in_transit",
                "needsReview": True,  # A-blanket stop has 30 outstanding
                "version": 2,
                "stops": [
                    {"requestId": "A-blanket", "quantity": 30, "delivered": 0},
                ],
            },
        ],
        "inventory": [
            {"item": "blanket", "available": 0, "reserved": 0, "inTransit": 50, "delivered": 10},
            {"item": "jacket", "available": 0, "reserved": 0, "inTransit": 0, "delivered": 0},
        ],
    }
    res = validate_snapshot(board, scope="coordinator")
    assert res.ok, f"Expected accepted, got: {res.errors}"


def test_p02_outstanding_stop_without_needs_review_rejected() -> None:
    board = _valid_board()
    board["assignments"][0]["needsReview"] = False
    res = validate_snapshot(board, scope="coordinator")
    assert not res.ok
    assert any(e.code == "E_UNREVIEWED_EXCESS" for e in res.errors)


# =============================================================================
# P1-3: Inventory requires exactly one row per supported item (blanket, jacket)
# =============================================================================


def test_p13_missing_inventory_row_rejected() -> None:
    board = _valid_board()
    board["inventory"] = [r for r in board["inventory"] if r["item"] != "jacket"]
    res = validate_snapshot(board, scope="coordinator")
    assert not res.ok
    assert res.retryable is False
    assert any(e.code == "E_INVENTORY_MISSING" for e in res.errors)


def test_p13_duplicate_inventory_row_rejected() -> None:
    board = _valid_board()
    board["inventory"].append(copy.deepcopy(board["inventory"][0]))
    res = validate_snapshot(board, scope="coordinator")
    assert not res.ok
    assert res.retryable is False
    assert any(e.code == "E_INVENTORY_DUP" for e in res.errors)


def test_p13_unknown_inventory_item_rejected() -> None:
    board = _valid_board()
    board["inventory"].append({"item": "scarf", "available": 0, "reserved": 0, "inTransit": 0, "delivered": 0})
    res = validate_snapshot(board, scope="coordinator")
    assert not res.ok
    assert any(e.code == "E_ENUM" for e in res.errors)


def test_p13_both_items_valid_accepted() -> None:
    res = validate_snapshot(_valid_board(), scope="coordinator")
    assert res.ok


# =============================================================================
# P1-4: Type checks before enum membership + seeded fuzz test
# =============================================================================


@pytest.mark.parametrize("bad_val", [None, True, 1, 1.5, "x", [], {}, [1], {"a": 1}])
def test_p14_unhashable_enum_fields_never_raise(bad_val: Any) -> None:
    targets = [
        lambda b, v: b["places"][0].__setitem__("role", v),
        lambda b, v: b["bundles"][0].__setitem__("item", v),
        lambda b, v: b["bundles"][0].__setitem__("status", v),
        lambda b, v: b["requests"][0].__setitem__("item", v),
        lambda b, v: b["requests"][0].__setitem__("urgency", v),
        lambda b, v: b["assignments"][0].__setitem__("status", v),
        lambda b, v: b["inventory"][0].__setitem__("item", v),
    ]
    for fn in targets:
        board = _valid_board()
        fn(board, bad_val)
        res = validate_snapshot(board, scope="coordinator")
        assert isinstance(res.ok, bool)
        if not res.ok:
            assert len(res.errors) > 0


def test_p14_seeded_fuzz_validate_snapshot_and_cli_subset(tmp_path: Path) -> None:
    rng = random.Random(2026)
    bad_values: list[Any] = [None, True, 1, 1.5, "x", [], {}, [1], {"a": 1}]
    base = _valid_board()
    fuzz_cases: list[dict[str, Any]] = []

    for section in ("places", "bundles", "requests", "assignments", "inventory"):
        for key in list(base[section][0].keys()):
            val = rng.choice(bad_values)
            b = copy.deepcopy(base)
            b[section][0][key] = val
            res = validate_snapshot(b, scope="coordinator")
            assert isinstance(res.ok, bool)
            if not res.ok:
                assert all(e.code and e.path for e in res.errors)
            fuzz_cases.append(b)

    # Run CLI via subprocess for a representative subset
    for idx in range(0, len(fuzz_cases), max(1, len(fuzz_cases) // 8)):
        p = tmp_path / f"fuzz_{idx}.json"
        p.write_text(json.dumps(fuzz_cases[idx]), encoding="utf-8")
        proc = _run_cli("redistribute", "--board", str(p), "--assignment", "AS1")
        assert "Traceback" not in proc.stderr
        assert proc.returncode in (0, 1, 2)
        if proc.returncode == 1:
            err = json.loads(proc.stderr)
            assert "status" in err
        else:
            out = json.loads(proc.stdout)
            assert "status" in out
