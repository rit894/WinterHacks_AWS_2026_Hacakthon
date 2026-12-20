from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from typing import Any
from uuid import uuid4

import pytest

from backend.tests.planner_runtime import _configure_reset, isolated_api  # noqa: F401

from backend.algorithms import (
    NotReady,
    check_freshness,
    explain_shortage,
    materialize_claim_body,
    materialize_reallocate_body,
    propose_redistribution,
    recommend_claims,
    validate_snapshot,
)

API_URL = os.environ.get("PLANNER_API_URL", "").rstrip("/")
REPO_ROOT = Path(__file__).resolve().parents[2]
RESET_SCRIPT = REPO_ROOT.parent / "reset_backend.sh"

ISOLATED = os.environ.get("PLANNER_ISOLATED") == "1"
pytestmark = pytest.mark.skipif(not (ISOLATED or API_URL), reason="Set PLANNER_ISOLATED=1 with backend")


RESET_FUNCTION = "_reset_backend"
INV_FIELDS = ("available", "reserved", "inTransit", "delivered")


def _http(
    user: str,
    method: str,
    path: str,
    body: dict[str, Any] | None = None,
    *,
    idem_key: str | None = None,
) -> tuple[int, dict[str, Any]]:
    headers = {"X-Demo-User": user}
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    if method in ("POST", "PATCH"):
        headers["Idempotency-Key"] = idem_key or f"it-{uuid4().hex}"
    req = urllib.request.Request(f"{API_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {"raw": raw}
        return err.code, payload


def _get_board(user: str = "demo-coordinator") -> dict[str, Any]:
    status, data = _http(user, "GET", "/board")
    assert status == 200, f"GET /board failed: {status} {data}"
    return data


def _reset_backend() -> None:
    assert RESET_SCRIPT.is_file(), f"Missing reset script: {RESET_SCRIPT}"
    res = subprocess.run(["bash", str(RESET_SCRIPT)], capture_output=True, text=True, timeout=90)
    assert res.returncode == 0, f"reset_backend.sh failed: {res.stderr}"


def _run_cli(*args: str, stdin_data: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "backend.algorithms.cli", *args],
        cwd=REPO_ROOT,
        input=stdin_data,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _assert_valid_and_conserved(board: dict[str, Any], expected_totals: dict[str, int], label: str) -> Any:
    vr = validate_snapshot(board, scope="coordinator")
    assert vr.ok, f"[{label}] validate_snapshot failed: {vr.errors}"
    for item, total in expected_totals.items():
        row = next(r for r in board["inventory"] if r["item"] == item)
        s = sum(row[k] for k in INV_FIELDS)
        assert s == total, f"[{label}] conservation failed for {item}: {s} != {total} ({row})"
    return vr.snapshot


def _claim_race(request_id: str, bundle_ver: int, req_ver: int) -> tuple[str, str]:
    barrier = Barrier(2)
    payload = {
        "requestId": request_id,
        "expectedBundleVersion": bundle_ver,
        "expectedRequestVersion": req_ver,
    }

    def attempt(actor: str) -> tuple[str, int, dict[str, Any]]:
        barrier.wait(10)
        code, body = _http(actor, "POST", "/bundles/B1/claim", payload, idem_key=f"race-{actor}-{uuid4().hex}")
        return actor, code, body

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(attempt, ("demo-volunteer-1", "demo-volunteer-2")))
    codes = sorted(r[1] for r in results)
    assert codes == [200, 409], f"Expected [200, 409], got {results}"
    winner_actor, _, winner_body = next(r for r in results if r[1] == 200)
    return winner_actor, winner_body["id"]


def _setup_in_transit_overcommit() -> tuple[str, str, dict[str, Any]]:
    _reset_backend()
    board = _get_board()
    snap = _assert_valid_and_conserved(board, {"blanket": 50, "jacket": 0}, "seeded")
    recs = recommend_claims(snap)
    assert recs.status == "READY"
    claim_body = materialize_claim_body(recs.perBundle[0][1][0])
    winner, aid = _claim_race(
        str(claim_body["requestId"]),
        int(claim_body["expectedBundleVersion"]),
        int(claim_body["expectedRequestVersion"]),
    )
    st, picked = _http(winner, "POST", f"/assignments/{aid}/pickup", {"expectedVersion": 1})
    assert st == 200, picked
    st, reduced = _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 20, "expectedVersion": 2})
    assert st == 200, reduced
    board = _get_board()
    return winner, aid, board


