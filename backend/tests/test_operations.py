import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest

from backend.app import database as db
from backend.app.handler import handler
from backend.app.inventory import reconcile, revised
from scripts.seed_demo import seed


def snapshot(store):
    rows = {}
    pages = store.client.get_paginator("scan").paginate(TableName=store.table, ConsistentRead=True)
    for page in pages:
        for raw in page["Items"]:
            row = db.decode(raw)
            rows[row["pk"], row["sk"]] = row
    reconcile(list(rows.values()))
    return rows


def invoke(actor, path, body=None, key=None):
    role = "volunteer"
    if actor == "demo-coordinator":
        role = "coordinator"
    if actor.startswith("demo-manager-"):
        role = "shelter_manager"
    method = "PATCH" if path.startswith("/requests/") else "GET" if path == "/board" else "POST"
    context = {"http": {"method": method},
               "authorizer": {"jwt": {"claims": {"sub": actor, "token_use": "access",
                                                  "cognito:groups": [role]}}}}
    result = handler({"requestContext": context, "rawPath": path, "body": json.dumps(body),
                      "headers": {"idempotency-key": str(uuid4()) if key is None else key}}, None)
    return result["statusCode"], json.loads(result["body"])


def call(store, *args, status=200):
    before = snapshot(store)
    code, body = invoke(*args)
    after = snapshot(store)
    if code != 200 or args[1] == "/board":
        assert after == before
    assert code == status, body
    return body


@pytest.fixture
def demo(store, monkeypatch):
    seed(store)
    monkeypatch.setattr(db, "default_store", lambda: store)
    return store


def test_board(demo):
    coordinator = call(demo, "demo-coordinator", "/board")
    assert len(coordinator["requests"]) == 2
    assert coordinator["inventory"][0]["available"] == 50
    assert "pk" not in coordinator["bundles"][0]
    shelter = call(demo, "demo-manager-A", "/board")
    assert [r["shelterId"] for r in shelter["requests"]] == ["A"]
    assert not shelter["bundles"]
    assert call(demo, "demo-v1", "/board")["assignments"] == []


def test_donation(demo):
    args = ("demo-coordinator", "/bundles")
    body = {"pointId": "C1", "item": "jacket", "quantity": 7}
    row = call(demo, *args, body, "register")
    assert row == {**body, "id": row["id"], "status": "available", "version": 1}
    before = snapshot(demo)
    assert call(demo, *args, body, "register") == row
    assert snapshot(demo) == before
    assert len(list(demo.query("EVENT#BUNDLE#" + row["id"]))) == 1
    for invalid in (False, 0, -1, 1.2, "5"):
        call(demo, *args, dict(body, quantity=invalid), status=400)
    call(demo, *args, dict(body, pointId="missing"), status=404)
    call(demo, *args, dict(body, pointId="A"), status=400)
    call(demo, *args, body, "", status=400)
    point = demo.get("PLACE#C1")
    demo.transact([db.put(revised(point, 1, active=False), point)])
    call(demo, *args, body, status=400)


def test_request(demo):
    args = ("demo-manager-A", "/requests")
    body = {"shelterId": "A", "item": "jacket", "target": 9, "urgency": "critical"}
    row = call(demo, *args, body, "register")
    assert row == {**body, "id": row["id"], "allocated": 0, "delivered": 0, "version": 1}
    assert row in call(demo, "demo-manager-A", "/board")["requests"]
    assert len(list(demo.query("EVENT#REQUEST#" + row["id"]))) == 1
    call(demo, *args, dict(body, target=0), status=400)
    call(demo, *args, dict(body, urgency="bad"), status=400)
    call(demo, *args, dict(body, shelterId="B"), status=403)
    directory = demo.get(db.DIRECTORY)
    full = revised(directory, 2, requestIds=[str(i) for i in range(75)])
    demo.transact([db.put(full, directory)])
    call(demo, *args, body, status=409)


CLAIM = "/bundles/B1/claim"
BODY = {"requestId": "A-blanket", "expectedBundleVersion": 1, "expectedRequestVersion": 1}
VERSION = {"expectedVersion": 1}


def parallel(store, calls):
    barrier = Barrier(len(calls))

    def worker(args):
        barrier.wait(timeout=10)
        return invoke(*args)

    with ThreadPoolExecutor(len(calls)) as pool:
        responses = list(pool.map(worker, calls))
    rows = snapshot(store)
    return responses, rows


