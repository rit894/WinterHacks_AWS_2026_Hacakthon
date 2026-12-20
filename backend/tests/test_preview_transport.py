"""Exercise the local-only, read-only RVVK transport on a disposable port."""
from http.client import HTTPConnection
import json
from pathlib import Path

import pytest

from local.local_api import HOST, ORIGIN
from local.planner_preview import preview


def test_preview_requires_local_flag(monkeypatch):
    monkeypatch.delenv("WARMROUTE_LOCAL", raising=False)
    with pytest.raises(ValueError), preview(0):
        pass


def test_planner_transport(monkeypatch):
    monkeypatch.setenv("WARMROUTE_LOCAL", "1")
    src = Path(__file__).parent / "fixtures/planner/fx_transit.json"
    board = json.loads(src.read_text(encoding="utf8"))["board"]
    data = json.dumps({"board": board, "assignmentId": "AS1"})
    with preview(0) as server:
        assert server.server_address[0] == HOST

        def call(method="POST", payload=data, origin=ORIGIN, path="/redistribute"):
            conn = HTTPConnection(HOST, server.server_port, timeout=15)
            try:
                conn.request(method, path, payload, {
                    "Content-Type": "application/json", "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                })
                response = conn.getresponse()
                assert response.getheader("Access-Control-Allow-Origin") == (ORIGIN if origin == ORIGIN else None)
                return response.status, response.read()
            finally:
                conn.close()

        assert call("OPTIONS", "")[0] == 204
        assert call(origin="http://localhost:9999")[0] == 403
        assert call(path="/assignments/AS1/reallocate")[0] == 404
        assert call(payload="{")[0] == 400
        assert call(payload=json.dumps({"board": {}, "assignmentId": "AS1"}))[0] == 400
        status, raw = call()
        assert status == 200
        proposal = json.loads(raw)
        assert proposal["status"] == "READY"
        stops = proposal["requestBody"]["stops"]
        assert {s["requestId"]: s["quantity"] for s in stops} == {"A-blanket": 20, "B-blanket": 30}
        board["requests"][1]["target"] = 10
        status, raw = call(payload=json.dumps({"board": board, "assignmentId": "AS1"}))
        assert status == 200
        assert json.loads(raw)["status"] == "INSUFFICIENT_CAPACITY"
        assert "requestBody" not in json.loads(raw)
