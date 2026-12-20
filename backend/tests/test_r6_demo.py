"""End-to-end ledgers for the planned demo and a separate partial-delivery route."""
import pytest

from backend.tests.test_operations import call, demo, parallel, snapshot
from backend.tests.test_reallocate import COORD
from backend.tests.test_receive import A, B


@pytest.mark.parametrize("item,qty,split,first,last", [
    ("blanket", 50, 20, 20, 30),
    ("jacket", 17, 6, 2, 4),
])
def test_two_shelters(demo, item, qty, split, first, last):
    # Register fresh stock and demand. Use a baseline to exclude unrelated seed stock.
    def totals():
        board = call(demo, COORD, "/board")
        counts = next(r for r in board["inventory"] if r["item"] == item)
        return tuple(counts[k] for k in ("available", "reserved", "inTransit", "delivered"))

    baseline = totals()

    def check(label, *expected):
        observed = tuple(x - y for x, y in zip(totals(), baseline))
        print(item, label, observed)
        assert observed == expected and sum(observed) == qty

    bundle = call(demo, COORD, "/bundles", dict(pointId="C1", quantity=qty, item=item))
    requests = [call(demo, actor, "/requests", dict(shelterId=s, target=t, urgency="high", item=item))
                for actor, s, t in [(A, "A", qty), (B, "B", qty-split)]]
    a, b = [r["id"] for r in requests]
    check("register", qty, 0, 0, 0)
    claim = "/bundles/" + bundle["id"] + "/claim"
    body = dict(requestId=a, expectedBundleVersion=1, expectedRequestVersion=1)
    results, _ = parallel(demo, [(actor, claim, body) for actor in ("demo-v1", "demo-v2")])
    assert sorted(code for code, _ in results) == [200, 409]
    winner = next(r for code, r in results if code == 200)
    aid = winner["id"]
    path = "/assignments/" + aid
    check("reserve", 0, qty, 0, 0)
    call(demo, winner["volunteerId"], path + "/pickup", dict(expectedVersion=1))
    check("pickup", 0, 0, qty, 0)
    call(demo, A, "/requests/" + a, dict(target=split, expectedVersion=2))
    assert demo.get("ASSIGNMENT#" + aid)["needsReview"]
    check("reduce", 0, 0, qty, 0)
    stops = [dict(requestId=a, quantity=split, expectedRequestVersion=3),
             dict(requestId=b, quantity=qty-split, expectedRequestVersion=1)]
    moved = call(demo, COORD, path + "/reallocate", dict(expectedVersion=3, stops=stops))
    assert moved["version"] == 4 and not moved["needsReview"]
    check("approve", 0, 0, qty, 0)
    delivered, receipts = 0, []
    for actor, rid, amount in [(A, a, first), (A, a, split-first), (B, b, last), (B, b, qty-split-last)]:
        if not amount:
            continue
        payload = dict(expectedVersion=4+len(receipts), requestId=rid, quantity=amount)
        args = (actor, path + "/receive", payload, "receipt-" + str(len(receipts)))
        result = call(demo, *args)
        receipts.append(result["receipt"]["id"])
        delivered += amount
        check("receive-" + actor[-1], 0, 0, qty-delivered, delivered)
    assert result["assignment"]["status"] == "delivered"
    before = snapshot(demo)
    assert call(demo, *args) == result
    assert snapshot(demo) == before
    check("replay", 0, 0, 0, qty)
    assert {r["id"] for r in before.values() if r["entityType"] == "RECEIPT"} == set(receipts)
    assert len(receipts) == len(set(receipts))
    assert not any(r["entityType"] == "ACTIVE" for r in before.values())
    for rid, target in ((a, split), (b, qty-split)):
        row = demo.get("REQUEST#" + rid)
        assert (row["allocated"], row["delivered"]) == (0, target)
    assert "activeAssignmentId" not in demo.get("BUNDLE#" + bundle["id"])
