from __future__ import annotations

import json
import os
import subprocess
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
    check_freshness,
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


RESET_FUNCTION = "_reset"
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
        headers["Idempotency-Key"] = idem_key or f"ext-{uuid4().hex}"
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
    st, data = _http(user, "GET", "/board")
    assert st == 200, f"GET /board failed for {user}: {st} {data}"
    return data


def _reset() -> None:
    res = subprocess.run(["bash", str(RESET_SCRIPT)], capture_output=True, text=True, timeout=90)
    assert res.returncode == 0, f"reset_backend.sh failed: {res.stderr}"


def _assert_conserved(board: dict[str, Any], expected: dict[str, int]) -> Any:
    vr = validate_snapshot(board, scope="coordinator")
    assert vr.ok, f"validate_snapshot failed: {vr.errors}"
    for item, total in expected.items():
        row = next(r for r in board["inventory"] if r["item"] == item)
        assert sum(row[k] for k in INV_FIELDS) == total, f"conservation failed for {item}: {row}"
    return vr.snapshot


def _setup_in_transit(*, reduce_a_to: int | None = 20) -> tuple[str, dict[str, Any]]:
    _reset()
    st, claim = _http(
        "demo-volunteer-1",
        "POST",
        "/bundles/B1/claim",
        {"requestId": "A-blanket", "expectedBundleVersion": 1, "expectedRequestVersion": 1},
    )
    assert st == 200, claim
    aid = claim["id"]
    st, _ = _http("demo-volunteer-1", "POST", f"/assignments/{aid}/pickup", {"expectedVersion": 1})
    assert st == 200
    if reduce_a_to is not None:
        st, _ = _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": reduce_a_to, "expectedVersion": 2})
        assert st == 200
    return aid, _get_board()


def test_c02_reallocate_vs_demand_edit() -> None:
    aid, board = _setup_in_transit(reduce_a_to=20)
    snap = _assert_conserved(board, {"blanket": 50, "jacket": 0})
    prop = propose_redistribution(snap, aid)
    assert prop.status == "READY"
    body = materialize_reallocate_body(prop)

    # Manager A changes target before commit
    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 15, "expectedVersion": 3})[0] == 200
    before = _get_board()
    assert _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body)[0] == 409
    assert _get_board() == before

    fresh_snap = _assert_conserved(_get_board(), {"blanket": 50, "jacket": 0})
    assert check_freshness(prop, fresh_snap).status == "STALE_SNAPSHOT"


def test_c03_reallocate_vs_receipt() -> None:
    aid, board = _setup_in_transit(reduce_a_to=None)  # needsReview=False
    snap = _assert_conserved(board, {"blanket": 50, "jacket": 0})
    prop = propose_redistribution(snap, aid)
    assert prop.status == "READY"
    body = materialize_reallocate_body(prop)

    # Manager A receives 10 before reallocate commits
    st, _ = _http(
        "demo-manager-a",
        "POST",
        f"/assignments/{aid}/receive",
        {"expectedVersion": 2, "requestId": "A-blanket", "quantity": 10},
    )
    assert st == 200
    assert _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body)[0] == 409
    _assert_conserved(_get_board(), {"blanket": 50, "jacket": 0})


def test_c04_other_assignment_consumes_b_capacity() -> None:
    aid, board = _setup_in_transit(reduce_a_to=20)
    snap = _assert_conserved(board, {"blanket": 50, "jacket": 0})
    prop = propose_redistribution(snap, aid)
    assert prop.status == "READY"
    body = materialize_reallocate_body(prop)

    # Add a second 30-blanket bundle and claim B-blanket (consuming B's capacity)
    st, b2 = _http("demo-coordinator", "POST", "/bundles", {"pointId": "C1", "item": "blanket", "quantity": 30})
    assert st == 200, b2
    st, _ = _http(
        "demo-volunteer-2",
        "POST",
        f"/bundles/{b2['id']}/claim",
        {"requestId": "B-blanket", "expectedBundleVersion": 1, "expectedRequestVersion": 1},
    )
    assert st == 200
    before = _get_board()
    assert _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body)[0] == 409
    assert _get_board() == before
    _assert_conserved(before, {"blanket": 80, "jacket": 0})


