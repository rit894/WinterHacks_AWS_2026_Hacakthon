"""Build whole-bundle transitions from strongly read, versioned snapshots."""

from uuid import uuid4

if __package__:
    from . import api, auth, database as db, inventory
else:
    import api, auth, database as db, inventory


def claim(store, user, bundle_id, body):
    bundle = store.required("BUNDLE#" + bundle_id)
    request = store.required("REQUEST#" + body["requestId"])
    quantity = bundle["quantity"]
    if bundle["status"] != "available" or bundle.get("activeAssignmentId"):
        raise db.Conflict
    if request["item"] != bundle["item"]:
        raise ValueError
    capacity = inventory.need(request["target"], request["allocated"], request["delivered"])
    if capacity < quantity:
        raise db.Conflict
    aid = str(uuid4())
    reserved = inventory.revised(bundle, body["expectedBundleVersion"],
                                 status="reserved", activeAssignmentId=aid)
    allocated = inventory.revised(request, body["expectedRequestVersion"],
                                  allocated=request["allocated"] + quantity)
    assignment = db.record("ASSIGNMENT#" + aid, "ASSIGNMENT", id=aid, bundleId=bundle_id,
                           volunteerId=user["sub"], quantity=quantity, item=bundle["item"],
                           reservedAt=db.utc(), status="reserved", needsReview=False,
                           deliveredQuantity=0,
                           stops=[{"requestId": request["id"], "quantity": quantity, "delivered": 0}])
    ids = {"assignmentId": aid, "bundleId": bundle_id, "requestId": request["id"]}
    audit = db.event(user["sub"], "claim", ids, {"quantity": quantity},
                     {"bundle": bundle["version"], "request": request["version"]},
                     {"bundle": reserved["version"], "request": allocated["version"], "assignment": 1})
    return [
        db.put(reserved, bundle), db.put(allocated, request), db.put(assignment),
        db.put(db.commitment(request["id"], aid, quantity)), db.put(audit),
    ], api.project(assignment)


def transition(store, user, action, aid, body):
    assignment = store.required("ASSIGNMENT#" + aid)
    auth.require_owner(user, assignment)
    if assignment["status"] != "reserved":
        raise db.Conflict
    bundle = store.required("BUNDLE#" + assignment["bundleId"])
    if bundle["status"] != "reserved" or bundle.get("activeAssignmentId") != aid:
        raise db.Conflict
    quantity = assignment["quantity"]
    rid = assignment["stops"][0]["requestId"]
    ids = {"assignmentId": aid, "bundleId": bundle["id"], "requestId": rid}
    before = {"assignment": assignment["version"], "bundle": bundle["version"]}
    extra = []
    if action == "pickup":
        inventory.require_pickup_allowed(assignment)
        new_assignment = inventory.revised(assignment, body["expectedVersion"],
                                            status="in_transit", pickedUpAt=db.utc())
        new_bundle = inventory.revised(bundle, bundle["version"], status="in_transit")
    elif action == "cancel":
        request = store.required("REQUEST#" + rid)
        link = store.get(request["pk"], "ACTIVE#" + aid)
        if not link or request["allocated"] < quantity or link["quantity"] != quantity:
            raise db.Conflict
        released = inventory.revised(request, request["version"], allocated=request["allocated"] - quantity)
        new_assignment = inventory.revised(assignment, body["expectedVersion"],
                                            status="cancelled", cancelledAt=db.utc())
        new_bundle = inventory.revised(bundle, bundle["version"], status="available")
        del new_bundle["activeAssignmentId"]
        before["request"] = request["version"]
        extra = [db.put(released, request), db.remove_link(link)]
    else:
        raise ValueError
    after = {name: version + 1 for name, version in before.items()}
    audit = db.event(user["sub"], action, ids, {"quantity": quantity}, before, after)
    return [db.put(new_assignment, assignment), db.put(new_bundle, bundle),
            *extra, db.put(audit)], api.project(new_assignment)
