"""Demand changes preserve physical custody and all existing commitments."""
if __package__:
    from . import api, auth, database as db, inventory
else:
    import api, auth, database as db, inventory


def change_need(store, user, rid, body):
    request = store.required("REQUEST#" + rid)
    if request["shelterId"] not in user["shelterIds"]:
        raise auth.Forbidden
    target = body["target"]
    changed = inventory.revised(request, body["expectedVersion"], target=target)
    inventory.need(target, request["allocated"], request["delivered"])
    review = target < request["allocated"] + request["delivered"]
    links = {}
    for link in store.query(request["pk"], "ACTIVE#"):
        aid = link["assignmentId"]
        if aid in links or link["sk"] != "ACTIVE#" + aid:
            raise db.Conflict
        links[aid] = link
        if len(links) > 30:
            raise db.Capacity
    if sum(link["quantity"] for link in links.values()) != request["allocated"]:
        raise db.Conflict
    rows = store.read_many([("ASSIGNMENT#" + aid, "META") for aid in links])
    actions = [db.put(changed, request)]
    before, after = {}, {}
    for aid, link in links.items():
        assignment = rows["ASSIGNMENT#" + aid, "META"]
        if (not assignment or assignment["status"] not in {"reserved", "in_transit"}
                or assignment["item"] != request["item"]):
            raise db.Conflict
        inventory.check_link(link, aid, rid, inventory.outstanding(assignment).get(rid, 0))
        actions.append(db.guard(link))
        before[aid] = assignment["version"]
        if review:
            flagged = inventory.revised(assignment, before[aid], needsReview=True)
            actions.append(db.put(flagged, assignment))
            after[aid] = flagged["version"]
        else:
            actions.append(db.guard(assignment))
            after[aid] = before[aid]
    audit = db.event(user["sub"], "change_need", {"requestId": rid, "assignmentIds": list(links)},
                     {"oldTarget": request["target"], "target": target, "reviewRequired": review,
                      "allocated": request["allocated"], "delivered": request["delivered"]},
                     {"request": request["version"], "assignments": before},
                     {"request": changed["version"], "assignments": after})
    return [*actions, db.put(audit)], api.project(changed)
