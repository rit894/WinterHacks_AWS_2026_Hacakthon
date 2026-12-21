from datetime import datetime

from backend.tests.test_change_need import A, PATCH
from backend.tests.test_operations import call, demo, snapshot
from backend.tests.test_reallocate import COORD, plan, stop, transit


B = "demo-manager-B"


def receive(version, quantity, rid="A-blanket"):
    return dict(expectedVersion=version, requestId=rid, quantity=quantity)


def test_partial_history_and_final_replay(demo):
    path = transit(demo)
    aid = path.split("/")[-1]
    route = path + "/receive"
    for q in (0, -1, False, 1.5, 51):
        call(demo, A, route, receive(2, q), status=400)
    call(demo, B, route, receive(2, 1), status=403)
    call(demo, A, route, receive(1, 1), status=409)
    args = (A, route, receive(2, 12), "partial")
    result = call(demo, *args)
    receipt = result["receipt"]
    assert datetime.fromisoformat(receipt["receivedAt"]).tzinfo
    assert receipt == dict(id=receipt["id"], receivedAt=receipt["receivedAt"], assignmentId=aid,
                           requestId="A-blanket", receivedBy=A, quantity=12)
    assert result["assignment"] == dict(id=aid, bundleId="B1", volunteerId="redacted", version=3,
                                        needsReview=False, status="in_transit",
                                        stops=[dict(requestId="A-blanket", quantity=50, delivered=12)])
    stored = demo.get("ASSIGNMENT#" + aid, "RECEIPT#" + receipt["id"])
    assert all(stored[k] == v for k, v in receipt.items())
    assert demo.get("REQUEST#A-blanket", "ACTIVE#" + aid)["quantity"] == 38
    call(demo, A, PATCH, dict(expectedVersion=3, target=11), status=400)
    call(demo, A, PATCH, dict(expectedVersion=3, target=12))
    call(demo, A, route, receive(4, 1), status=409)
    call(demo, B, "/requests/B-blanket", dict(expectedVersion=1, target=40))
    moved = call(demo, COORD, path + "/reallocate", dict(plan(4, stop("B", 38, 2)), removedVersions={"A-blanket": 4}))
    assert moved["stops"] == [dict(requestId="B-blanket", quantity=38, delivered=0),
                              dict(requestId="A-blanket", quantity=12, delivered=12)]
    call(demo, A, route, receive(5, 1), status=409)
    final = (B, route, receive(5, 38, "B-blanket"), "final")
    done = call(demo, *final)
    assert done["assignment"] == dict(moved, volunteerId="redacted", version=6, status="delivered",
                                      stops=[dict(requestId="B-blanket", quantity=38, delivered=38)])
    last = done["receipt"]
    assert last == dict(id=last["id"], receivedAt=last["receivedAt"], assignmentId=aid,
                        requestId="B-blanket", receivedBy=B, quantity=38)
    assert demo.get("ASSIGNMENT#" + aid, "RECEIPT#" + receipt["id"]) == stored
    assert "activeAssignmentId" not in demo.get("BUNDLE#B1")
    assert demo.get("BUNDLE#B1")["deliveredQuantity"] == 50
    before = snapshot(demo)
    assert call(demo, *final) == done
    assert call(demo, *args) == result
    call(demo, B, route, receive(5, 37, "B-blanket"), "final", status=409)
    call(demo, B, route, receive(6, 1, "B-blanket"), status=409)
    assert snapshot(demo) == before
    assert sum(r["entityType"] == "RECEIPT" for r in before.values()) == 2
    assert sum(r["entityType"] == "EVENT" and r["action"] == "receive"
               for r in before.values()) == 2
