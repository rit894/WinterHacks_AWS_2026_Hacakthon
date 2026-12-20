"""I04 runs only in a combined planner/backend checkout with the local store fixture."""
import json
from threading import Thread
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from uuid import uuid4

import pytest

from backend.algorithms import materialize_claim_body, recommend_claims, validate_snapshot


def test_i04_retry_same_claim_after_transient_conflict(request, monkeypatch):
    from importlib.util import find_spec
    if find_spec("backend.app") is None:
        pytest.skip("requires the rith backend and local DynamoDB fixture")
    from botocore.exceptions import ClientError
    from local import local_api
    from scripts.seed_demo import seed

    store = request.getfixturevalue("store")
    seed(store)
    monkeypatch.setenv("WARMROUTE_LOCAL", "1")
    monkeypatch.setattr(local_api, "local_store", lambda endpoint, table: store)
    attempts = []
    original = store.client.transact_write_items

    def inject(**kwargs):
        attempts.append(kwargs["ClientRequestToken"])
        if len(attempts) <= 4:
            raise ClientError({"Error": {"Code": "TransactionConflictException"}}, "TransactWriteItems")
        return original(**kwargs)

    monkeypatch.setattr(store.client, "transact_write_items", inject)
    with local_api.server(store.client.meta.endpoint_url, store.table, port=0) as api:
        thread = Thread(target=api.serve_forever)
        thread.start()
        try:
            base = f"http://127.0.0.1:{api.server_port}"
            def board():
                req = Request(base + "/board", headers={"X-Demo-User": "demo-coordinator"})
                with urlopen(req, timeout=10) as response:
                    return json.load(response)
            before = board()
            snap = validate_snapshot(before, scope="coordinator").snapshot
            candidate = recommend_claims(snap).perBundle[0][1][0]
            payload = json.dumps(materialize_claim_body(candidate)).encode()
            headers = {"X-Demo-User": "demo-volunteer-1", "Content-Type": "application/json",
                       "Idempotency-Key": uuid4().hex}
            def submit():
                with urlopen(Request(base + "/bundles/B1/claim", payload, headers), timeout=10) as res:
                    assert res.status == 200
                    return json.load(res)
            with pytest.raises(HTTPError) as err:
                submit()
            assert err.value.code == 503
            err.value.close()
            assert len(attempts) == 4 and len(set(attempts)) == 1
            assert board() == before
            success = submit()
            after = board()
            assert len(after["assignments"]) == 1 and after["assignments"][0]["id"] == success["id"]
            assert submit() == success
            assert board() == after and len(attempts) == 5
        finally:
            api.shutdown()
            thread.join(10)
            assert not thread.is_alive()