def _run_full_demo_steps() -> list[tuple[str, dict[str, Any]]]:
    """Run the full seeded -> claim -> pickup -> reduce -> reallocate -> receive A -> receive B -> replay flow.
    Returns (label, raw_board) after every step.
    """
    _reset_backend()
    history: list[tuple[str, dict[str, Any]]] = []

    b0 = _get_board()
    history.append(("step0_seeded", b0))
    s0 = _assert_valid_and_conserved(b0, {"blanket": 50, "jacket": 0}, "step0_seeded")
    recs = recommend_claims(s0)
    assert recs.status == "READY"
    claim_body = materialize_claim_body(recs.perBundle[0][1][0])

    winner, aid = _claim_race(
        str(claim_body["requestId"]),
        int(claim_body["expectedBundleVersion"]),
        int(claim_body["expectedRequestVersion"]),
    )
    history.append(("step1_after_claim", _get_board()))

    st, res = _http(winner, "POST", f"/assignments/{aid}/pickup", {"expectedVersion": 1})
    assert st == 200, res
    history.append(("step2_after_pickup", _get_board()))

    st, res = _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 20, "expectedVersion": 2})
    assert st == 200, res
    b3 = _get_board()
    history.append(("step3_after_reduce", b3))
    s3 = _assert_valid_and_conserved(b3, {"blanket": 50, "jacket": 0}, "step3_after_reduce")

    prop = propose_redistribution(s3, aid)
    assert prop.status == "READY"
    assert [(s.requestId, s.quantity) for s in prop.stops] == [("A-blanket", 20), ("B-blanket", 30)]
    realloc_body = materialize_reallocate_body(prop)

    st, res = _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", realloc_body)
    assert st == 200, res
    assert res["needsReview"] is False
    history.append(("step4_after_reallocate", _get_board()))

    st, r_a = _http(
        "demo-manager-a", "POST", f"/assignments/{aid}/receive",
        {"expectedVersion": 4, "requestId": "A-blanket", "quantity": 20},
    )
    assert st == 200, r_a
    history.append(("step5_after_receive_a", _get_board()))

    final_key = f"final-rcpt-{uuid4().hex}"
    final_body = {"expectedVersion": 5, "requestId": "B-blanket", "quantity": 30}
    st, r_b = _http("demo-manager-b", "POST", f"/assignments/{aid}/receive", final_body, idem_key=final_key)
    assert st == 200, r_b
    b6 = _get_board()
    history.append(("step6_after_final_delivery", b6))

    st2, r_b2 = _http("demo-manager-b", "POST", f"/assignments/{aid}/receive", final_body, idem_key=final_key)
    assert st2 == 200 and r_b2 == r_b
    b7 = _get_board()
    history.append(("step7_after_replay", b7))

    return history


# =============================================================================
# Scenario a (C01 / A08c): Two volunteers claim one bundle at once
# =============================================================================


def test_scenario_a_claim_race_and_refresh() -> None:
    _reset_backend()
    board = _get_board()
    snap = _assert_valid_and_conserved(board, {"blanket": 50, "jacket": 0}, "a:seeded")
    recs = recommend_claims(snap)
    assert recs.status == "READY"
    cand = recs.perBundle[0][1][0]
    body = materialize_claim_body(cand)
    assert body == {"requestId": "A-blanket", "expectedBundleVersion": 1, "expectedRequestVersion": 1}

    winner, aid = _claim_race(cand.requestId, cand.expectedBundleVersion, cand.expectedRequestVersion)
    assert winner in ("demo-volunteer-1", "demo-volunteer-2")
    assert aid

    after = _get_board()
    after_snap = _assert_valid_and_conserved(after, {"blanket": 50, "jacket": 0}, "a:after_claim")
    recs_after = recommend_claims(after_snap)
    assert recs_after.status == "NO_ELIGIBLE_REQUEST"
    assert ("B1", "bundle_not_available") in recs_after.skipped


