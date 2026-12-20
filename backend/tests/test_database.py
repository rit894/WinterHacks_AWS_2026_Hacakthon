from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import Mock

import pytest
from botocore.exceptions import ClientError

from backend.app import auth, database as db
from backend.app.inventory import reconcile, revised
from scripts.seed_demo import seed


def context(actor):
    return {"authorizer": {"jwt": {"claims": {
        "sub": actor, "token_use": "access", "cognito:groups": "[volunteer]",
    }}}}


def reservation(store, user, bundle_id, request_id):
    """Test fixture for a whole-load write set. No HTTP operation is implemented."""
    bundle = store.get("BUNDLE#" + bundle_id)
    request = store.get("REQUEST#" + request_id)
    if bundle["status"] != "available":
        raise db.Conflict
    aid = "fixture-" + bundle_id
    quantity = bundle["quantity"]
    assignment = db.record("ASSIGNMENT#" + aid, "ASSIGNMENT", id=aid, bundleId=bundle_id,
                           volunteerId=user["sub"], item=bundle["item"], quantity=quantity,
                           status="reserved", deliveredQuantity=0, needsReview=False,
                           stops=[{"requestId": request_id, "quantity": quantity, "delivered": 0}])
    event = db.event(user["sub"], "claim", {"assignmentId": aid, "bundleId": bundle_id,
                     "requestId": request_id}, {"quantity": quantity}, {"bundle": 1, "request": 1},
                     {"bundle": 2, "request": 2, "assignment": 1})
    return [
        db.put(revised(bundle, 1, status="reserved", activeAssignmentId=aid), bundle),
        db.put(revised(request, 1, allocated=quantity), request),
        db.put(assignment), db.put(db.commitment(request_id, aid, quantity)), db.put(event),
    ], {"id": aid}


def test_parallel_independent_claim_write_sets(store):
    seed(store)
    directory = store.get(db.DIRECTORY)
    second = db.record("BUNDLE#other", "BUNDLE", id="other", status="available", item="blanket",
                       pointId="C1", quantity=30, deliveredQuantity=0)
    updated = revised(directory, 1, bundleIds=["B1", "other"])
    store.transact([db.put(updated, directory), db.put(second)])
    barrier = Barrier(2)

    def claim(actor, bid, rid):
        def prepare(user):
            result = reservation(store, user, bid, rid)
            barrier.wait(timeout=10)
            return result
        return store.execute_once(context(actor), "claim", bid, "attempt", {"requestId": rid}, prepare)

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(claim, "demo-v1", "B1", "A-blanket")
        other = pool.submit(claim, "demo-v2", "other", "B-blanket")
        assert first.result()[0] == other.result()[0] == 200
    assert store.get(db.DIRECTORY) == updated
    snapshot = store.board_snapshot("demo-v1")
    links = [link for rid in updated["requestIds"] for link in store.query("REQUEST#" + rid, "ACTIVE#")]
    assert reconcile([*snapshot.values(), *links])["blanket"]["reserved"] == 80
    assert snapshot["BUNDLE#other"]["version"] == 2
    assert snapshot["ASSIGNMENT#fixture-other"]["volunteerId"] == "demo-v2"
    assert len(list(store.query("EVENT#ASSIGNMENT#fixture-other", ""))) == 1


def test_authenticated_replay_before_transition_guard(store):
    seed(store)
    actor = context("demo-v1")
    args = ("claim", "B1", "same", {"a": 1, "b": 2})
    result = store.execute_once(actor, *args, lambda user: reservation(store, user, "B1", "A-blanket"))
    assert store.get("BUNDLE#B1")["status"] == "reserved"
    unexpected = Mock(side_effect=AssertionError("Rechecked transition"))
    assert store.execute_once(actor, *args[:3], {"b": 2, "a": 1}, unexpected) == result
    with pytest.raises(db.Conflict):
        store.execute_once(actor, *args[:3], {"a": 2}, unexpected)
    with pytest.raises(auth.Unauthenticated):
        store.execute_once({}, *args, unexpected)
    for sub, action, resource in [("demo-v2", "claim", "B1"), ("demo-v1", "pickup", "B1"),
                                   ("demo-v1", "claim", "other")]:
        prepare = Mock(side_effect=db.Conflict)
        with pytest.raises(db.Conflict):
            store.execute_once(context(sub), action, resource, *args[2:], prepare)
        prepare.assert_called_once()
    user = store.get("USER#demo-v1")
    store.transact([db.put(revised(user, 1, active=False), user)])
    with pytest.raises(auth.Forbidden):
        store.execute_once(actor, *args, unexpected)


