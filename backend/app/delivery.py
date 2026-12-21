"""Reconcile in-transit stock against outstanding commitments and confirmed deliveries."""
if __package__:
    from . import api, auth, database as db, inventory
else:
    import api, auth, database as db, inventory


def load(store, aid, version):
    assignment = store.required("ASSIGNMENT#" + aid)
    if assignment["version"] != version or assignment["status"] != "in_transit":
        raise db.Conflict
    return assignment, inventory.outstanding(assignment)


def destinations(store, assignment, requests, links):
    aid = assignment["id"]
    bundle_key = ("BUNDLE#" + assignment["bundleId"], "META")
    keys = [bundle_key]
    keys.extend(("REQUEST#" + rid, "META") for rid in requests)
    keys.extend(("REQUEST#" + rid, "ACTIVE#" + aid) for rid in links)
    rows = store.read_many(keys)
    bundle = rows[bundle_key]
    if not bundle:
        raise db.Missing
    if (bundle["status"] != "in_transit" or bundle.get("activeAssignmentId") != aid
            or any(bundle[k] != assignment[k] for k in ("item", "quantity", "deliveredQuantity"))):
        raise db.Conflict
    destinations = {rid: rows["REQUEST#" + rid, "META"] for rid in requests}
    for request in destinations.values():
        if not request:
            raise db.Missing
        if request["item"] != assignment["item"]:
            raise ValueError
    commitments = {rid: rows["REQUEST#" + rid, "ACTIVE#" + aid] for rid in links}
    return bundle, destinations, commitments


def update_link(link, aid, rid, old, new):
    if not old:
        if link is not None:
            raise db.Conflict
        return db.put(db.commitment(rid, aid, new))
    inventory.check_link(link, aid, rid, old)
    if not new:
        return db.remove_link(link)
    if old == new:
        return db.guard(link)
    return db.put(inventory.revised(link, link["version"], quantity=new), link)


def reallocate(store, user, aid, body):
    assignment, remaining = load(store, aid, body["expectedVersion"])
    old = {rid: q for rid, q in remaining.items() if q}
    new = {s["requestId"]: s["quantity"] for s in body["stops"]}
    if len(new) != len(body["stops"]):
        raise ValueError
    if sum(new.values()) != assignment["quantity"] - assignment["deliveredQuantity"]:
        raise ValueError
    history = {s["requestId"]: s["delivered"] for s in assignment["stops"] if s["delivered"]}
    affected = sorted(old.keys() | new.keys())
    if len(affected) > 30 or len(history.keys() | new.keys()) > 30:
        raise db.Capacity
    bundle, requests, links = destinations(store, assignment, affected, affected)
    for stop in body["stops"]:
        if requests[stop["requestId"]]["version"] != stop["expectedRequestVersion"]:
            raise db.Conflict
    removed = body.get("removedVersions", {})
    if removed.keys() != old.keys() - new.keys():
        raise ValueError
    if any(requests[rid]["version"] != version for rid, version in removed.items()):
        raise db.Conflict
    actions = [db.guard(bundle)]
    before, after, deltas = {}, {}, {}
    shortage = 0
    for rid, request in requests.items():
        previous, planned = old.get(rid, 0), new.get(rid, 0)
        others = request["allocated"] - previous
        if others < 0:
            raise db.Conflict
        capacity = inventory.need(request["target"], others, request["delivered"])
        shortage += max(0, planned - capacity)
        delta = planned - previous
        before[rid] = request["version"]
        deltas[rid] = delta
        if delta:
            changed = inventory.revised(request, before[rid], allocated=request["allocated"] + delta)
            actions.append(db.put(changed, request))
            after[rid] = changed["version"]
        else:
            actions.append(db.guard(request))
            after[rid] = before[rid]
        actions.append(update_link(links[rid], aid, rid, previous, planned))
    if shortage:
        raise db.Shortage(shortage)
    stops = [{"requestId": rid, "quantity": new.get(rid, 0) + history.get(rid, 0),
              "delivered": history.get(rid, 0)} for rid in new | history]
    changed = inventory.revised(assignment, body["expectedVersion"], stops=stops, needsReview=False)
    audit = db.event(user["sub"], "reallocate", {"assignmentId": aid, "bundleId": bundle["id"]},
                     {"old": old, "new": new, "deltas": deltas, "delivered": assignment["deliveredQuantity"],
                      "wasUnderReview": assignment["needsReview"], "needsReview": False},
                     {"assignment": assignment["version"], "requests": before},
                     {"assignment": changed["version"], "requests": after})
    return [*actions, db.put(changed, assignment), db.put(audit)], api.project(changed)


def receive(store, user, aid, body):
    assignment, remaining = load(store, aid, body["expectedVersion"])
    rid, amount = body["requestId"], body["quantity"]
    if assignment.get("needsReview") is not False or not remaining.get(rid):
        raise db.Conflict
    bundle, requests, links = destinations(store, assignment, remaining, [rid])
    request = requests[rid]
    if request["shelterId"] not in user["shelterIds"]:
        raise auth.Forbidden
    inventory.check_link(links[rid], aid, rid, remaining[rid])
    if amount > remaining[rid] or amount > assignment["quantity"] - assignment["deliveredQuantity"]:
        raise ValueError
    if amount > request["allocated"] or request["delivered"] + amount > request["target"]:
        raise db.Conflict
    stops = [dict(s, delivered=s["delivered"] + amount) if s["requestId"] == rid else s
             for s in assignment["stops"]]
    total = assignment["deliveredQuantity"] + amount
    final = total == assignment["quantity"]
    status = "delivered" if final else "in_transit"
    updated = inventory.revised(assignment, body["expectedVersion"], stops=stops,
                                deliveredQuantity=total, status=status)
    stock = inventory.revised(bundle, bundle["version"], deliveredQuantity=total, status=status)
    if final:
        del stock["activeAssignmentId"]
    destination = inventory.revised(request, request["version"], allocated=request["allocated"] - amount,
                                    delivered=request["delivered"] + amount)
    receipt = db.receipt(aid, rid, bundle["id"], request["shelterId"], user["sub"], request["item"], amount)
    ids = {"assignmentId": aid, "bundleId": bundle["id"], "requestId": rid, "receiptId": receipt["id"]}
    before = {"assignment": assignment["version"], "bundle": bundle["version"], "request": request["version"]}
    audit = db.event(user["sub"], "receive", ids, {"quantity": amount, "complete": final},
                     before, {k: v + 1 for k, v in before.items()})
    actions = [db.put(updated, assignment), db.put(stock, bundle), db.put(destination, request),
               update_link(links[rid], aid, rid, remaining[rid], remaining[rid] - amount),
               db.put(receipt), db.put(audit)]
    visible = [s for s in stops if requests[s["requestId"]]["shelterId"] in user["shelterIds"]]
    return actions, {"assignment": api.project(dict(updated, stops=visible, volunteerId="redacted")),
                     "receipt": {k: receipt[k] for k in ("id", "assignmentId", "requestId",
                                                        "receivedBy", "quantity", "receivedAt")}}
