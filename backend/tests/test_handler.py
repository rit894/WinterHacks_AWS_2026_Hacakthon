import copy
import json
import socket
from pathlib import Path

import pytest

from backend.app import auth, database
from backend.app.handler import handler


ROOT = Path(__file__).resolve().parents[2]
DRAFT = json.loads((ROOT / "openapi.yaml").read_text(encoding="utf-8").split("\n", 1)[1])
OPERATIONS = [
    (method.upper(), path.replace("{id}", "example-id"))
    for path, methods in DRAFT["paths"].items()
    for method in methods
]


def event_for(method, path, role=None):
    event = {
        "version": "2.0",
        "rawPath": path,
        "requestContext": {"http": {"method": method, "path": path}},
        "body": json.dumps({"shelterId": "home", "requestId": "example-id"}),
    }
    if role:
        claims = {"sub": "actor", "token_use": "access", "cognito:groups": [role]}
        event["requestContext"]["authorizer"] = {"jwt": {"claims": claims}}
    return event


@pytest.fixture
def records(monkeypatch):
    items = {
        "USER#actor": {"sub": "actor", "role": "volunteer", "active": True, "shelterIds": ["home"]},
        "REQUEST#example-id": {"shelterId": "home"},
        "ASSIGNMENT#example-id": {
            "volunteerId": "actor",
            "stops": [{"requestId": "example-id"}],
        },
    }
    class LocalTable:
        def get_item(self, *, TableName, Key, ConsistentRead):
            assert TableName == "test"
            assert ConsistentRead is True
            assert Key["sk"] == {"S": "META"}
            item = items.get(Key["pk"]["S"])
            return {"Item": database.encode(item)} if item else {}

    monkeypatch.setattr(database, "default_store", lambda: database.Store(LocalTable(), "test"))
    monkeypatch.setattr(database.Store, "board_snapshot",
                        lambda self, subject: {"USER#actor": items["USER#actor"]})
    items["USER#actor"]["entityType"] = "USER"
    return items


@pytest.fixture(autouse=True)
def deny_network(monkeypatch):
    def unexpected_connection(*_args, **_kwargs):
        pytest.fail("A stub attempted a network connection")

    monkeypatch.setattr(socket.socket, "connect", unexpected_connection)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_connection)


def assert_error(response, status, code):
    assert response["statusCode"] == status
    assert response["headers"]["Content-Type"] == "application/json"
    body = json.loads(response["body"])
    assert body.keys() == {"code", "message"}
    assert body["code"] == code
    assert isinstance(body["message"], str) and body["message"]


