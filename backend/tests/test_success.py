"""Exercise every allowed role with complete API events and verify durable effects."""
import json
from pathlib import Path

from backend.tests.test_change_need import A, PATCH
from backend.tests.test_operations import BODY, CLAIM, VERSION, call, demo, snapshot
from backend.tests.test_reallocate import COORD, plan, stop
from backend.tests.test_receive import receive


ROOT = Path(__file__).resolve().parents[2]


def test_success_matrix(demo):
    board = json.loads((ROOT / "examples/board.json").read_text())["board"]
    zero = dict(item="jacket", available=0, reserved=0, inTransit=0, delivered=0)
    board["inventory"].append(zero)
    for actor in [COORD, "demo-v1"]:
        assert call(demo, actor, "/board") == board
    assert call(demo, A, "/board") == dict(board, bundles=[], requests=board["requests"][:1],
                                         places=board["places"][1:2],
                                         inventory=[dict(zero, item="blanket"), zero])

    def verify(actor, route, action, pk, expected, payload):
        before = snapshot(demo)
        result = call(demo, actor, route, payload)
        if pk is None:
            expected["id"] = result["id"]
            pk = {"donate": "BUNDLE#", "create_request": "REQUEST#", "claim": "ASSIGNMENT#"}[action] + result["id"]
        assert result == expected
        after = snapshot(demo)
        row = after[pk, "META"]
        assert {k: row[k] for k in expected} == expected
        additions = [after[key] for key in after.keys() - before.keys()]
        events = [r for r in additions if r["entityType"] == "EVENT"]
        saved = [r for r in additions if r["entityType"] == "IDEMP"]
        assert len(events) == len(saved) == 1
        assert events[0]["actorSub"] == saved[0]["actorSub"] == actor
        assert events[0]["action"] == saved[0]["action"] == action
        assert saved[0]["responseBody"] == expected
        return result

    gift = dict(pointId="C1", quantity=9, item="jacket")
    donor = verify(COORD, "/bundles", "donate", None, dict(gift, version=1, status="available"), gift)
    need = dict(shelterId="A", item="jacket", urgency="high", target=11)
    request = verify(A, "/requests", "create_request", None, dict(need, version=1, allocated=0, delivered=0), need)
    directory = demo.get("BOARD#DEMO")
    assert directory["bundleIds"] == ["B1", donor["id"]]
    assert directory["requestIds"][-1] == request["id"]
    expected = dict(bundleId="B1", status="reserved", volunteerId="demo-v1", needsReview=False,
                    version=1, stops=[dict(requestId="A-blanket", quantity=50, delivered=0)])
    for i, actor in enumerate(["demo-v1", COORD, None]):
        v = 2*i + 1
        claimed = verify("demo-v1", CLAIM, "claim", None, expected.copy(),
                         dict(BODY, expectedBundleVersion=v, expectedRequestVersion=v))
        aid = claimed["id"]
        path = "/assignments/" + aid
        pk = "ASSIGNMENT#" + aid
        assert demo.get("BUNDLE#B1")["activeAssignmentId"] == aid
        assert demo.get("REQUEST#A-blanket")["allocated"] == 50
        if actor:
            verify(actor, path + "/cancel", "cancel", pk, dict(claimed, version=2, status="cancelled"), VERSION)
            assert demo.get("BUNDLE#B1")["status"] == "available"
            assert demo.get("REQUEST#A-blanket")["allocated"] == 0
    picked = verify("demo-v1", path + "/pickup", "pickup", pk, dict(claimed, version=2, status="in_transit"), VERSION)
    assert demo.get("BUNDLE#B1")["status"] == "in_transit"
    verify(A, PATCH, "change_need", "REQUEST#A-blanket", dict(board["requests"][0], target=40,
           allocated=50, version=7), dict(target=40, expectedVersion=6))
    assert demo.get(pk)["needsReview"]
    stops = [dict(requestId="A-blanket", quantity=40, delivered=0), dict(requestId="B-blanket", quantity=10, delivered=0)]
    moved = verify(COORD, path + "/reallocate", "reallocate", pk, dict(picked, version=4, stops=stops),
                   plan(3, stop("A", 40, 7), stop("B", 10)))
    result = call(demo, A, path + "/receive", receive(4, 40))
    receipt = result["receipt"]
    assert result == dict(assignment=dict(moved, version=5, volunteerId="redacted", stops=[dict(stops[0], delivered=40)]),
                          receipt=dict(id=receipt["id"], assignmentId=aid, requestId="A-blanket",
                                       receivedAt=receipt["receivedAt"], receivedBy=A, quantity=40))
    assert demo.get("REQUEST#A-blanket", "ACTIVE#" + aid) is None
    assert demo.get("REQUEST#B-blanket", "ACTIVE#" + aid)["quantity"] == 10
    assert demo.get(pk)["stops"] == [dict(stops[0], delivered=40), stops[1]]
    assert demo.get("BUNDLE#B1")["deliveredQuantity"] == 40
    assert demo.get(pk, "RECEIPT#" + receipt["id"])["quantity"] == 40