def test_same_bundle_races(demo):
    reasons = []

    def capture(parsed, **kwargs):
        reasons.extend(reason["Code"] for reason in parsed.get("CancellationReasons", []))

    demo.client.meta.events.register("after-call.dynamodb.TransactWriteItems", capture)
    volunteers = ["demo-v1", "demo-v2"]
    for n in range(50):
        body = dict(BODY, expectedBundleVersion=2*n+1, expectedRequestVersion=2*n+1)
        results, rows = parallel(demo, [(v, CLAIM, body) for v in volunteers])
        assert sorted(code for code, _ in results) == [200, 409]
        active = [r for r in rows.values() if r["entityType"] == "ASSIGNMENT" and r["status"] == "reserved"]
        assert len(active) == 1
        assert rows["BUNDLE#B1", "META"]["version"] == 2*n+2
        assert rows["REQUEST#A-blanket", "META"]["allocated"] == 50
        assert rows["REQUEST#A-blanket", "META"]["version"] == 2*n+2
        assert sum(r["entityType"] == "EVENT" for r in rows.values()) == 2*n+1
        winner = active[0]
        path = "/assignments/" + winner["id"] + "/cancel"
        assert call(demo, winner["volunteerId"], path, VERSION)["status"] == "cancelled"
    print("50 two-volunteer races: one 200 and one 409 each")
    print("Observed cancellation codes:", sorted(set(reasons)))


def test_eight_volunteers(demo):
    volunteers = ["person-" + str(i) for i in range(8)]
    demo.transact([db.put(db.record("USER#" + sub, "USER", role="volunteer", sub=sub, active=True))
                   for sub in volunteers])
    results, _ = parallel(demo, [(v, CLAIM, BODY) for v in volunteers])
    assert sorted(code for code, _ in results) == [200] + [409]*7


@pytest.mark.parametrize("shared", [False, True])
def test_different_bundles(demo, shared):
    extra = call(demo, "demo-coordinator", "/bundles",
                 {"pointId": "C1", "item": "blanket", "quantity": 30})
    path = "/bundles/" + extra["id"] + "/claim"
    body = BODY if shared else dict(BODY, requestId="B-blanket")
    results, rows = parallel(demo, [("demo-v1", CLAIM, BODY), ("demo-v2", path, body)])
    assert sorted(code for code, _ in results) == ([200, 409] if shared else [200, 200])
    assert rows["REQUEST#A-blanket", "META"]["allocated"] <= 50
    assert rows[db.DIRECTORY, "META"]["version"] == 2


def test_replay(demo):
    args = ("demo-v1", CLAIM, BODY, "once")
    results, rows = parallel(demo, [args, args])
    assert results[0] == results[1] and results[0][0] == 200
    assert sum(r["entityType"] == "ASSIGNMENT" for r in rows.values()) == 1
    assignment = results[0][1]
    path = "/assignments/" + assignment["id"]
    call(demo, "demo-v1", CLAIM, dict(BODY, expectedBundleVersion=2), "once", status=409)
    pickup = ("demo-v1", path + "/pickup", VERSION, "picked")
    delivered = call(demo, *pickup)
    assert delivered["version"] == 2 and delivered["status"] == "in_transit"
    before = snapshot(demo)
    assert call(demo, *args) == assignment
    assert call(demo, *pickup) == delivered
    assert snapshot(demo) == before
    call(demo, "demo-coordinator", path + "/cancel", {"expectedVersion": 2}, status=409)


def test_status_guard(demo):
    row = call(demo, "demo-v1", CLAIM, BODY)
    assert "reservedAt" in demo.get("ASSIGNMENT#" + row["id"])
    assert "reservedAt" not in row
    alternate = call(demo, "demo-manager-B", "/requests",
                     {"shelterId": "B", "item": "blanket", "target": 70, "urgency": "normal"})
    call(demo, "demo-v2", CLAIM, dict(BODY, expectedBundleVersion=2, requestId=alternate["id"]), status=409)
    assert call(demo, "demo-v2", "/board")["assignments"] == []
    assert call(demo, "demo-manager-A", "/board")["assignments"][0]["volunteerId"] == "redacted"
    assert call(demo, "demo-coordinator", "/board")["assignments"] == [row]


def test_stale_bundle(demo):
    call(demo, "demo-v1", CLAIM, dict(BODY, expectedBundleVersion=2), status=409)


