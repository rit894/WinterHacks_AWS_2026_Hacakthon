"""End-to-end local demo transcript with the WarmRoute planner in the loop.

Stdlib only. Calls the local HTTP backend directly (demo script, NOT planner code).
"""
from __future__ import annotations

import argparse
import json
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any
from uuid import uuid4

from backend.algorithms import (
    materialize_claim_body,
    materialize_reallocate_body,
    propose_redistribution,
    recommend_claims,
    validate_snapshot,
)

INV_FIELDS = ("available", "reserved", "inTransit", "delivered")


def _http(
    base_url: str,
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
        headers["Idempotency-Key"] = idem_key or f"demo-{uuid4().hex}"
    req = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        return err.code, json.loads(raw) if raw else {}


def _show_inventory(label: str, board: dict[str, Any]) -> None:
    vr = validate_snapshot(board, scope="coordinator")
    assert vr.ok, f"[{label}] validate_snapshot failed: {vr.errors}"
    row = next(r for r in board["inventory"] if r["item"] == "blanket")
    vals = [row[k] for k in INV_FIELDS]
    assert sum(vals) == 50, f"[{label}] conservation failed: {row}"
    print(f"  {label:<28} avail={vals[0]:>2} res={vals[1]:>2} transit={vals[2]:>2} deliv={vals[3]:>2}  [valid=True]")


def run(base_url: str) -> None:
    base_url = base_url.rstrip("/")
    print("WarmRoute | 50 blankets | Local HTTP + Planner in the Loop")

    # 1. Seeded board
    st, board = _http(base_url, "demo-coordinator", "GET", "/board")
    assert st == 200
    _show_inventory("1. Seeded", board)
    snap = validate_snapshot(board, scope="coordinator").snapshot
    assert snap is not None
    recs = recommend_claims(snap)
    assert recs.status == "READY"
    cand = recs.perBundle[0][1][0]
    claim_body = materialize_claim_body(cand)
    print(f"  Planner claim recommendation: B1 -> {cand.requestId} (qty={cand.quantity}, slack={cand.slack})")

    # 2. Two volunteers race to claim B1
    barrier = Barrier(2)

    def race(actor: str) -> tuple[str, int, dict[str, Any]]:
        barrier.wait(10)
        code, body = _http(base_url, actor, "POST", "/bundles/B1/claim", claim_body, idem_key=f"demo-claim-{actor}")
        return actor, code, body

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(race, ("demo-volunteer-1", "demo-volunteer-2")))
    codes = sorted(r[1] for r in results)
    assert codes == [200, 409], results
    winner, _, win_body = next(r for r in results if r[1] == 200)
    aid = win_body["id"]
    print("  Claim race: " + ", ".join(f"{a}={c}" for a, c, _ in results))
    _, board = _http(base_url, "demo-coordinator", "GET", "/board")
    _show_inventory("2. After claim race", board)

    # 3. Winner picks up
    st, _ = _http(base_url, winner, "POST", f"/assignments/{aid}/pickup", {"expectedVersion": 1}, idem_key="demo-pickup")
    assert st == 200
    _, board = _http(base_url, "demo-coordinator", "GET", "/board")
    _show_inventory("3. After pickup", board)

    # 4. Shelter A reduces target 50 -> 20
    st, _ = _http(base_url, "demo-manager-a", "PATCH", "/requests/A-blanket", {"target": 20, "expectedVersion": 2}, idem_key="demo-reduce")
    assert st == 200
    _, board = _http(base_url, "demo-coordinator", "GET", "/board")
    _show_inventory("4. After A target 50->20", board)
    assignment = next(a for a in board["assignments"] if a["id"] == aid)
    print(f"  Assignment needsReview={assignment['needsReview']} (version={assignment['version']})")

    # 5. Planner proposes A20 / B30
    snap = validate_snapshot(board, scope="coordinator").snapshot
    assert snap is not None
    prop = propose_redistribution(snap, aid)
    assert prop.status == "READY"
    realloc_body = materialize_reallocate_body(prop)
    print(f"  Planner proposal: {prop.status}, stops={[(s.requestId, s.quantity) for s in prop.stops]}, shortage={prop.shortage}")

    # 6. Coordinator approves via reallocate
    st, approved = _http(base_url, "demo-coordinator", "POST", f"/assignments/{aid}/reallocate", realloc_body, idem_key="demo-reallocate")
    assert st == 200 and approved["needsReview"] is False
    _, board = _http(base_url, "demo-coordinator", "GET", "/board")
    _show_inventory("5. After reallocate approve", board)

    # 7. Shelter A receives 20
    st, _ = _http(base_url, "demo-manager-a", "POST", f"/assignments/{aid}/receive",
                  {"expectedVersion": 4, "requestId": "A-blanket", "quantity": 20}, idem_key="demo-rcpt-a")
    assert st == 200
    _, board = _http(base_url, "demo-coordinator", "GET", "/board")
    _show_inventory("6. After A receives 20", board)

    # 8. Shelter B receives 30 (final delivery; assignment disappears from GET /board)
    final_body = {"expectedVersion": 5, "requestId": "B-blanket", "quantity": 30}
    st, rcpt_b = _http(base_url, "demo-manager-b", "POST", f"/assignments/{aid}/receive", final_body, idem_key="demo-rcpt-b")
    assert st == 200
    _, board_final = _http(base_url, "demo-coordinator", "GET", "/board")
    _show_inventory("7. After B receives 30", board_final)
    assert board_final["assignments"] == []
    print("  Active assignments on GET /board: 0 (completed assignment removed; totals preserved)")

    # 9. Duplicate receipt replay unchanged
    st_rep, rcpt_b_rep = _http(base_url, "demo-manager-b", "POST", f"/assignments/{aid}/receive", final_body, idem_key="demo-rcpt-b")
    assert st_rep == 200 and rcpt_b_rep == rcpt_b
    _, board_rep = _http(base_url, "demo-coordinator", "GET", "/board")
    assert board_rep == board_final
    _show_inventory("8. After receipt replay", board_rep)
    print("PASS: 50 registered = 50 delivered, replay unchanged, validate_snapshot ok at every step.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-url", default="http://127.0.0.1:3000")
    args = parser.parse_args()
    run(args.api_url)