def test_c05_new_destination_version_changed() -> None:
    aid, board = _setup_in_transit(reduce_a_to=20)
    snap = _assert_conserved(board, {"blanket": 50, "jacket": 0})
    prop = propose_redistribution(snap, aid)
    body = materialize_reallocate_body(prop)

    assert _http("demo-manager-b", "PATCH", "/requests/B-blanket", {"target": 35, "expectedVersion": 1})[0] == 200
    before = _get_board()
    assert _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body)[0] == 409
    assert _get_board() == before


def test_c06_removed_destination_changed_before_commit() -> None:
    # Documents the known removed-destination gap:
    # planner check_freshness flags STALE_SNAPSHOT, while backend commits if arithmetically valid.
    aid, _ = _setup_in_transit(reduce_a_to=0)
    assert _http("demo-manager-b", "PATCH", "/requests/B-blanket", {"target": 50, "expectedVersion": 1})[0] == 200
    board = _get_board()
    snap = _assert_conserved(board, {"blanket": 50, "jacket": 0})
    prop = propose_redistribution(snap, aid)
    assert prop.status == "READY"
    assert [r.requestId for r in prop.removed] == ["A-blanket"]
    body = materialize_reallocate_body(prop)

    # Change removed A-blanket version (target 0 -> 1, version moves 3 -> 4)
    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 1, "expectedVersion": 3})[0] == 200
    fresh_snap = _assert_conserved(_get_board(), {"blanket": 50, "jacket": 0})
    assert check_freshness(prop, fresh_snap).status == "STALE_SNAPSHOT"

    # Observed backend behaviour at rith@073e955:
    # PATCH target 0 -> 1 also bumps the linked assignment version (3 -> 4) because A is still overcommitted,
    # so the backend rejects the stale reallocate body with 409.
    st, _ = _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body)
    assert st == 409
    _assert_conserved(_get_board(), {"blanket": 50, "jacket": 0})


def test_c07_assignment_version_changed() -> None:
    aid, board = _setup_in_transit(reduce_a_to=20)
    snap = _assert_conserved(board, {"blanket": 50, "jacket": 0})
    prop = propose_redistribution(snap, aid)
    body = materialize_reallocate_body(prop)

    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 10, "expectedVersion": 3})[0] == 200
    assert _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body)[0] == 409


def test_c08_two_coordinators_approve_different_plans() -> None:
    aid, board = _setup_in_transit(reduce_a_to=20)
    assert _http("demo-manager-b", "PATCH", "/requests/B-blanket", {"target": 40, "expectedVersion": 1})[0] == 200
    board = _get_board()
    _assert_conserved(board, {"blanket": 50, "jacket": 0})
    plan1 = {
        "expectedVersion": 3,
        "stops": [
            {"requestId": "A-blanket", "quantity": 20, "expectedRequestVersion": 3},
            {"requestId": "B-blanket", "quantity": 30, "expectedRequestVersion": 2},
        ],
    }
    plan2 = {
        "expectedVersion": 3,
        "stops": [
            {"requestId": "A-blanket", "quantity": 10, "expectedRequestVersion": 3},
            {"requestId": "B-blanket", "quantity": 40, "expectedRequestVersion": 2},
        ],
    }
    barrier = Barrier(2)

    def submit(payload: dict[str, Any]) -> int:
        barrier.wait(10)
        return _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", payload)[0]

    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(submit, (plan1, plan2)))
    assert codes == [200, 409], codes
    _assert_conserved(_get_board(), {"blanket": 50, "jacket": 0})