def test_stale_request(demo):
    call(demo, "demo-v1", CLAIM, dict(BODY, expectedRequestVersion=2), status=409)


def test_capacity(demo):
    call(demo, "demo-v1", CLAIM, dict(BODY, requestId="B-blanket"), status=409)
    request = demo.get("REQUEST#A-blanket")
    demo.transact([db.put(revised(request, 1, target=0), request)])
    call(demo, "demo-v1", CLAIM, dict(BODY, expectedRequestVersion=2), status=409)


def test_other_item_and_owner(demo):
    extra = call(demo, "demo-coordinator", "/bundles",
                 {"pointId": "C1", "item": "jacket", "quantity": 7})
    claim = "/bundles/" + extra["id"] + "/claim"
    call(demo, "demo-v1", claim, BODY, status=400)
    request = call(demo, "demo-manager-B", "/requests",
                   {"shelterId": "B", "item": "jacket", "target": 8, "urgency": "normal"})
    assignment = call(demo, "demo-v1", claim, dict(BODY, requestId=request["id"]))
    path = "/assignments/" + assignment["id"]
    for suffix in ("/pickup", "/cancel"):
        call(demo, "demo-v2", path + suffix, VERSION, status=403)
        call(demo, "demo-v1", path + suffix, {"expectedVersion": 2}, status=409)
    pending = demo.get("ASSIGNMENT#" + assignment["id"])
    demo.transact([db.put(revised(pending, 1, needsReview=True), pending)])
    call(demo, "demo-v1", path + "/pickup", {"expectedVersion": 2}, status=409)
    cancel = ("demo-coordinator", path + "/cancel", {"expectedVersion": 2}, "cancel")
    assert call(demo, *cancel) == call(demo, *cancel)
    assert demo.get("REQUEST#" + request["id"])["allocated"] == 0


def test_assignment_collision(demo, monkeypatch):
    from backend.app import claims
    first = call(demo, "demo-v1", CLAIM, BODY)
    call(demo, "demo-v1", "/assignments/" + first["id"] + "/cancel", VERSION)
    monkeypatch.setattr(claims, "uuid4", lambda: first["id"])
    call(demo, "demo-v1", CLAIM, dict(BODY, expectedBundleVersion=3, expectedRequestVersion=3), status=409)


def test_pickup_cancel_race(demo):
    assignment = call(demo, "demo-v1", CLAIM, BODY)
    path = "/assignments/" + assignment["id"]
    responses, rows = parallel(demo, [("demo-v1", path + "/pickup", VERSION),
                                      ("demo-coordinator", path + "/cancel", VERSION)])
    assert sorted(code for code, _ in responses) == [200, 409]
    assert rows["ASSIGNMENT#" + assignment["id"], "META"]["version"] == 2
    assert sum(row["entityType"] == "EVENT" for row in rows.values()) == 2


def test_claim_cancel_race(demo):
    assignment = call(demo, "demo-v1", CLAIM, BODY)
    path = "/assignments/" + assignment["id"] + "/cancel"
    responses, rows = parallel(demo, [("demo-v2", CLAIM, BODY), ("demo-v1", path, VERSION)])
    assert [code for code, _ in responses] == [409, 200]
    assert rows["BUNDLE#B1", "META"]["status"] == "available"


@pytest.mark.parametrize("action", ["claim", "pickup", "cancel"])
def test_stale_transaction_snapshots(demo, action):
    """Change each guarded record between preparation and submission."""
    from backend.app import claims
    actor = demo.get("USER#demo-v1")
    if action != "claim":
        aid = call(demo, "demo-v1", CLAIM, BODY)["id"]

    def plan():
        if action == "claim":
            body = dict(BODY, expectedBundleVersion=demo.get("BUNDLE#B1")["version"],
                        expectedRequestVersion=demo.get("REQUEST#A-blanket")["version"])
            return claims.claim(demo, actor, "B1", body)[0]
        version = demo.get("ASSIGNMENT#" + aid)["version"]
        return claims.transition(demo, actor, action, aid, {"expectedVersion": version})[0]

    targets = [("USER#demo-v1", "META"), ("BUNDLE#B1", "META")]
    if action != "pickup":
        targets.append(("REQUEST#A-blanket", "META"))
    if action != "claim":
        targets.append(("ASSIGNMENT#" + aid, "META"))
    if action == "cancel":
        targets.append(("REQUEST#A-blanket", "ACTIVE#" + aid))
    for pk, sk in targets:
        actor = demo.get("USER#demo-v1")
        actions = [db.guard(actor), *plan()]
        old = demo.get(pk, sk)
        demo.transact([db.put(revised(old, old["version"]), old)])
        before = snapshot(demo)
        with pytest.raises(db.Conflict):
            demo.transact(actions)
        assert snapshot(demo) == before


