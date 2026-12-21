import pytest

from backend.app import database as db, delivery
from backend.app.inventory import revised
from backend.tests.test_change_need import A, PATCH
from backend.tests.test_operations import BODY, CLAIM, VERSION, call, demo, snapshot


COORD = "demo-coordinator"


def transit(store):
    assignment = call(store, "demo-v1", CLAIM, BODY)
    path = "/assignments/" + assignment["id"]
    result = call(store, "demo-v1", path + "/pickup", VERSION)
    assert result == dict(assignment, status="in_transit", version=2)
    return path


def stop(shelter, quantity, version=1):
    return dict(requestId=shelter + "-blanket", quantity=quantity, expectedRequestVersion=version)


def plan(version, *stops):
    return dict(expectedVersion=version, stops=list(stops))


def test_reallocate(demo):
    path = transit(demo) + "/reallocate"
    call(demo, A, PATCH, dict(target=20, expectedVersion=2))
    a, b = stop("A", 20, 3), stop("B", 30)
    for body, status in [
        (plan(2, a, b), 409), (plan(3, a, stop("B", 30, 2)), 409),
        (plan(3, stop("A", 20, 2), b), 409), (plan(3, a, a), 400),
        (plan(3, a), 400), (plan(3, a, stop("B", 31)), 400),
        (plan(3, stop("B", 0)), 400), (plan(3, stop("Z", 50)), 404),
        (plan(3, stop("A", 50, 3)), 409), (plan(3), 400),
    ]:
        call(demo, COORD, path, body, status=status)
    args = (COORD, path, plan(3, a, b), "plan")
    result = call(demo, *args)
    assert result == dict(id=path.split("/")[2], bundleId="B1", volunteerId="demo-v1",
                          status="in_transit", needsReview=False, version=4,
                          stops=[dict(requestId="A-blanket", quantity=20, delivered=0),
                                 dict(requestId="B-blanket", quantity=30, delivered=0)])
    for rid, quantity, version in [("A-blanket", 20, 4), ("B-blanket", 30, 2)]:
        row = demo.get("REQUEST#" + rid)
        assert (row["allocated"], row["version"]) == (quantity, version)
    before = snapshot(demo)
    assert call(demo, *args) == result
    assert snapshot(demo) == before


def test_removed_request_version(demo):
    path = transit(demo)
    call(demo, "demo-manager-B", "/requests/B-blanket", dict(VERSION, target=50))
    body = plan(2, stop("B", 50, 2))
    call(demo, COORD, path + "/reallocate", body, status=400)
    body["removedVersions"] = {"A-blanket": 2}
    actions, _ = delivery.reallocate(demo, demo.get("USER#" + COORD), path.split("/")[-1], body)
    old = demo.get("REQUEST#A-blanket")
    demo.transact([db.put(revised(old, 2, target=55), old)])
    before = snapshot(demo)
    with pytest.raises(db.Conflict):
        demo.transact(actions)
    assert snapshot(demo) == before
    call(demo, COORD, path + "/reallocate", body, status=409)
    assert snapshot(demo) == before
    body["removedVersions"]["A-blanket"] = 3
    result = call(demo, COORD, path + "/reallocate", body)
    assert result["stops"] == [dict(requestId="B-blanket", quantity=50, delivered=0)]
    assert demo.get("REQUEST#A-blanket")["allocated"] == 0