@pytest.mark.parametrize(("method", "path"), OPERATIONS)
def test_draft_route_requires_claims(method, path, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    event = event_for(method, path)
    original = copy.deepcopy(event)
    assert_error(handler(event, None), 401, "unauthorized")
    assert event == original
    assert list(tmp_path.iterdir()) == []


ALLOWED = {
    "/board": {"volunteer", "coordinator", "shelter_manager"},
    "/bundles": {"coordinator"},
    "/requests": {"shelter_manager"},
    "/requests/example-id": {"shelter_manager"},
    "/bundles/example-id/claim": {"volunteer"},
    "/assignments/example-id/pickup": {"volunteer"},
    "/assignments/example-id/cancel": {"volunteer", "coordinator"},
    "/assignments/example-id/reallocate": {"coordinator"},
    "/assignments/example-id/receive": {"shelter_manager"},
}


@pytest.mark.parametrize(("method", "path"), OPERATIONS)
@pytest.mark.parametrize("role", ["volunteer", "coordinator", "shelter_manager"])
def test_permission_matrix(method, path, role, records, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    records["USER#actor"]["role"] = role
    event = event_for(method, path, role)
    original = copy.deepcopy((event, records))
    response = handler(event, None)
    if path == "/board":
        assert response["statusCode"] == 200
    elif role in ALLOWED[path]:
        assert_error(response, 400, "invalid_request")
    else:
        assert_error(response, 403, "forbidden")
    assert (event, records) == original
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("groups", ["volunteer", " [volunteer] ", '["volunteer"]', " volunteer "])
def test_gateway_string_group(groups, records):
    event = event_for("GET", "/board", "volunteer")
    event["requestContext"]["authorizer"]["jwt"]["claims"]["cognito:groups"] = groups
    assert handler(event, None)["statusCode"] == 200


@pytest.mark.parametrize("groups", [
    None, [], "", "[]", ["unknown"], ["volunteer", "volunteer"], ["volunteer", "coordinator"],
    "volunteer coordinator", "[volunteer coordinator]", "[volunteer,coordinator]",
    '["volunteer","unknown"]', "[volunteer", [None], [["volunteer"]], {"role": "volunteer"},
])
def test_ambiguous_or_unknown_groups(groups, records):
    event = event_for("GET", "/board", "volunteer")
    claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
    if groups is None:
        del claims["cognito:groups"]
    else:
        claims["cognito:groups"] = groups
    assert_error(handler(event, None), 403, "forbidden")


@pytest.mark.parametrize("field,value", [
    ("sub", None), ("sub", ""), ("sub", " "), ("sub", 12),
    ("token_use", "id"), ("token_use", None), ("token_use", "refresh"),
])
def test_invalid_identity_or_token_type(field, value, records):
    event = event_for("GET", "/board", "volunteer")
    claims = event["requestContext"]["authorizer"]["jwt"]["claims"]
    if value is None:
        del claims[field]
    else:
        claims[field] = value
    assert_error(handler(event, None), 401, "unauthorized")


@pytest.mark.parametrize("user", [
    None, {"role": "volunteer"}, {"role": "volunteer", "active": False},
    {"role": "volunteer", "active": "true"}, {"role": "coordinator", "active": True},
])
def test_missing_inactive_or_mismatched_user(user, records):
    records["USER#actor"] = user
    assert_error(handler(event_for("GET", "/board", "volunteer"), None), 403, "forbidden")


@pytest.mark.parametrize("operation", ["pickup", "cancel"])
def test_wrong_volunteer_cannot_impersonate_owner(operation, records):
    records["ASSIGNMENT#example-id"]["volunteerId"] = "owner"
    event = event_for("POST", f"/assignments/example-id/{operation}", "volunteer")
    event["headers"] = {"X-User-Id": "owner", "X-Role": "coordinator"}
    event["queryStringParameters"] = {"sub": "owner"}
    event["body"] = json.dumps({"sub": "owner", "volunteerId": "owner", "role": "coordinator"})
    assert_error(handler(event, None), 403, "forbidden")


@pytest.mark.parametrize("method,path", [
    ("POST", "/requests"), ("PATCH", "/requests/example-id"),
    ("POST", "/assignments/example-id/receive"),
])
def test_wrong_shelter_or_spoofed_shelter(method, path, records):
    records["USER#actor"]["role"] = "shelter_manager"
    event = event_for(method, path, "shelter_manager")
    if path == "/requests":
        event["body"] = json.dumps({"shelterId": "other"})
    else:
        records["REQUEST#example-id"]["shelterId"] = "other"
    assert_error(handler(event, None), 403, "forbidden")


def test_receipt_requires_matching_assignment_stop(records):
    records["USER#actor"]["role"] = "shelter_manager"
    records["ASSIGNMENT#example-id"]["stops"] = [{"requestId": "different"}]
    event = event_for("POST", "/assignments/example-id/receive", "shelter_manager")
    assert_error(handler(event, None), 403, "forbidden")


def test_coordinator_can_cancel_another_users_assignment(records):
    records["USER#actor"]["role"] = "coordinator"
    records["ASSIGNMENT#example-id"]["volunteerId"] = "other"
    event = event_for("POST", "/assignments/example-id/cancel", "coordinator")
    event["requestContext"]["authorizer"]["jwt"]["claims"]["cognito:groups"] = "[coordinator]"
    assert_error(handler(event, None), 400, "invalid_request")


def test_body_cannot_supply_missing_claims(records):
    event = event_for("GET", "/board")
    event["body"] = json.dumps({"sub": "actor", "role": "volunteer", "token_use": "access"})
    assert_error(handler(event, None), 401, "unauthorized")


@pytest.mark.parametrize("body", ["{", "[]", "null"])
def test_invalid_shelter_payload(records, body):
    records["USER#actor"]["role"] = "shelter_manager"
    event = event_for("POST", "/requests", "shelter_manager")
    event["body"] = body
    assert_error(handler(event, None), 400, "invalid_request")


def test_safe_failure_hides_sensitive_data(monkeypatch, capsys, caplog):
    def unavailable(_key):
        raise RuntimeError("private-diagnostic")

    monkeypatch.setattr(auth, "read_record", unavailable)
    event = event_for("GET", "/board", "volunteer")
    event["headers"] = {"Authorization": "Bearer private-header"}
    event["requestContext"]["authorizer"]["jwt"]["claims"]["sub"] = "private-subject"
    response = handler(event, None)
    assert_error(response, 503, "unavailable")
    captured = capsys.readouterr()
    output = json.dumps(response) + caplog.text + captured.out + captured.err
    assert "private-" not in output
    assert "Traceback" not in output


@pytest.mark.parametrize(("allowed_method", "path"), OPERATIONS)
def test_known_path_with_wrong_method_returns_allow_header(allowed_method, path):
    response = handler(event_for("DELETE", path), None)
    assert_error(response, 405, "method_not_allowed")
    assert response["headers"]["Allow"] == allowed_method


@pytest.mark.parametrize("path", ["/health", "/requests/", "/assignments//pickup", "/board/extra"])
def test_unknown_path_returns_404(path):
    assert_error(handler(event_for("GET", path), None), 404, "not_found")


def test_malformed_event_returns_safe_json():
    assert_error(handler({"requestContext": {"http": None}}, None), 400, "invalid_request")