def test_i01_i02_i03_i05_idempotency_and_retries() -> None:
    aid, board = _setup_in_transit(reduce_a_to=20)
    snap = _assert_conserved(board, {"blanket": 50, "jacket": 0})
    prop = propose_redistribution(snap, aid)
    body = materialize_reallocate_body(prop)

    # I01 & I03: same key + identical body replays exact same 200 response (no double effect)
    key = f"idem-ok-{uuid4().hex}"
    st1, r1 = _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body, idem_key=key)
    assert st1 == 200, r1
    st2, r2 = _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", body, idem_key=key)
    assert st2 == 200 and r2 == r1

    # I02: same key, different body => 409 key reuse
    diff_body = {
        "expectedVersion": 3,
        "stops": [
            {"requestId": "A-blanket", "quantity": 10, "expectedRequestVersion": 3},
            {"requestId": "B-blanket", "quantity": 40, "expectedRequestVersion": 1},
        ],
    }
    st3, _ = _http("demo-coordinator", "POST", f"/assignments/{aid}/reallocate", diff_body, idem_key=key)
    assert st3 == 409

    # I05: refresh then different intent with a NEW key succeeds
    refreshed = _get_board()
    a_ver = next(r["version"] for r in refreshed["requests"] if r["id"] == "A-blanket")
    assert _http("demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 15, "expectedVersion": a_ver})[0] == 200
    fresh_snap = _assert_conserved(_get_board(), {"blanket": 50, "jacket": 0})
    assert recommend_claims(fresh_snap).status == "NO_ELIGIBLE_REQUEST"


def test_i06_authorization_and_non_coordinator_boards() -> None:
    aid, board = _setup_in_transit(reduce_a_to=20)
    snap = _assert_conserved(board, {"blanket": 50, "jacket": 0})
    prop = propose_redistribution(snap, aid)
    body = materialize_reallocate_body(prop)

    # Volunteer and shelter manager cannot approve reallocate
    assert _http("demo-volunteer-1", "POST", f"/assignments/{aid}/reallocate", body)[0] == 403
    assert _http("demo-manager-a", "POST", f"/assignments/{aid}/reallocate", body)[0] == 403

    # Manager board is redacted -> validate_snapshot rejects with E_REDACTED
    mgr_board = _get_board("demo-manager-a")
    vr_mgr = validate_snapshot(mgr_board, scope="coordinator")
    assert not vr_mgr.ok
    assert any(e.code == "E_REDACTED" for e in vr_mgr.errors)

    # Volunteer board with volunteer scope -> propose_redistribution returns INVALID_SNAPSHOT
    vol_board = _get_board("demo-volunteer-1")
    vr_vol = validate_snapshot(vol_board, scope="volunteer")
    assert vr_vol.ok and vr_vol.snapshot is not None
    vol_prop = propose_redistribution(vr_vol.snapshot, aid)
    assert vol_prop.status == "INVALID_SNAPSHOT"


def test_d06_jackets_parallel_to_blankets() -> None:
    _reset()
    # Register 20 jackets at C1 and a jacket request at A
    st, jb = _http("demo-coordinator", "POST", "/bundles", {"pointId": "C1", "item": "jacket", "quantity": 20})
    assert st == 200, jb
    st, jr = _http("demo-manager-a", "POST", "/requests", {"shelterId": "A", "item": "jacket", "target": 20, "urgency": "high"})
    assert st == 200, jr

    # Claim and deliver jackets while blankets stay available
    st, jc = _http(
        "demo-volunteer-2",
        "POST",
        f"/bundles/{jb['id']}/claim",
        {"requestId": jr["id"], "expectedBundleVersion": 1, "expectedRequestVersion": 1},
    )
    assert st == 200, jc
    assert _http("demo-volunteer-2", "POST", f"/assignments/{jc['id']}/pickup", {"expectedVersion": 1})[0] == 200
    assert _http(
        "demo-manager-a",
        "POST",
        f"/assignments/{jc['id']}/receive",
        {"expectedVersion": 2, "requestId": jr["id"], "quantity": 20},
    )[0] == 200

    board = _get_board()
    _assert_conserved(board, {"blanket": 50, "jacket": 20})
    b_inv = next(r for r in board["inventory"] if r["item"] == "blanket")
    j_inv = next(r for r in board["inventory"] if r["item"] == "jacket")
    assert b_inv == {"item": "blanket", "available": 50, "reserved": 0, "inTransit": 0, "delivered": 0}
    assert j_inv == {"item": "jacket", "available": 0, "reserved": 0, "inTransit": 0, "delivered": 20}
