from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from threading import Barrier, Thread
from uuid import uuid4

import pytest

from backend.app import database
from backend.tests.test_operations import CLAIM, BODY, snapshot
from local import local_api
from scripts import demo_run
from scripts.seed_demo import seed


@pytest.fixture
def http(store, monkeypatch):
    seed(store)
    monkeypatch.setenv("WARMROUTE_LOCAL", "1")
    previous = database.default_store
    with local_api.server(store.client.meta.endpoint_url, store.table, port=0) as api:
        thread = Thread(target=api.serve_forever)
        thread.start()
        try:
            yield api.server_port
        finally:
            api.shutdown()
            thread.join(10)
            assert not thread.is_alive()
    assert database.default_store is previous


def request(port, user=None, method="GET", path="/board", body=None, **headers):
    if user:
        headers["X-Demo-User"] = user
    if isinstance(body, dict):
        headers["Content-Type"] = "application/json"
        headers["Idempotency-Key"] = uuid4().hex
        body = json.dumps(body)
    client = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        client.request(method, path, body=body, headers=headers)
        response = client.getresponse()
        data = response.read()
        if response.status != 204:
            assert response.headers["Content-Type"] == "application/json"
            data = json.loads(data)
        if response.status >= 400:
            assert set(data) == {"code", "message"}
            assert all(t not in str(data) for t in ("Traceback", "cognito:groups", "token_use", "private"))
        return response.status, data, response.headers
    finally:
        client.close()


def test_refuse_start(monkeypatch):
    for mode in ("", "0", "true"):
        monkeypatch.setenv("WARMROUTE_LOCAL", mode)
        with pytest.raises(ValueError), local_api.server(local_api.ENDPOINT, port=0):
            pytest.fail("accepted invalid mode")
    monkeypatch.setenv("WARMROUTE_LOCAL", "1")
    for host in ("0.0.0.0", "localhost", "::", "192.0.2.1"):
        with pytest.raises(ValueError), local_api.server(local_api.ENDPOINT, host=host, port=0):
            pytest.fail("unsafe bind")
    for endpoint in ("https://example.invalid", "http://192.0.2.1:8000", "http://localhost@evil.invalid:8000"):
        with pytest.raises(ValueError), local_api.server(endpoint, port=0):
            pytest.fail("unsafe database")


def test_roles_and_safe_errors(http, monkeypatch, capsys):
    for user in (None, "private", "demo-v1"):
        assert request(http, user, Authorization="private")[0] == 401
    for user, (_, role) in local_api.USERS.items():
        status, board, headers = request(http, user, Origin=local_api.ORIGIN)
        assert headers["Access-Control-Allow-Origin"] == local_api.ORIGIN
        assert status == 200
        if role == "shelter_manager":
            assert not board["bundles"]
            assert [r["shelterId"] for r in board["requests"]] == [user[-1].upper()]
        else:
            assert len(board["bundles"]) == 1 and len(board["requests"]) == 2
    assert request(http, "demo-coordinator", "POST", CLAIM, BODY)[0] == 403
    assert request(http, "demo-volunteer-1", "POST", CLAIM, b"\xff")[0] == 400
    assert request(http, "demo-coordinator", path="/private")[0] == 404
    assert request(http, "demo-coordinator", "POST")[0] == 405

    def broken(*args):
        raise RuntimeError("private", args)

    monkeypatch.setattr(local_api, "handler", broken)
    assert request(http, "demo-coordinator")[0] == 503
    assert "private" not in capsys.readouterr().err


def test_preflight(http):
    headers = {"Access-Control-Request-Method": "PATCH",
               "Access-Control-Request-Headers": "content-type, X-Demo-User, idempotency-key, authorization"}
    status, _, reply = request(http, method="OPTIONS", Origin=local_api.ORIGIN, **headers)
    assert status == 204 and reply["Access-Control-Allow-Origin"] == "http://localhost:5173"
    assert reply["Access-Control-Allow-Methods"] == "GET, POST, PATCH, OPTIONS"
    assert reply["Access-Control-Allow-Headers"] == "Authorization, Content-Type, Idempotency-Key, X-Demo-User"
    for origin in ("null", "http://localhost:5174", "https://example.invalid"):
        status, _, reply = request(http, method="OPTIONS", Origin=origin, **headers)
        assert status == 403 and "Access-Control-Allow-Origin" not in reply
        assert request(http, "demo-coordinator", Origin=origin)[0] == 403
    for name, value in [("Method", "DELETE"), ("Headers", "X-Role")]:
        bad = {**headers, "Access-Control-Request-" + name: value}
        assert request(http, method="OPTIONS", Origin=local_api.ORIGIN, **bad)[0] == 403


def test_scripted_demo_over_http(http, store, capsys):
    demo_run.run(http, demo_run.ROOT / "examples/demo_sequence.json")
    output = capsys.readouterr().out
    assert "needsReview=true" in output and "Replay unchanged" in output
    rows = snapshot(store)
    receipts = [row for row in rows.values() if row["entityType"] == "RECEIPT"]
    assert len(receipts) == 2
    assert sum(r["quantity"] for r in receipts) == rows["BUNDLE#B1", "META"]["quantity"]
    assert not any(row["entityType"] == "ACTIVE" for row in rows.values())
    with pytest.raises(RuntimeError):
        demo_run.run(http, demo_run.ROOT / "examples/demo_sequence.json")
    assert snapshot(store) == rows


def test_http_claim_races(http, store):
    with ThreadPoolExecutor(2) as pool:
        for i in range(20):
            barrier = Barrier(2)
            payload = dict(BODY, expectedBundleVersion=2*i+1, expectedRequestVersion=2*i+1)

            def claim(actor):
                barrier.wait(10)
                return request(http, actor, "POST", CLAIM, payload)

            results = list(pool.map(claim, ["demo-volunteer-1", "demo-volunteer-2"]))
            assert sorted(r[0] for r in results) == [200, 409]
            winner = next(body for status, body, _ in results if status == 200)
            rows = snapshot(store)
            assert [r["id"] for r in rows.values() if r["entityType"] == "ASSIGNMENT"
                    and r["status"] == "reserved"] == [winner["id"]]
            assert rows["REQUEST#A-blanket", "META"]["allocated"] == rows["BUNDLE#B1", "META"]["quantity"]
            assert request(http, "demo-coordinator", "POST", "/assignments/" + winner["id"] + "/cancel",
                           {"expectedVersion": winner["version"]})[0] == 200
            assert snapshot(store)["BUNDLE#B1", "META"]["status"] == "available"
    print("20 HTTP claim races: one 200, one 409 each, inventory reconciled")