def test_current_version_cannot_cancel_after_pickup(demo):
    assignment = call(demo, "demo-v1", CLAIM, BODY)
    path = "/assignments/" + assignment["id"]
    call(demo, "demo-v1", path + "/pickup", VERSION)
    call(demo, "demo-v1", path + "/pickup", {"expectedVersion": 2}, status=409)
    call(demo, "demo-v1", path + "/cancel", {"expectedVersion": 2}, status=409)


def test_conditional_insert_guards(demo):
    from backend.app import claims
    actor = demo.get("USER#demo-v1")
    # Occupy each insert key separately in a transaction that must roll back.
    for kind in ("ASSIGNMENT", "ACTIVE", "EVENT"):
        actions, _ = claims.claim(demo, actor, "B1", BODY)
        records = (db.decode(action["Put"]["Item"]) for action in actions)
        record = next(row for row in records if row["entityType"] == kind)
        blocker = db.record(record["pk"], "TEST", record["sk"])
        demo.transact([db.put(blocker)])
        original = snapshot(demo)
        with pytest.raises(db.Conflict):
            demo.transact(actions)
        assert snapshot(demo) == original


def test_transition_rejects_inconsistent_records(demo):
    from backend.app import claims
    assignment = call(demo, "demo-v1", CLAIM, BODY)
    aid = assignment["id"]
    actor = demo.get("USER#demo-v1")
    cases = [
        ("ASSIGNMENT#" + aid, "META", {"status": "in_transit"}),
        ("BUNDLE#B1", "META", {"activeAssignmentId": "someone-else"}),
        ("BUNDLE#B1", "META", {"status": "available"}),
        ("REQUEST#A-blanket", "META", {"allocated": 0}),
        ("REQUEST#A-blanket", "ACTIVE#" + aid, {"quantity": 1}),
    ]
    for pk, sk, changes in cases:
        old = demo.get(pk, sk)
        broken = revised(old, old["version"], **changes)
        demo.transact([db.put(broken, old)])
        for action in (["cancel"] if pk.startswith("REQUEST") else ["pickup", "cancel"]):
            with pytest.raises(db.Conflict):
                claims.transition(demo, actor, action, aid, VERSION)
        assert demo.get(pk, sk) == broken
        restored = revised(broken, broken["version"], **{k: old[k] for k in changes})
        demo.transact([db.put(restored, broken)])
        snapshot(demo)

    link = demo.get("REQUEST#A-blanket", "ACTIVE#" + aid)
    demo.transact([db.remove_link(link)])
    with pytest.raises(db.Conflict):
        claims.transition(demo, actor, "cancel", aid, VERSION)
    demo.transact([db.put({**link, "version": 1})])
    snapshot(demo)


def test_claim_requires_both_availability_and_no_pointer(demo):
    from backend.app import claims
    actor = demo.get("USER#demo-v1")
    for changes in ({"status": "reserved"}, {"activeAssignmentId": "orphan"}):
        old = demo.get("BUNDLE#B1")
        broken = revised(old, old["version"], **changes)
        demo.transact([db.put(broken, old)])
        with pytest.raises(db.Conflict):
            claims.claim(demo, actor, "B1", dict(BODY, expectedBundleVersion=broken["version"]))
        demo.transact([db.put({**old, "version": broken["version"] + 1}, broken)])
        snapshot(demo)


def test_revoke_between_authorization_and_commit(demo):
    from backend.app import claims
    ctx = {"authorizer": {"jwt": {"claims": {"sub": "demo-v1", "token_use": "access",
                                              "cognito:groups": ["volunteer"]}}}}
    before = snapshot(demo)

    def prepare(actor):
        plan = claims.claim(demo, actor, "B1", BODY)
        revoked = revised(actor, actor["version"], active=False)
        demo.transact([db.put(revoked, actor)])
        before[actor["pk"], actor["sk"]] = revoked
        return plan

    with pytest.raises(db.Conflict):
        demo.execute_once(ctx, "claim", "B1", "revoked", BODY, prepare)
    assert snapshot(demo) == before