# =============================================================================
# Scenario b (D01-D05): Full demo reduce 50->20, propose A20/B30, approve, deliver, replay
# =============================================================================


def test_scenario_b_full_demo_flow() -> None:
    history = _run_full_demo_steps()
    by_label = dict(history)
    b6 = by_label["step6_after_final_delivery"]
    b7 = by_label["step7_after_replay"]

    assert b6["assignments"] == []
    inv = next(r for r in b6["inventory"] if r["item"] == "blanket")
    assert inv == {"item": "blanket", "available": 0, "reserved": 0, "inTransit": 0, "delivered": 50}
    assert b7 == b6


# =============================================================================
# Scenario c (R04 / R14): Redistribution after partial delivery
# =============================================================================


def test_scenario_c_partial_delivery_then_reallocate() -> None:
    _reset_backend()
    winner, aid = _claim_race("A-blanket", 1, 1)
    assert _http(winner, "POST", f"/assignments/{aid}/pickup", {"expectedVersion": 1})[0] == 200
    assert _http(
        "demo-manager-a", "POST", f"/assignments/{aid}/receive",
        {"expectedVersion": 2, "requestId": "A-blanket", "quantity": 10},
    )[0] == 200
    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 20, "expectedVersion": 3})[0] == 200

    board = _get_board()
    snap = _assert_valid_and_conserved(board, {"blanket": 50, "jacket": 0}, "c:before_realloc")
    prop = propose_redistribution(snap, aid)
    assert prop.status == "READY"
    assert prop.load == 40
    assert [(s.requestId, s.quantity) for s in prop.stops] == [("A-blanket", 10), ("B-blanket", 30)]

    body = materialize_reallocate_body(prop)
    st, res = _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body)
    assert st == 200, res
    stops_by_id = {s["requestId"]: s for s in res["stops"]}
    assert stops_by_id["A-blanket"] == {"requestId": "A-blanket", "quantity": 20, "delivered": 10}
    assert stops_by_id["B-blanket"] == {"requestId": "B-blanket", "quantity": 30, "delivered": 0}
    _assert_valid_and_conserved(_get_board(), {"blanket": 50, "jacket": 0}, "c:after_realloc")


# =============================================================================
# Scenario d (R03): Insufficient capacity -> shortage, no body, backend unchanged
# =============================================================================


def test_scenario_d_insufficient_capacity_no_body_no_change() -> None:
    _reset_backend()
    winner, aid = _claim_race("A-blanket", 1, 1)
    assert _http(winner, "POST", f"/assignments/{aid}/pickup", {"expectedVersion": 1})[0] == 200
    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 0, "expectedVersion": 2})[0] == 200

    before = _get_board()
    snap = _assert_valid_and_conserved(before, {"blanket": 50, "jacket": 0}, "d:before")
    prop = propose_redistribution(snap, aid)
    assert prop.status == "INSUFFICIENT_CAPACITY"
    assert prop.shortage == 20
    assert any("20" in line for line in explain_shortage(prop))
    with pytest.raises(NotReady):
        materialize_reallocate_body(prop)
    assert _get_board() == before


# =============================================================================
# Scenario e: Zero-target demand change
# =============================================================================


def test_scenario_e_zero_target_demand_change() -> None:
    _reset_backend()
    st, res = _http("demo-manager-b", "PATCH", "/requests/B-blanket", {"target": 0, "expectedVersion": 1})
    assert st == 200, res
    board = _get_board()
    snap = _assert_valid_and_conserved(board, {"blanket": 50, "jacket": 0}, "e:zero_target")
    recs = recommend_claims(snap)
    ids = [c.requestId for _, cands in recs.perBundle for c in cands]
    assert "B-blanket" not in ids
    assert "A-blanket" in ids


