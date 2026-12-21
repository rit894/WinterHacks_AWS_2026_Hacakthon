"""Compare concurrent handler responses and durable state with both real serial orders."""
import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event, local
from uuid import uuid4

import pytest

from backend.app import database as db
from backend.app.inventory import revised
from backend.tests.test_change_need import A, PATCH
from backend.tests.test_operations import BODY, CLAIM, VERSION, call, demo, invoke, snapshot
from backend.tests.test_reallocate import COORD, plan, stop, transit
from backend.tests.test_receive import B, receive
from backend.tests.test_r6_randomized import Ledger, verify_concurrent_pair
from scripts.setup_local_db import local_store, setup


def canonical(before, after, responses):
    # Normalize ONLY generated IDs and wall-clock fields. Preserve associations.
    ids = {}
    for i, (status, body) in enumerate(responses):
        if status == 200 and "receipt" in body:
            ids.setdefault(body["receipt"]["id"], f"receipt-{i}")
        if status == 200 and body.get("status") == "reserved":
            ids.setdefault(body["id"], f"assignment-{i}")

    def normalize(value):
        if isinstance(value, dict):
            return {normalize(k): normalize(v) for k, v in value.items()
                    if k not in {"createdAt", "updatedAt", "occurredAt", "receivedAt", "pickedUpAt",
                                 "reservedAt", "cancelledAt", "expiresAt", "eventId"}}
        if isinstance(value, list):
            return [normalize(v) for v in value]
        if isinstance(value, str):
            for old, new in ids.items():
                value = value.replace(old, new)
        return value

    records = []
    for key, row in after.items():
        if row["entityType"] == "EVENT":
            row = dict(row, sk="event")
        records.append(json.dumps(normalize(row), sort_keys=True))
    for key, row in before.items():
        if row["entityType"] in {"EVENT", "IDEMP", "RECEIPT"}:
            assert after[key] == row
    return normalize(list(map(list, responses))), sorted(records)


def compare(store, monkeypatch, calls, wait_for_pickup=False, sync_tx=False):
    before = snapshot(store)
    pre_ledger = Ledger.from_rows(before.values())
    barrier, tx_barrier, picked, thread = Barrier(2), Barrier(2), Event(), local()

    def pause_after_request_read(**kwargs):
        # An overlapping pickup can commit before the demand query. Both may succeed.
        if wait_for_pickup and getattr(thread, "index", None) == 0:
            assert picked.wait(15)

    def pause_before_tx(**kwargs):
        if sync_tx and getattr(thread, "index", None) in (0, 1):
            tx_barrier.wait(15)

    store.client.meta.events.register("before-parameter-build.dynamodb.Query", pause_after_request_read)
    store.client.meta.events.register("before-parameter-build.dynamodb.TransactWriteItems", pause_before_tx)

    def worker(i):
        thread.index = i
        barrier.wait(10)
        try:
            return invoke(*calls[i])
        finally:
            if i == 1:
                picked.set()

    try:
        with ThreadPoolExecutor(2) as pool:
            responses = list(pool.map(worker, [0, 1]))
    finally:
        store.client.meta.events.unregister("before-parameter-build.dynamodb.Query", pause_after_request_read)
        store.client.meta.events.unregister("before-parameter-build.dynamodb.TransactWriteItems", pause_before_tx)

    after = snapshot(store)
    actual = canonical(before, after, responses)
    possible = []
    winner_only = {}
    for order in [(0, 1), (1, 0)]:
        clone = local_store(store.client.meta.endpoint_url, "warmroute-demo-" + uuid4().hex)
        setup(clone)
        with monkeypatch.context() as patch:
            for row in before.values():
                clone.client.put_item(TableName=clone.table, Item=db.encode(row))
            patch.setattr(db, "default_store", lambda: clone)
            results = [None, None]
            for step_num, i in enumerate(order):
                results[i] = invoke(*calls[i])
                state = snapshot(clone)
                if step_num == 0:
                    winner_only[i] = (results[i], state)
            possible.append(canonical(before, state, results))

    def retry_fn(retry_op):
        res = invoke(*retry_op)
        return res, list(snapshot(store).values())

    _, kind, _ = verify_concurrent_pair(pre_ledger, calls, responses, list(after.values()), retry_fn=retry_fn)
    print([c[1].split("/")[-1] for c in calls], [r[0] for r in responses], kind)
    if kind == "serial":
        assert actual in possible, (calls, responses, [p[0] for p in possible])
    else:
        winner_idx = next(i for i, (code, _) in enumerate(responses) if code == 200)
        loser_idx = 1 - winner_idx
        win_res, win_state = winner_only[winner_idx]
        expected_conflict = [None, None]
        expected_conflict[winner_idx] = win_res
        expected_conflict[loser_idx] = responses[loser_idx]
        assert actual == canonical(before, win_state, expected_conflict)
    return responses


