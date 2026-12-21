"""Use real local transactions, including deliberately inconsistent storage fixtures."""
import pytest

from backend.app import database as db
from backend.app.inventory import revised
from backend.tests.test_change_need import A, PATCH
from backend.tests.test_operations import BODY, CLAIM, VERSION, call, demo, invoke, snapshot
from backend.tests.test_reallocate import COORD, plan, stop, transit
from backend.tests.test_receive import B, receive


def test_demand_edges(demo):
    call(demo, A, PATCH, dict(target=0, expectedVersion=1))
    call(demo, A, PATCH, dict(target=70, expectedVersion=2))
    aid = call(demo, "demo-v1", CLAIM, dict(BODY, expectedRequestVersion=3))["id"]
    call(demo, A, PATCH, dict(target=50, expectedVersion=4))
    assert not demo.get("ASSIGNMENT#" + aid)["needsReview"]
    link = demo.get("REQUEST#A-blanket", "ACTIVE#" + aid)
    demo.transact([db.remove_link(link)])
    assert invoke(A, PATCH, dict(target=0, expectedVersion=5))[0] == 409
    assert demo.get("REQUEST#A-blanket")["version"] == 5


def test_paged_links(demo):
    call(demo, A, PATCH, dict(target=100, expectedVersion=1))
    gift = call(demo, COORD, "/bundles", dict(pointId="C1", item="blanket", quantity=9))
    ids = [call(demo, "demo-v1", path, dict(BODY, expectedRequestVersion=v))["id"]
           for path, v in [(CLAIM, 2), ("/bundles/" + gift["id"] + "/claim", 3)]]
    pages = []

    def limit(params, **kwargs):
        params["Limit"] = 1
        pages.append(params.get("ExclusiveStartKey"))

    demo.client.meta.events.register("before-parameter-build.dynamodb.Query", limit)
    call(demo, A, PATCH, dict(target=10, expectedVersion=4))
    assert len(pages) >= 2 and pages[1]
    for aid in ids:
        assert demo.get("ASSIGNMENT#" + aid)["needsReview"]


def test_lifecycle(demo):
    path = "/assignments/" + call(demo, "demo-v1", CLAIM, BODY)["id"]
    for version in (1, 2):
        call(demo, COORD, path + "/reallocate", plan(version, stop("A", 50, 2)), status=409)
        call(demo, A, path + "/receive", receive(version, 1), status=409)
        if version == 1:
            call(demo, "demo-v1", path + "/cancel", VERSION)


def test_failed_plan_and_history(demo):
    path = transit(demo)
    route = path + "/reallocate"
    err = call(demo, COORD, route, dict(plan(2, stop("B", 50)), removedVersions={"A-blanket": 2}), status=409)
    assert err == {"code": "conflict", "message": "Plan exceeds capacity by 20 units. Refresh and revise."}
    assert not demo.get("ASSIGNMENT#" + path.split("/")[-1])["needsReview"]
    jacket = call(demo, A, "/requests", dict(shelterId="A", item="jacket", target=70, urgency="high"))
    call(demo, COORD, route, plan(2, dict(stop("A", 50), requestId=jacket["id"])), status=400)
    args = (COORD, route, plan(2, stop("A", 20, 2), stop("B", 30)), "split")
    original = call(demo, *args)
    call(demo, A, path + "/receive", receive(3, 5))
    assert call(demo, *args) == original
    second = call(demo, COORD, route, plan(4, stop("A", 16, 4), stop("B", 29, 2)))
    assert second["stops"][0] == dict(requestId="A-blanket", delivered=5, quantity=21)
    call(demo, B, "/requests/B-blanket", dict(target=0, expectedVersion=3))
    call(demo, A, PATCH, dict(target=70, expectedVersion=5))
    assert demo.get("ASSIGNMENT#" + second["id"])["needsReview"]
    call(demo, A, path + "/receive", receive(6, 1), status=409)


def test_destination_bounds(demo):
    path = transit(demo)
    route = path + "/reallocate"
    extras = [stop(str(i), 1) for i in range(30)]
    call(demo, COORD, route, plan(2, *extras, stop("A", 20, 2)), status=409)
    call(demo, A, path + "/receive", receive(2, 1))
    call(demo, B, "/requests/B-blanket", dict(target=49, expectedVersion=1))
    call(demo, COORD, route, dict(plan(3, stop("B", 49, 2)), removedVersions={"A-blanket": 3}))
    # 30 active destinations, plus one delivered-only historical stop.
    error = call(demo, COORD, route, plan(4, *extras[:29], stop("B", 20, 3)), status=409)
    assert error["code"] == "capacity"


@pytest.mark.parametrize("pk, changes, status", [
    ("BUNDLE#B1", {"activeAssignmentId": "wrong"}, 409),
    ("REQUEST#A-blanket", {"allocated": 1}, 409),
    ("REQUEST#A-blanket", {"target": 1}, 409),
])
def test_broken_summaries(demo, pk, changes, status):
    path = transit(demo)
    old = demo.get(pk)
    new = revised(old, old["version"], **changes)
    demo.transact([db.put(new, old)])
    if pk.startswith("BUNDLE"):
        assert invoke(COORD, path + "/reallocate", plan(2, stop("A", 50, 2)))[0] == 409
    assert invoke(A, path + "/receive", receive(2, 2))[0] == status
    assert demo.get(pk) == new


def test_receipt_collision(demo, monkeypatch):
    path = transit(demo)
    route = path + "/receive"
    first = call(demo, A, route, receive(2, 2))["receipt"]
    monkeypatch.setattr(db, "uuid4", lambda: first["id"])
    call(demo, A, route, receive(3, 1), status=409)


def test_delivery_history(demo):
    path = transit(demo)
    call(demo, A, path + "/receive", receive(2, 50))
    history = [r for r in snapshot(demo).values() if r["entityType"] == "RECEIPT"]
    call(demo, A, PATCH, dict(target=80, expectedVersion=3))
    call(demo, COORD, path + "/reallocate", plan(3, stop("A", 50, 4)), status=409)
    assert [r for r in snapshot(demo).values() if r["entityType"] == "RECEIPT"] == history
