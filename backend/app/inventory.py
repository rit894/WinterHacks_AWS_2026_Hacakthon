"""Pure unit, version and receipt reconciliation checks."""

from collections import Counter

if __package__:
    from .database import Conflict, utc
else:
    from database import Conflict, utc


def units(value, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError("Invalid integer quantity")
    return value


def revised(row, expected, **changes):
    if units(expected, 1) != row["version"]:
        raise Conflict(Conflict.message)
    if {"pk", "sk", "id", "version", "createdAt", "entityType"} & changes.keys():
        raise ValueError("Cannot replace identity or version")
    if row["entityType"] == "BUNDLE" and {"item", "quantity"} & changes.keys():
        raise ValueError("Original stock is immutable")
    return {**row, **changes, "version": expected + 1, "updatedAt": utc()}


def need(target, allocated, delivered, *, creating=False):
    units(target, 1 if creating else 0)
    if target < units(delivered):
        raise ValueError("Target below delivered units")
    return max(0, target - delivered - units(allocated))


def require_pickup_allowed(assignment):
    if assignment.get("needsReview") is not False:
        raise Conflict("Resolve the review before pickup. Refresh the assignment.")


def outstanding(assignment):
    """Index a validated manifest, including fully delivered historical stops."""
    stops = {}
    delivered = 0
    for stop in assignment["stops"]:
        rid = stop["requestId"]
        left = units(stop["quantity"], 1) - units(stop["delivered"])
        if rid in stops or left < 0:
            raise Conflict
        stops[rid] = left
        delivered += stop["delivered"]
    if delivered != assignment["deliveredQuantity"] or sum(stops.values()) + delivered != assignment["quantity"]:
        raise Conflict
    return stops


def check_link(link, aid, rid, amount):
    if (not link or link["entityType"] != "ACTIVE" or link["assignmentId"] != aid
            or link["requestId"] != rid or link["quantity"] != amount or amount <= 0):
        raise Conflict


def reconcile(rows):
    """Check an internal snapshot including historical assignments, links and receipts."""
    bundles = {row["id"]: row for row in rows if row["entityType"] == "BUNDLE"}
    requests = {row["id"]: row for row in rows if row["entityType"] == "REQUEST"}
    assignments = {row["id"]: row for row in rows if row["entityType"] == "ASSIGNMENT"}
    totals = {item: Counter() for item in ("blanket", "jacket")}
    received, delivered, allocated = Counter(), Counter(), Counter()
    links, expected_links, active = {}, {}, {}
    for row in rows:
        if row["entityType"] == "ACTIVE":
            links[row["requestId"], row["assignmentId"]] = units(row["quantity"], 1)
        if row["entityType"] != "RECEIPT":
            continue
        aid, rid = row["assignmentId"], row["requestId"]
        assignment, request = assignments[aid], requests[rid]
        if (row["bundleId"] != assignment["bundleId"] or row["shelterId"] != request["shelterId"]
                or row["item"] != request["item"] or row["item"] != assignment["item"]):
            raise ValueError("Receipt identity mismatch")
        received[aid, rid] += units(row["quantity"], 1)
        delivered[rid] += row["quantity"]

    for aid, assignment in assignments.items():
        bundle = bundles[assignment["bundleId"]]
        status = assignment["status"]
        if (assignment["item"] != bundle["item"]
                or units(assignment["quantity"], 1) != bundle["quantity"]):
            raise ValueError("Assignment stock mismatch")
        if status == "cancelled":
            if units(assignment["deliveredQuantity"]):
                raise ValueError("Cancelled delivery")
            continue
        if status not in {"reserved", "in_transit", "delivered"} or bundle["id"] in active:
            raise ValueError("Invalid assignment lifecycle")
        active[bundle["id"]] = aid
        if bundle["status"] != status:
            raise ValueError("Custody mismatch")
        planned = confirmed = 0
        seen = set()
        for stop in assignment["stops"]:
            rid = stop["requestId"]
            if rid in seen or requests[rid]["item"] != bundle["item"]:
                raise ValueError("Invalid destination")
            seen.add(rid)
            amount = units(stop["quantity"], 1)
            done = units(stop["delivered"])
            if done > amount or done != received.pop((aid, rid), 0):
                raise ValueError("Receipt mismatch")
            planned += amount
            confirmed += done
            if amount > done:
                expected_links[rid, aid] = amount - done
                allocated[rid] += amount - done
        if (planned != bundle["quantity"] or confirmed != units(assignment["deliveredQuantity"])
                or confirmed != bundle["deliveredQuantity"]):
            raise ValueError("Load mismatch")
    if received or links != expected_links:
        raise ValueError("Unmatched receipt or commitment")
    for rid, row in requests.items():
        need(row["target"], row["allocated"], row["delivered"])
        if row["target"] < row["allocated"] + row["delivered"]:
            for dest, aid in links:
                if dest == rid and assignments[aid]["needsReview"] is not True:
                    raise ValueError("Unreviewed excess allocation")
        if row["allocated"] != allocated[rid] or row["delivered"] != delivered[rid]:
            raise ValueError("Request summary mismatch")
    for bid, bundle in bundles.items():
        quantity = units(bundle["quantity"], 1)
        done = units(bundle["deliveredQuantity"])
        status = bundle["status"]
        if (status not in {"available", "reserved", "in_transit", "delivered"}
                or done > quantity or (status == "delivered") != (quantity == done)
                or (status in {"available", "reserved"} and done)
                or (status == "available") != (bid not in active)):
            raise ValueError("Invalid bundle lifecycle")
        owner = active.get(bid) if status in {"reserved", "in_transit"} else None
        if bundle.get("activeAssignmentId") != owner:
            raise ValueError("Wrong active assignment")
        counts = totals[bundle["item"]]
        counts["registered"] += quantity
        counts["delivered"] += done
        counts[status] += quantity - done
    for counts in totals.values():
        if sum(counts[k] for k in ("available", "reserved", "in_transit", "delivered")) != counts["registered"]:
            raise ValueError("Stock conservation failure")
    return totals