def test_expiry_ignores_delayed_ttl(store):
    seed(store)
    start = 2_000_000_000
    args = (context("demo-v1"), "claim", "test", "key", {})
    prepare = Mock(side_effect=[([], {"value": 1}), ([], {"value": 2})])
    for age, expected in [(0, 1), (604799, 1), (604800, 2)]:
        assert store.execute_once(*args, prepare, clock=lambda: start + age) == (200, {"value": expected})
    assert prepare.call_count == 2


def test_concurrent_same_key(store):
    seed(store)
    barrier = Barrier(2)

    def attempt(value):
        def prepare(user):
            barrier.wait(timeout=10)
            return [db.put(db.record("PLACE#" + value, "PLACE"))], {"winner": value}
        return store.execute_once(context("demo-v1"), "claim", "race", "key", {}, prepare)

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(attempt, ["one", "two"]))
    assert results[0] == results[1]
    assert sum(store.get("PLACE#" + value) is not None for value in ("one", "two")) == 1


def test_immutable_and_transaction_rollback(store):
    receipt = db.receipt("assignment", "request", "bundle", "shelter", "manager", "jacket", 3)
    event = db.event("manager", "receive", {"assignmentId": "assignment"}, {"quantity": 3},
                     {"assignment": 1}, {"assignment": 2})
    store.transact([db.put(receipt), db.put(event)])
    for row in (receipt, event):
        assert store.get(row["pk"], row["sk"]) == row
        with pytest.raises(db.Conflict, match="Refresh"):
            store.transact([db.put(row), db.put(db.record("PLACE#rollback", "PLACE"))])
        assert store.get("PLACE#rollback") is None
        with pytest.raises(ValueError):
            db.put(revised(row, 1), row)


def test_stale_write(store):
    seed(store)
    request = store.get("REQUEST#B-blanket")
    action = db.put(revised(request, 1, target=0), request)
    store.transact([action])
    with pytest.raises(db.Conflict):
        store.transact([action])
    assert store.get(request["pk"])["version"] == 2


def test_real_service_error_is_sanitized(store):
    missing = db.Store(store.client, "warmroute-demo-missing")
    with pytest.raises(db.Unavailable) as failure:
        missing.transact([db.put(db.record("PLACE#example", "PLACE"))])
    assert failure.value.status == 503
    assert "missing" not in str(failure.value)


def test_simulated_conflict_retry_and_exhaustion():
    error = ClientError({"Error": {"Code": "TransactionCanceledException"},
                         "CancellationReasons": [{"Code": "TransactionConflict"}]}, "TransactWriteItems")
    client = Mock()
    store = db.Store(client, "test")
    actions = [db.put(db.record("PLACE#retry", "PLACE"))]
    client.transact_write_items.side_effect = [error, {}]
    store.transact(actions)
    assert client.transact_write_items.call_count == 2
    client.reset_mock()
    client.transact_write_items.side_effect = error
    with pytest.raises(db.Unavailable):
        store.transact(actions)
    assert client.transact_write_items.call_count == 4


def test_preflight_bounds():
    action = db.put(db.record("PLACE#one", "PLACE"))
    with pytest.raises(ValueError, match="Duplicate"):
        db.checked_actions("test", [action, action])
    with pytest.raises(ValueError, match="32 KiB"):
        db.checked_actions("test", [db.put(db.record("PLACE#one", "PLACE", data="x" * 32768))])
    for kind in ("REQUEST", "ASSIGNMENT"):
        with pytest.raises(ValueError, match="affected"):
            db.checked_actions("test", [db.guard(db.record(f"{kind}#{i}", kind)) for i in range(31)])
    with pytest.raises(ValueError, match="capacity"):
        db.board_keys({"placeIds": list(range(81)), "bundleIds": [], "requestIds": []})
