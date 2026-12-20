"""Authorize requests using API Gateway claims and server-owned records."""

import json
if __package__:
    from .database import Missing, read_record
else:
    from database import Missing, read_record


ROLES = {"coordinator", "volunteer", "shelter_manager"}
PERMISSIONS = {
    "board": ROLES,
    "donate": {"coordinator"},
    "create_request": {"shelter_manager"},
    "change_need": {"shelter_manager"},
    "claim": {"volunteer"},
    "pickup": {"volunteer"},
    "cancel": {"volunteer", "coordinator"},
    "reallocate": {"coordinator"},
    "receive": {"shelter_manager"},
}


class Forbidden(Exception):
    """The caller has no permission for this operation."""


class Unauthenticated(Exception):
    """Verified access-token identity is missing or invalid."""


def _single_group(groups):
    # API Gateway can flatten Cognito's list to a string.
    if isinstance(groups, str):
        groups = groups.strip()
        if groups.startswith("[") and groups.endswith("]"):
            try:
                groups = json.loads(groups)
            except ValueError:
                groups = groups[1:-1].split()
        else:
            groups = groups.split()
    if not isinstance(groups, list) or len(groups) != 1:
        raise Forbidden
    role = groups[0]
    if not isinstance(role, str) or role not in ROLES:
        raise Forbidden
    return role


def _required_id(value):
    return isinstance(value, str) and bool(value) and value.strip() == value


def _identity(context):
    claims = context
    for field in ("authorizer", "jwt", "claims"):
        claims = claims.get(field) if isinstance(claims, dict) else None
    if not isinstance(claims, dict) or claims.get("token_use") != "access":
        raise Unauthenticated
    subject = claims.get("sub")
    if not _required_id(subject):
        raise Unauthenticated
    return subject, _single_group(claims.get("cognito:groups"))


def _shelter_for(action, resource_id, body):
    if action == "create_request":
        return body.get("shelterId")
    if action == "receive":
        assignment = read_record(f"ASSIGNMENT#{resource_id}")
        request_id = body.get("requestId")
        stops = assignment.get("stops") if assignment else None
        if not _required_id(request_id) or not isinstance(stops, list):
            raise Forbidden
        if not any(isinstance(stop, dict) and stop.get("requestId") == request_id for stop in stops):
            raise Forbidden
        resource_id = request_id
    request = read_record(f"REQUEST#{resource_id}")
    return request.get("shelterId") if request else None


def verified_user(context, action, reader=None):
    subject, role = _identity(context)
    if role not in PERMISSIONS[action]:
        raise Forbidden
    user = (reader or read_record)(f"USER#{subject}")
    if (not user or user.get("sub") != subject or user.get("active") is not True
            or user.get("role") != role):
        raise Forbidden
    return user


def require_owner(user, assignment):
    if user["role"] == "volunteer" and assignment["volunteerId"] != user["sub"]:
        raise Forbidden


def authorize(context, action, resource_id, raw_body):
    user = verified_user(context, action)
    role = user["role"]

    if action in {"pickup", "cancel"} and role == "volunteer":
        assignment = read_record(f"ASSIGNMENT#{resource_id}")
        if not assignment:
            raise Missing
        require_owner(user, assignment)

    if action in {"create_request", "change_need", "receive"}:
        body = {}
        if action in {"create_request", "receive"}:
            body = json.loads(raw_body) if isinstance(raw_body, str) else None
            if not isinstance(body, dict):
                raise ValueError
        shelter = _shelter_for(action, resource_id, body)
        if action == "create_request" and not _required_id(shelter):
            raise ValueError
        allowed = user.get("shelterIds")
        if not _required_id(shelter) or not isinstance(allowed, list) or shelter not in allowed:
            raise Forbidden
    return user
