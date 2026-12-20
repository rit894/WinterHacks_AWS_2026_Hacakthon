"""Atomic directory registration shared by donations and shelter requests."""

from uuid import uuid4

if __package__:
    from . import api, auth, database as db, inventory
else:
    import api, auth, database as db, inventory


def register(store, user, action, body):
    identifier = str(uuid4())
    if action == "donate":
        point = body["pointId"]
        place_role, field = "collection", "bundleIds"
        quantity = inventory.units(body["quantity"], 1)
        row = db.record("BUNDLE#" + identifier, "BUNDLE", id=identifier, pointId=point,
                        quantity=quantity, item=body["item"], status="available", deliveredQuantity=0)
        ids = {"bundleId": identifier, "pointId": point}
        quantities = {"quantity": quantity}
    elif action == "create_request":
        point = body["shelterId"]
        if point not in user.get("shelterIds", []):
            raise auth.Forbidden
        if body["urgency"] not in ("normal", "high", "critical"):
            raise ValueError
        place_role, field = "shelter", "requestIds"
        inventory.need(body["target"], 0, 0, creating=True)
        row = db.record("REQUEST#" + identifier, "REQUEST", id=identifier, shelterId=point,
                        target=body["target"], item=body["item"], urgency=body["urgency"],
                        allocated=0, delivered=0)
        ids = {"requestId": identifier, "shelterId": point}
        quantities = {"target": body["target"]}
    else:
        raise ValueError
    if body["item"] not in ("blanket", "jacket"):
        raise ValueError
    place = store.required("PLACE#" + point)
    if place["role"] != place_role or place["active"] is not True:
        raise ValueError
    directory = store.required(db.DIRECTORY)
    updated = inventory.revised(directory, directory["version"],
                                **{field: directory[field] + [identifier]})
    audit = db.event(user["sub"], action, ids, quantities,
                     {"directory": directory["version"]},
                     {"directory": updated["version"], row["entityType"].lower(): 1})
    return [db.guard(place), db.put(row), db.put(updated, directory), db.put(audit)], api.project(row)