# =============================================================================
# Scenario f (F04-F06): Stale assignment, request, and removed-destination versions
# =============================================================================


def test_scenario_f_stale_versions_flagged_and_rejected() -> None:
    _, aid, board = _setup_in_transit_overcommit()
    snap = _assert_valid_and_conserved(board, {"blanket": 50, "jacket": 0}, "f:base")
    prop = propose_redistribution(snap, aid)
    assert prop.status == "READY"
    stale_body = materialize_reallocate_body(prop)

    # Change B-blanket version (request version moves 1 -> 2)
    st, _ = _http("demo-manager-b", "PATCH", "/requests/B-blanket", {"target": 35, "expectedVersion": 1})
    assert st == 200
    fresh_board = _get_board()
    fresh_snap = _assert_valid_and_conserved(fresh_board, {"blanket": 50, "jacket": 0}, "f:after_b_change")
    freshness = check_freshness(prop, fresh_snap)
    assert freshness.status == "STALE_SNAPSHOT"
    assert freshness.recomputeRequired is True
    assert any(c.id == "B-blanket" for c in freshness.changes)

    # Backend rejects stale request version with 409
    st_rej, _ = _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", stale_body)
    assert st_rej == 409

    # Assignment version change (reduce A further to 15)
    prop2 = propose_redistribution(fresh_snap, aid)
    assert prop2.status == "READY"
    stale_body2 = materialize_reallocate_body(prop2)
    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 15, "expectedVersion": 3})[0] == 200
    fresh_board2 = _get_board()
    fresh_snap2 = _assert_valid_and_conserved(fresh_board2, {"blanket": 50, "jacket": 0}, "f:after_a_change")
    freshness2 = check_freshness(prop2, fresh_snap2)
    assert freshness2.status == "STALE_SNAPSHOT"
    assert any(c.entity == "assignment" for c in freshness2.changes)
    assert _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", stale_body2)[0] == 409

    # Removed old destination version change (F06): A target 0, B target 50 => A removed
    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 0, "expectedVersion": 4})[0] == 200
    assert _http("demo-manager-b", "PATCH", "/requests/B-blanket", {"target": 50, "expectedVersion": 2})[0] == 200
    rem_board = _get_board()
    rem_snap = _assert_valid_and_conserved(rem_board, {"blanket": 50, "jacket": 0}, "f:removed_base")
    prop_rem = propose_redistribution(rem_snap, aid)
    assert prop_rem.status == "READY"
    assert [r.requestId for r in prop_rem.removed] == ["A-blanket"]

    # Move removed A-blanket's version via PATCH target=1
    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 1, "expectedVersion": 5})[0] == 200
    rem_fresh_snap = _assert_valid_and_conserved(_get_board(), {"blanket": 50, "jacket": 0}, "f:removed_after")
    freshness_rem = check_freshness(prop_rem, rem_fresh_snap)
    assert freshness_rem.status == "STALE_SNAPSHOT"
    assert freshness_rem.recomputeRequired is True
    assert any(c.id == "A-blanket" for c in freshness_rem.changes)


# =============================================================================
# Scenario g: Concurrent demand change during approval
# =============================================================================


def test_scenario_g_concurrent_demand_change_during_approval() -> None:
    _, aid, board = _setup_in_transit_overcommit()
    snap = _assert_valid_and_conserved(board, {"blanket": 50, "jacket": 0}, "g:base")
    prop = propose_redistribution(snap, aid)
    body = materialize_reallocate_body(prop)

    barrier = Barrier(2)

    def approve() -> int:
        barrier.wait(10)
        return _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body)[0]

    def change_need() -> int:
        barrier.wait(10)
        return _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 10, "expectedVersion": 3})[0]

    with ThreadPoolExecutor(2) as pool:
        f1 = pool.submit(approve)
        f2 = pool.submit(change_need)
        c_approve, c_change = f1.result(), f2.result()

    assert 200 in (c_approve, c_change)
    assert sorted((c_approve, c_change)) in ([200, 409], [200, 200])
    _assert_valid_and_conserved(_get_board(), {"blanket": 50, "jacket": 0}, "g:after")


