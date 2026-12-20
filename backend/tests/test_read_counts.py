"""Measure application reads, excluding test setup and reconciliation scans."""
import json
from collections import Counter

import pytest

from backend.app import database as db
from backend.app.inventory import revised
from backend.tests.test_change_need import A
from backend.tests.test_operations import demo, invoke, snapshot
from backend.tests.test_reallocate import COORD, plan, transit
from backend.tests.test_receive import receive


@pytest.mark.parametrize("count", [1, 10, 30])
def test_destination_reads(demo, count):
    path = transit(demo)
    ids = ["extra-" + str(i) for i in range(count - 1)]
    directory = demo.get(db.DIRECTORY)
    demo.transact([db.put(revised(directory, 1, requestIds=directory["requestIds"] + ids), directory),
                   *[db.put(db.record("REQUEST#" + rid, "REQUEST", id=rid, item="blanket", shelterId="B",
                                      urgency="normal", allocated=0, delivered=0, target=1)) for rid in ids]])
    stops = [dict(requestId="A-blanket", quantity=50-len(ids), expectedRequestVersion=2)]
    stops.extend(dict(requestId=rid, quantity=1, expectedRequestVersion=1) for rid in ids)
    reads = Counter()
    sizes = []

    def capture(model, params, **kwargs):
        if model.name in {"TransactGetItems", "GetItem", "Query"}:
            reads[model.name] += 1
        if model.name == "TransactGetItems":
            sizes.append(len(params["TransactItems"]))

    demo.client.meta.events.register("before-parameter-build.dynamodb.*", capture)
    def measure(parsed, **kwargs):
        payload = json.dumps(parsed["Responses"], separators=(",", ":")).encode()
        print("TransactGetItems response", len(parsed["Responses"]), "items", len(payload), "bytes")
        assert len(payload) < 4 * 1024**2

    demo.client.meta.events.register("after-call.dynamodb.TransactGetItems", measure)
    for args, expected, size in [
        ((COORD, path + "/reallocate", plan(2, *stops)), 4, 2*count + 1),
        ((A, path + "/receive", receive(3, 1)), 6, count + 2),
    ]:
        reads.clear()
        sizes.clear()
        code, body = invoke(*args)
        assert code == 200, body
        assert reads == {"GetItem": expected, "TransactGetItems": 1}
        assert sizes == [size]
        print(args[1].split("/")[-1], count, dict(reads), sizes)
        snapshot(demo)
