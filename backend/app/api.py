"""Draft wire projections. Explicit allowlists keep storage attributes private."""

if __package__:
    from . import auth
else:
    import auth


FIELDS = {
    "PLACE": ("id", "name", "role"),
    "BUNDLE": ("id", "pointId", "item", "quantity", "status", "version"),
    "REQUEST": ("id", "shelterId", "item", "target", "allocated", "delivered", "urgency", "version"),
    "ASSIGNMENT": ("id", "bundleId", "volunteerId", "status", "needsReview", "version", "stops"),
}

INPUTS = {
    "donate": {"pointId", "item", "quantity"},
    "create_request": {"shelterId", "item", "target", "urgency"},
    "claim": {"requestId", "expectedBundleVersion", "expectedRequestVersion"},
    "pickup": {"expectedVersion"},
    "cancel": {"expectedVersion"},
    "change_need": {"target", "expectedVersion"},
    "reallocate": {"expectedVersion", "stops"},
    "receive": {"expectedVersion", "requestId", "quantity"},
}


def parse_fields(action, body):
    fields = {"requestId", "quantity", "expectedRequestVersion"} if action == "stop" else INPUTS[action]
    if action == "reallocate" and isinstance(body, dict) and "removedVersions" in body:
        fields = fields | {"removedVersions"}
        versions = body["removedVersions"]
        if not isinstance(versions, dict) or not 1 <= len(versions) <= 30:
            raise ValueError
        for rid, version in versions.items():
            if (not auth._required_id(rid) or len(rid.encode()) > 512
                    or type(version) is not int or not 1 <= version < 10**38):
                raise ValueError
    if not isinstance(body, dict) or body.keys() != fields:
        raise ValueError
    if action == "reallocate":
        if not isinstance(body["stops"], list) or not body["stops"]:
            raise ValueError
        for stop in body["stops"]:
            parse_fields("stop", stop)
    for field, value in body.items():
        if field.endswith("Id") and (not auth._required_id(value) or len(value.encode()) > 512):
            raise ValueError
        if field in ("quantity", "target") or field.startswith("expected"):
            minimum = 0 if field == "target" and action == "change_need" else 1
            if type(value) is not int or not minimum <= value < 10**38:
                raise ValueError
    return body


def project(row):
    result = {field: row[field] for field in FIELDS[row["entityType"]]}
    if "stops" in result:
        result["stops"] = [{k: stop[k] for k in ("requestId", "quantity", "delivered")}
                           for stop in row["stops"]]
    return result


def board(store, user):
    snapshot = store.board_snapshot(user["sub"])
    current = snapshot["USER#" + user["sub"]]
    if current != user:
        raise auth.Forbidden
    role = user["role"]
    places, bundles, requests, assignments = [
        [row for row in snapshot.values() if row["entityType"] == kind] for kind in FIELDS
    ]
    totals = {item: dict(item=item, available=0, reserved=0, inTransit=0, delivered=0)
              for item in ("blanket", "jacket")}
    visible = []
    if role == "shelter_manager":
        shelters = user.get("shelterIds", [])
        if not isinstance(shelters, list):
            raise auth.Forbidden
        requests = [r for r in requests if r["shelterId"] in shelters]
        places = [p for p in places if p["id"] in shelters]
        bundles = []
        items = {r["id"]: r["item"] for r in requests}
        for request in requests:
            totals[request["item"]]["delivered"] += request["delivered"]
        for assignment in assignments:
            stops = [s for s in assignment["stops"] if s["requestId"] in items]
            if stops:
                visible.append(project({**assignment, "stops": stops, "volunteerId": "redacted"}))
                for stop in stops:
                    bucket = "reserved" if assignment["status"] == "reserved" else "inTransit"
                    totals[items[stop["requestId"]]][bucket] += stop["quantity"] - stop["delivered"]
    else:
        if role == "volunteer":
            assignments = [a for a in assignments if a["volunteerId"] == user["sub"]]
            own = {a["bundleId"] for a in assignments}
            destinations = {s["requestId"] for a in assignments for s in a["stops"]}
            bundles = [b for b in bundles if b["status"] == "available" or b["id"] in own]
            requests = [r for r in requests if r["target"] > r["allocated"] + r["delivered"]
                        or r["id"] in destinations]
            relevant = {b["pointId"] for b in bundles} | {r["shelterId"] for r in requests}
            places = [p for p in places if p["id"] in relevant]
        visible = [project(a) for a in assignments]
        for bundle in bundles:
            counts = totals[bundle["item"]]
            counts["delivered"] += bundle["deliveredQuantity"]
            bucket = "inTransit" if bundle["status"] == "in_transit" else bundle["status"]
            counts[bucket] += bundle["quantity"] - bundle["deliveredQuantity"]
    return {"places": [project(p) for p in places], "bundles": [project(b) for b in bundles],
            "requests": [project(r) for r in requests], "assignments": visible,
            "inventory": list(totals.values())}