# =============================================================================
# Scenario h (R18 / A06): Blanket / jacket isolation
# =============================================================================


def test_scenario_h_blanket_jacket_isolation() -> None:
    _reset_backend()
    st, jb = _http("demo-coordinator", "POST", "/bundles", {"pointId": "C1", "item": "jacket", "quantity": 10})
    assert st == 200, jb
    st, jr = _http("demo-manager-a", "POST", "/requests", {"shelterId": "A", "item": "jacket", "target": 10, "urgency": "critical"})
    assert st == 200, jr

    board = _get_board()
    snap = _assert_valid_and_conserved(board, {"blanket": 50, "jacket": 10}, "h:both_items")
    recs = recommend_claims(snap)
    assert recs.status == "READY"
    for bundle_id, cands in recs.perBundle:
        bundle_item = next(b["item"] for b in board["bundles"] if b["id"] == bundle_id)
        for c in cands:
            req_item = next(r["item"] for r in board["requests"] if r["id"] == c.requestId)
            assert req_item == bundle_item


# =============================================================================
# Scenario i (D01-D05): Inventory conservation after every step
# =============================================================================


def test_scenario_i_inventory_conservation_every_step() -> None:
    history = _run_full_demo_steps()
    for label, board in history:
        for item, expected_total in (("blanket", 50), ("jacket", 0)):
            row = next(r for r in board["inventory"] if r["item"] == item)
            total = sum(row[k] for k in INV_FIELDS)
            assert total == expected_total, f"[{label}] {item}: {total} != {expected_total}"


# =============================================================================
# Scenario j (X03): Planner run (library + CLI) changes nothing on raw GET /board
# =============================================================================


def test_scenario_j_planner_and_cli_never_mutate_board(tmp_path: Path) -> None:
    # Point 1: right after seeding
    _reset_backend()
    raw_before_1 = _get_board()
    snap_1 = _assert_valid_and_conserved(raw_before_1, {"blanket": 50, "jacket": 0}, "j:seeded")
    assert recommend_claims(snap_1).status == "READY"
    cli_claims = _run_cli("recommend-claims", "--board", "-", stdin_data=json.dumps(raw_before_1))
    assert cli_claims.returncode == 0, cli_claims.stderr
    assert _get_board() == raw_before_1

    # Point 2: while assignment is in_transit with needsReview=True
    _, aid, raw_before_2 = _setup_in_transit_overcommit()
    snap_2 = _assert_valid_and_conserved(raw_before_2, {"blanket": 50, "jacket": 0}, "j:in_transit")
    prop = propose_redistribution(snap_2, aid)
    assert prop.status == "READY"
    assert check_freshness(prop, snap_2).status == "FRESH"
    assert recommend_claims(snap_2).status == "NO_ELIGIBLE_REQUEST"

    board_file = tmp_path / "board.json"
    board_file.write_text(json.dumps(raw_before_2), encoding="utf-8")
    cli_red = _run_cli("redistribute", "--board", str(board_file), "--assignment", aid)
    assert cli_red.returncode == 0, cli_red.stderr
    prop_file = tmp_path / "proposal.json"
    prop_file.write_text(cli_red.stdout, encoding="utf-8")
    cli_fresh = _run_cli("freshness", "--proposal", str(prop_file), "--board", str(board_file))
    assert cli_fresh.returncode == 0, cli_fresh.stderr

    assert _get_board() == raw_before_2


# =============================================================================
# Scenario k (V17-V20, D01-D05): validate_snapshot ok=True after every step
# =============================================================================


def test_scenario_k_validate_snapshot_every_step() -> None:
    history = _run_full_demo_steps()
    results = []
    for label, board in history:
        vr = validate_snapshot(board, scope="coordinator")
        results.append((label, vr.ok))
        assert vr.ok, f"[{label}] validate_snapshot failed: {vr.errors}"
    assert dict(results)["step6_after_final_delivery"] is True
    assert dict(results)["step7_after_replay"] is True
    print("STEP_VALIDATION=" + json.dumps(results))
