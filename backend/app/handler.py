"""Dispatch API Gateway HTTP API payload format 2.0 events."""

import json
import re

if __package__:
    from . import api, auth, claims, database, delivery, donations, requests
else:
    import api, auth, claims, database, delivery, donations, requests  # SAM packages backend/app as the Lambda root.


ROUTES = (
    (re.compile(r"/board"), "GET", "board"),
    (re.compile(r"/bundles"), "POST", "donate"),
    (re.compile(r"/requests"), "POST", "create_request"),
    (re.compile(r"/requests/([^/]+)"), "PATCH", "change_need"),
    (re.compile(r"/bundles/([^/]+)/claim"), "POST", "claim"),
    (re.compile(r"/assignments/([^/]+)/pickup"), "POST", "pickup"),
    (re.compile(r"/assignments/([^/]+)/cancel"), "POST", "cancel"),
    (re.compile(r"/assignments/([^/]+)/reallocate"), "POST", "reallocate"),
    (re.compile(r"/assignments/([^/]+)/receive"), "POST", "receive"),
)


def error_response(status, code, message, headers=None):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", **(headers or {})},
        "body": json.dumps({"code": code, "message": message}),
    }


def success(body):
    return {"statusCode": 200, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(body)}


def unique_fields(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError
    return dict(pairs)


def write(event, context, action, resource_id):
    headers = event.get("headers") or {}
    if not isinstance(headers, dict):
        raise ValueError
    keys = [v for k, v in headers.items() if k.lower() == "idempotency-key"]
    if len(keys) != 1 or not isinstance(keys[0], str) or not keys[0].strip():
        raise ValueError
    raw = event.get("body")
    if not isinstance(raw, str):
        raise ValueError
    payload = api.parse_fields(action, json.loads(raw, object_pairs_hook=unique_fields))
    store = database.default_store()

    def prepare(user):
        if action == "receive":
            return delivery.receive(store, user, resource_id, payload)
        if action == "reallocate":
            return delivery.reallocate(store, user, resource_id, payload)
        if action == "change_need":
            return requests.change_need(store, user, resource_id, payload)
        if action == "claim":
            return claims.claim(store, user, resource_id, payload)
        if action in {"pickup", "cancel"}:
            return claims.transition(store, user, action, resource_id, payload)
        return donations.register(store, user, action, payload)

    _, body = store.execute_once(context, action, resource_id or "collection", keys[0], payload, prepare)
    return success(body)


def handler(event, _context):
    context = event.get("requestContext") if isinstance(event, dict) else None
    http = context.get("http") if isinstance(context, dict) else None
    method = http.get("method") if isinstance(http, dict) else None
    path = event.get("rawPath") if isinstance(event, dict) else None
    if not isinstance(method, str) or not isinstance(path, str):
        return error_response(400, "invalid_request", "The HTTP request event is invalid.")

    for pattern, allowed, action in ROUTES:
        match = pattern.fullmatch(path)
        if not match:
            continue
        if method != allowed:
            return error_response(405, "method_not_allowed", "Method not allowed.", {"Allow": allowed})
        resource_id = match.group(1) if match.lastindex else None
        try:
            if resource_id and len(resource_id.encode()) > 512:
                raise ValueError
            user = auth.authorize(context, action, resource_id, event.get("body"))
            if action == "board":
                return success(api.board(database.default_store(), user))
            return write(event, context, action, resource_id)
        except database.Missing:
            return error_response(404, "not_found", "Resource not found.")
        except database.Shortage as error:
            return error_response(409, "conflict", f"Plan exceeds capacity by {error.amount} units. Refresh and revise.")
        except database.Conflict:
            return error_response(409, "conflict", database.Conflict.message)
        except database.Capacity:
            return error_response(409, "capacity", "Limit reached. Refresh and contact a coordinator for manual review.")
        except auth.Unauthenticated:
            return error_response(401, "unauthorized", "A valid access token is required.")
        except auth.Forbidden:
            return error_response(403, "forbidden", "Permission denied.")
        except ValueError:
            return error_response(400, "invalid_request", "Check input fields and Idempotency-Key.")
        except Exception:
            return error_response(503, "unavailable", database.Unavailable.message)
    return error_response(404, "not_found", "The requested route was not found.")
