import json
import random
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import pytest

from backend.algorithms import (NotReady, materialize_claim_body, recommend_claims,
                                validate_snapshot, propose_redistribution, check_freshness)
from backend.algorithms.cli import _read_json
from backend.algorithms.models import Request
from backend.algorithms.redistribution import Limits, _bounded_order


def board(name):
    path = Path(__file__).parent / "fixtures" / "planner" / f"fx_{name}.json"
    return json.loads(path.read_text())["board"]


def test_bounded_fallback_matches_exhaustive_search():
    rng = random.Random(421)
    for _ in range(500):
        ids = [str(i) for i in range(rng.randint(1, 8))]
        old, history = [set(rng.sample(ids, rng.randrange(len(ids)+1))) for _ in range(2)]
        limits = Limits(rng.randint(1, 8), rng.randint(1, 8))
        load = rng.randint(1, 40)
        rows = [(Request(i, "A", "blanket", 10, 0, 0, "normal", 1), int(i in old),
                 rng.randint(1, 10)) for i in ids]

        def fits(subset):
            used = {row[0].id for row in subset}
            return (len(old | used) <= limits.old_new_union
                    and len(history | used) <= limits.history_new_union
                    and sum(row[2] for row in subset) >= load)

        feasible = any(fits(group) for size in range(1, len(ids)+1)
                       for group in combinations(rows, size))
        chosen = _bounded_order(rows, old, history, limits, load)
        assert bool(chosen) == feasible
        if chosen:
            assert fits(chosen)


def test_history_only_stop_cannot_crowd_out_feasible_route():
    b = board("transit")
    # Old A has space for one. History-only B has space for two.
    # With two slots in each union only new C can hold the full balance.
    a, other = b["requests"]
    a.update(target=1, allocated=49, urgency="critical")
    other.update(target=3, delivered=1, urgency="high")
    b["requests"].append(dict(other, id="C", target=49, delivered=0, urgency="normal"))
    stops = b["assignments"][0]["stops"]
    stops[0]["quantity"] = 49
    stops.append(dict(requestId=other["id"], quantity=1, delivered=1))
    b["inventory"][0].update(inTransit=49, delivered=1)
    snap = validate_snapshot(b, scope="coordinator").snapshot
    p = propose_redistribution(snap, "AS1", limits=Limits(2, 2))
    assert p.status == "READY"
    assert [(s.requestId, s.quantity) for s in p.stops] == [("C", 49)]
    assert check_freshness(p, snap).status == "FRESH"


@pytest.mark.parametrize("value", [0, -1, True, 1.5])
def test_bad_limit(value):
    snap = validate_snapshot(board("seed"), scope="coordinator").snapshot
    with pytest.raises(ValueError):
        recommend_claims(snap, per_bundle_limit=value)
    with pytest.raises(ValueError):
        Limits(value, 30)


def test_backend_ceiling():
    with pytest.raises(ValueError):
        Limits(30, 31)


def test_bad_claim_candidate():
    snap = validate_snapshot(board("seed"), scope="coordinator").snapshot
    c = recommend_claims(snap).perBundle[0][1][0]
    for bad in (replace(c, quantity=True), replace(c, expectedRequestVersion=False),
                replace(c, openNeed=0), replace(c, requestId=" ")):
        with pytest.raises(NotReady):
            materialize_claim_body(bad)


def test_orphaned_active_bundle():
    b = board("transit")
    b["assignments"].clear()
    b["requests"][0]["allocated"] = 0
    assert not validate_snapshot(b, scope="coordinator").ok
    assert validate_snapshot(b, scope="volunteer").ok


@pytest.mark.parametrize("raw", ['{"quantity":1,"quantity":2}', 'NaN', 'Infinity'])
def test_reject_ambiguous_json(tmp_path, raw, capsys):
    path = tmp_path / "invalid.json"
    path.write_text(raw)
    with pytest.raises(SystemExit) as err:
        _read_json(str(path))
    assert err.value.code == 1
    assert json.loads(capsys.readouterr().err)["status"] == "INVALID_JSON"


def test_tie_break_independent_of_request_iteration_order():
    b = board("seed")
    b["requests"][1].update(target=50, urgency=b["requests"][0]["urgency"])
    snap = validate_snapshot(b, scope="coordinator").snapshot
    flipped = replace(snap, requests=tuple(reversed(snap.requests)))
    assert recommend_claims(flipped).perBundle[0][1][0].requestId == "A-blanket"


def test_zero_quantity_is_never_emitted():
    b = board("transit")
    b["requests"][0]["target"] = 50
    snap = validate_snapshot(b, scope="coordinator").snapshot
    p = propose_redistribution(snap, "AS1")
    assert len(p.stops) == 1 and p.stops[0].quantity == 50