@pytest.mark.parametrize("case", [
    "change_claim", "change_pickup", "change_receive", "move_receive", "move_change",
    "same_stop", "receive_cancel", "duplicate", "two_plans", "cancel_change", "finals",
    "removed_change", "duplicate_after_change", "shortage_claim", "shared_capacity",
    "change_change_shared",
])
def test_serial_orders(demo, monkeypatch, case):
    change = (A, PATCH, dict(target=20, expectedVersion=2))
    if case == "change_claim":
        pair = [(A, PATCH, dict(target=0, expectedVersion=1)), ("demo-v1", CLAIM, BODY)]
    elif case in {"change_pickup", "cancel_change", "shortage_claim"}:
        path = "/assignments/" + call(demo, "demo-v1", CLAIM, BODY)["id"]
        if case == "shortage_claim":
            call(demo, *change)
            gift = call(demo, COORD, "/bundles", dict(pointId="C1", quantity=4, item="blanket"))
            pair = [("demo-v2", "/bundles/" + gift["id"] + "/claim", dict(BODY, expectedRequestVersion=3)),
                    (A, PATCH, dict(target=5, expectedVersion=3))]
        else:
            pair = [change, ("demo-v1", path + "/pickup", VERSION) if case == "change_pickup"
                    else (COORD, path + "/cancel", VERSION)]
    else:
        path = transit(demo)
        move = (COORD, path + "/reallocate", plan(2, stop("A", 20, 2), stop("B", 30)))
        take = (A, path + "/receive", receive(2, 7), "receipt")
        final = (A, path + "/receive", receive(2, 50))
        pairs = {
            "change_receive": [change, take], "move_receive": [move, take],
            "move_change": [move, change], "same_stop": [take, (A, path + "/receive", receive(2, 9))],
            "receive_cancel": [take, (COORD, path + "/cancel", dict(expectedVersion=2))],
            "duplicate": [take, take], "finals": [final, final],
            "two_plans": [move, (COORD, path + "/reallocate", plan(2, stop("A", 30, 2), stop("B", 20)))],
        }
        if case == "duplicate_after_change":
            first = call(demo, *take)
            call(demo, A, PATCH, dict(target=30, expectedVersion=3))
            pair = [take, take]
        elif case == "removed_change":
            call(demo, B, "/requests/B-blanket", dict(target=50, expectedVersion=1))
            pair = [change, (COORD, path + "/reallocate", dict(plan(2, stop("B", 50, 2)), removedVersions={"A-blanket": 2}))]
        elif case == "shared_capacity":
            gift = call(demo, COORD, "/bundles", dict(pointId="C1", quantity=25, item="blanket"))
            req = call(demo, A, "/requests", dict(shelterId="A", item="blanket", target=25, urgency="normal"))
            other = call(demo, "demo-v2", "/bundles/" + gift["id"] + "/claim", dict(BODY, requestId=req["id"]))
            second = "/assignments/" + other["id"]
            call(demo, "demo-v2", second + "/pickup", VERSION)
            pair = [move, (COORD, second + "/reallocate", dict(plan(2, stop("B", 25)), removedVersions={req["id"]: 2}))]
        elif case == "change_change_shared":
            call(demo, *move)
            pair = [(A, PATCH, dict(target=10, expectedVersion=3)),
                    (B, "/requests/B-blanket", dict(target=10, expectedVersion=2))]
        else:
            pair = pairs[case]
    calls = [args if len(args) == 4 else (*args, "op-" + str(i)) for i, args in enumerate(pair)]
    results = compare(demo, monkeypatch, calls, case == "change_pickup", case == "change_change_shared")
    codes = sorted(r[0] for r in results)
    if case in {"duplicate", "duplicate_after_change"}:
        assert results[0] == results[1] and codes == [200, 200]
        if case == "duplicate_after_change":
            assert results[0][1] == first
    elif case == "change_pickup":
        assert codes == [200, 200]
    else:
        assert codes == [200, 409]


@pytest.mark.parametrize("changes", [dict(active=False), dict(shelterIds=["B"])])
def test_revocation_before_receipt_commit(demo, changes):
    path = transit(demo)
    before = snapshot(demo)
    user = demo.get("USER#" + A)
    new = revised(user, user["version"], **changes)
    ready, done = Event(), Event()

    def pause(params, **kwargs):
        if any("Put" in op and op["Put"]["Item"]["entityType"]["S"] == "RECEIPT"
               for op in params["TransactItems"]):
            ready.set()
            assert done.wait(15)

    demo.client.meta.events.register("before-parameter-build.dynamodb.TransactWriteItems", pause)
    with ThreadPoolExecutor(1) as pool:
        result = pool.submit(invoke, A, path + "/receive", receive(2, 3))
        assert ready.wait(15)
        demo.transact([db.put(new, user)])
        done.set()
        assert result.result()[0] == 409
    before[user["pk"], "META"] = new
    assert snapshot(demo) == before
    assert invoke(A, path + "/receive", receive(2, 3))[0] == 403
