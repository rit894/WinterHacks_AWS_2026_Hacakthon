import json

import pytest

from backend.app import database as db
from backend.app.inventory import revised
from backend.tests.test_operations import BODY, CLAIM, VERSION, call, demo, snapshot


A = "demo-manager-A"
PATCH = "/requests/A-blanket"


def test_review_and_reclaim(demo):
    aid = call(demo, "demo-v1", CLAIM, BODY)["id"]
    path = "/assignments/" + aid
    for target in (-1, False, 0.5):
        call(demo, A, PATCH, {"target": target, "expectedVersion": 2}, status=400)
    call(demo, A, PATCH, dict(VERSION, target=0), status=409)
    args = (A, PATCH, {"target": 0, "expectedVersion": 2}, "reduce")
    result = call(demo, *args)
    assert result == dict(id="A-blanket", item="blanket", shelterId="A", urgency="high",
                          target=0, delivered=0, allocated=50, version=3)
    call(demo, A, PATCH, {"target": 60, "expectedVersion": 3})
    pending = demo.get("ASSIGNMENT#" + aid)
    assert pending["needsReview"] and pending["version"] == 2
    assert call(demo, *args) == result
    call(demo, "demo-v1", path + "/pickup", {"expectedVersion": 2}, status=409)
    call(demo, "demo-v1", path + "/cancel", {"expectedVersion": 2})
    call(demo, "demo-v2", CLAIM, dict(BODY, expectedBundleVersion=3, expectedRequestVersion=5))


@pytest.mark.parametrize("count", [1, 10, 30, 31])
def test_review_bound(demo, count):
    # Build a consistent set of one-unit reservations without bypassing conditional writes.
    request = demo.get("REQUEST#A-blanket")
    directory = demo.get(db.DIRECTORY)
    ids = [str(i) for i in range(count)]
    writes = [db.put(revised(request, 1, allocated=count), request),
              db.put(revised(directory, 1, bundleIds=["B1", *ids]), directory)]
    for aid in ids:
        stock = dict(item="blanket", quantity=1, deliveredQuantity=0, status="reserved")
        writes.extend([
            db.put(db.record("BUNDLE#" + aid, "BUNDLE", id=aid, pointId="C1",
                             activeAssignmentId=aid, **stock)),
            db.put(db.record("ASSIGNMENT#" + aid, "ASSIGNMENT", id=aid, bundleId=aid,
                             volunteerId="demo-v1", needsReview=False, **stock,
                             stops=[dict(requestId="A-blanket", quantity=1, delivered=0)])),
            db.put(db.commitment("A-blanket", aid, 1))])
    # The fixture with 31 assignments needs separate setup transactions.
    demo.transact(writes[:47])
    if writes[47:]:
        demo.transact(writes[47:])
    def measure(parsed, **kwargs):
        print("assignment bytes", len(json.dumps(parsed["Responses"], separators=(",", ":")).encode()))

    demo.client.meta.events.register("after-call.dynamodb.TransactGetItems", measure)
    reads, calls = [], []
    for operation in ("GetItem", "Query"):
        demo.client.meta.events.register("before-parameter-build.dynamodb." + operation,
                                         lambda model, **kw: calls.append(model.name))
    demo.client.meta.events.register("before-parameter-build.dynamodb.TransactGetItems",
                                     lambda params, **kw: reads.append(len(params["TransactItems"])))
    call(demo, A, PATCH, {"target": 0, "expectedVersion": 2}, status=409 if count > 30 else 200)
    assert reads == ([] if count > 30 else [count])
    assert calls.count("GetItem") == 5 and calls.count("Query") == 1
    print("change_need", count, calls, reads)
    for row in snapshot(demo).values():
        if row["entityType"] == "ASSIGNMENT":
            assert row["needsReview"] == (count <= 30)
            assert row["version"] == (2 if count <= 30 else 1)
