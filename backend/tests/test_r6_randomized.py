"""Independent unit ledger with footprint-aware concurrency checks.

No production reconciliation, accounting, or transaction-preparation helpers.
"""
import hashlib
import json
import os
import random
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import Barrier, Event, local
from uuid import uuid4

import pytest

from backend.app import database as db
from backend.tests.test_operations import invoke
from scripts.seed_demo import initial_records
from scripts.setup_local_db import local_store, setup


COORD = "demo-coordinator"
V = ["demo-v1", "demo-v2"]
MANAGERS = {s: "demo-manager-" + s for s in "AB"}
THREAD = local()
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "seed32_step69_trace.json"

ALL_PAIR_TYPES = (
    "change_need_vs_change_need",
    "change_need_vs_claim",
    "change_need_vs_pickup",
    "change_need_vs_cancel",
    "change_need_vs_receive",
    "change_need_vs_reallocate",
    "receive_vs_receive",
    "reallocate_vs_reallocate",
    "reallocate_vs_receive",
    "cancel_vs_pickup",
    "claim_same_bundle",
    "claim_same_request",
)


def canonical_hash(value):
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def parse_op(op):
    actor, path, body, key = op
    parts = path.split("/")
    resource = parts[2]
    verb = "change_need" if path.startswith("/requests/") else parts[-1]
    return actor, verb, resource, body, key


class Ledger:
    def __init__(self, store=None, seed=None, rng=None, *, initial_requests=None, initial_bundles=None):
        self.requests = {}
        self.stock = {}
        self.assignments = {}
        self.receipts = {}
        self.saved = {}
        self.events = Counter()
        self.links = {}
        if store is None:
            return
        if initial_requests is not None and initial_bundles is not None:
            for req in initial_requests:
                self.requests[req["id"]] = deepcopy(req)
            for b in initial_bundles:
                self.stock[b["id"]] = deepcopy(b)
        else:
            for item in ("blanket", "jacket"):
                for shelter in MANAGERS:
                    rid = f"{seed}-{item}-{shelter}"
                    self.requests[rid] = dict(
                        id=rid, item=item, shelterId=shelter, target=rng.randint(25, 60),
                        allocated=0, delivered=0, urgency="normal", version=1,
                    )
                for i in range(5):
                    bid = f"{seed}-{item}-{i}"
                    self.stock[bid] = dict(
                        id=bid, item=item, pointId="P", quantity=rng.randint(3, 17),
                        status="available", version=1, deliveredQuantity=0,
                    )
        board = dict(
            places=[dict(id=s, name=s, role="shelter") for s in MANAGERS] +
                   [dict(id="P", name="P", role="collection")],
            requests=list(self.requests.values()),
            bundles=list(self.stock.values()),
        )
        users = {actor: dict(role="shelter_manager", shelterIds=[s]) for s, actor in MANAGERS.items()}
        users.update({v: dict(role="volunteer", shelterIds=[]) for v in V})
        users[COORD] = dict(role="coordinator", shelterIds=[])
        store.transact([db.put(r) for r in initial_records(board, users)])

    @classmethod
    def from_rows(cls, rows):
        model = cls()
        for row in rows:
            kind = row["entityType"]
            if kind == "REQUEST":
                model.requests[row["id"]] = {
                    k: row[k] for k in ("id", "item", "shelterId", "target", "allocated", "delivered", "urgency", "version")
                }
            elif kind == "BUNDLE":
                entry = {
                    k: row[k] for k in ("id", "item", "pointId", "quantity", "status", "version", "deliveredQuantity")
                }
                if "activeAssignmentId" in row:
                    entry["activeAssignmentId"] = row["activeAssignmentId"]
                model.stock[row["id"]] = entry
            elif kind == "ASSIGNMENT":
                model.assignments[row["id"]] = {
                    k: deepcopy(row[k]) for k in (
                        "id", "bundleId", "volunteerId", "status", "needsReview",
                        "version", "quantity", "item", "deliveredQuantity", "stops",
                    )
                }
            elif kind == "RECEIPT":
                model.receipts[row["id"]] = {
                    k: row[k] for k in (
                        "assignmentId", "requestId", "quantity", "receivedBy",
                        "bundleId", "item", "shelterId", "receivedAt",
                    )
                }
            elif kind == "ACTIVE":
                model.links[row["assignmentId"], row["requestId"]] = (row["quantity"], row["version"])
            elif kind == "EVENT":
                model.events[row["actorSub"], row["action"]] += 1
            elif kind == "IDEMP":
                scope = (row["actorSub"], row["action"], row["resourceId"], row["keyHash"])
                model.saved[scope] = (row["payloadHash"], (row["responseStatus"], deepcopy(row["responseBody"])))
        return model

    def account(self, aid, rid, amount):
        prev, version = self.links.get((aid, rid), (0, 0))
        if prev == amount:
            return
        req = self.requests[rid]
        req["allocated"] += amount - prev
        req["version"] += 1
        if amount:
            self.links[aid, rid] = (amount, version + 1)
        else:
            del self.links[aid, rid]

    def footprint(self, op):
        """Entities read and guarded by op, computed strictly from the ledger's own state."""
        actor, verb, resource, body, key = parse_op(op)
        scope = (actor, verb, resource, canonical_hash(key))
        if scope in self.saved:
            return set()
        if verb == "change_need":
            linked = {aid for (aid, rid) in self.links if rid == resource}
            return (
                {("REQUEST", resource)}
                | {("ASSIGNMENT", aid) for aid in linked}
                | {("ACTIVE", aid, resource) for aid in linked}
            )
        if verb == "claim":
            return {("BUNDLE", resource), ("REQUEST", body["requestId"])}
        a = self.assignments[resource]
        bid = a["bundleId"]
        if verb == "pickup":
            return {("ASSIGNMENT", resource), ("BUNDLE", bid)}
        if verb == "cancel":
            rids = {rid for (aid, rid) in self.links if aid == resource}
            if a["stops"]:
                rids.add(a["stops"][0]["requestId"])
            return (
                {("ASSIGNMENT", resource), ("BUNDLE", bid)}
                | {("REQUEST", rid) for rid in rids}
                | {("ACTIVE", resource, rid) for rid in rids}
            )
        if verb == "reallocate":
            old_rids = {rid for (aid, rid) in self.links if aid == resource}
            new_rids = {s["requestId"] for s in body["stops"]}
            affected = old_rids | new_rids
            return (
                {("ASSIGNMENT", resource), ("BUNDLE", bid)}
                | {("REQUEST", rid) for rid in affected}
                | {("ACTIVE", resource, rid) for rid in affected}
            )
        assert verb == "receive"
        rid = body["requestId"]
        return {("ASSIGNMENT", resource), ("BUNDLE", bid), ("REQUEST", rid), ("ACTIVE", resource, rid)}

    def writes(self, op, reply=None):
        """Entities whose version changes when op commits 200, computed from pre-op ledger state."""
        actor, verb, resource, body, key = parse_op(op)
        scope = (actor, verb, resource, canonical_hash(key))
        if scope in self.saved:
            return set()
        if verb == "change_need":
            r = self.requests[resource]
            written = {("REQUEST", resource)}
            if body["target"] < r["allocated"] + r["delivered"]:
                written |= {("ASSIGNMENT", aid) for (aid, rid) in self.links if rid == resource}
            return written
        if verb == "claim":
            written = {("BUNDLE", resource), ("REQUEST", body["requestId"])}
            if isinstance(reply, dict) and "id" in reply:
                aid = reply["id"]
                written |= {("ASSIGNMENT", aid), ("ACTIVE", aid, body["requestId"])}
            return written
        a = self.assignments[resource]
        bid = a["bundleId"]
        if verb == "pickup":
            return {("ASSIGNMENT", resource), ("BUNDLE", bid)}
        if verb == "cancel":
            rids = {rid for (aid, rid) in self.links if aid == resource}
            if a["stops"]:
                rids.add(a["stops"][0]["requestId"])
            return (
                {("ASSIGNMENT", resource), ("BUNDLE", bid)}
                | {("REQUEST", rid) for rid in rids}
                | {("ACTIVE", resource, rid) for rid in rids}
            )
        if verb == "reallocate":
            old_qty = {rid: q for (aid, rid), (q, _) in self.links.items() if aid == resource}
            new_qty = {s["requestId"]: s["quantity"] for s in body["stops"]}
            changed = {rid for rid in old_qty.keys() | new_qty.keys() if old_qty.get(rid, 0) != new_qty.get(rid, 0)}
            return (
                {("ASSIGNMENT", resource)}
                | {("REQUEST", rid) for rid in changed}
                | {("ACTIVE", resource, rid) for rid in changed}
            )
        assert verb == "receive"
        rid = body["requestId"]
        return {("ASSIGNMENT", resource), ("BUNDLE", bid), ("REQUEST", rid), ("ACTIVE", resource, rid)}

    def refresh(self, op):
        """Build a refreshed retry with the exact same idempotency key from current ledger state."""
        actor, verb, resource, body, key = parse_op(op)
        if verb == "change_need":
            new_body = dict(body, expectedVersion=self.requests[resource]["version"])
        elif verb == "claim":
            new_body = dict(
                body,
                expectedBundleVersion=self.stock[resource]["version"],
                expectedRequestVersion=self.requests[body["requestId"]]["version"],
            )
        elif verb == "reallocate":
            new_body = dict(
                body,
                expectedVersion=self.assignments[resource]["version"],
                stops=[
                    dict(s, expectedRequestVersion=self.requests[s["requestId"]]["version"])
                    for s in body["stops"]
                ],
            )
            new_body = plan_body(self, self.assignments[resource], new_body["expectedVersion"], new_body["stops"])
        else:
            new_body = dict(body, expectedVersion=self.assignments[resource]["version"])
        return (actor, op[1], new_body, key)

    def step(self, op, result):
        actor, verb, resource, body, key = parse_op(op)
        status, reply = result
        scope = (actor, verb, resource, canonical_hash(key))
        payload_hash = canonical_hash(body)
        if scope in self.saved:
            saved_hash, saved_response = self.saved[scope]
            if saved_hash == payload_hash:
                assert result == saved_response, (op, saved_response, result)
            else:
                assert status == 409, (op, 409, result)
            return
        expected = self.apply(actor, verb, resource, body, status, reply)
        assert status == expected, (op, expected, result)
        if status == 200:
            self.saved[scope] = (payload_hash, deepcopy(result))
            self.events[actor, verb] += 1

    def apply(self, actor, verb, resource, body, status, reply):
        if verb == "change_need":
            r = self.requests[resource]
            if actor != MANAGERS[r["shelterId"]]:
                return 403
            if r["version"] != body["expectedVersion"]:
                return 409
            if body["target"] < r["delivered"]:
                return 400
            r["target"] = body["target"]
            r["version"] += 1
            if r["target"] < r["allocated"] + r["delivered"]:
                for aid, rid in self.links:
                    if rid == resource:
                        a = self.assignments[aid]
                        a["needsReview"] = True
                        a["version"] += 1
            if status == 200:
                assert r == reply, (r, reply)
            return 200
        if verb == "claim":
            b = self.stock[resource]
            r = self.requests[body["requestId"]]
            if b["status"] != "available":
                return 409
            if b["item"] != r["item"]:
                return 400
            if (r["allocated"] + r["delivered"] + b["quantity"] > r["target"]
                    or b["version"] != body["expectedBundleVersion"]
                    or r["version"] != body["expectedRequestVersion"]):
                return 409
            if status != 200:
                return 200
            aid = reply["id"]
            assert aid not in self.assignments
            self.assignments[aid] = dict(
                id=aid, bundleId=resource, volunteerId=actor, status="reserved",
                needsReview=False, version=1, quantity=b["quantity"], item=b["item"],
                deliveredQuantity=0, stops=[dict(requestId=r["id"], quantity=b["quantity"], delivered=0)],
            )
            self.account(aid, r["id"], b["quantity"])
            b.update(status="reserved", activeAssignmentId=aid, version=b["version"] + 1)
            return 200
        aid = resource
        a = self.assignments[aid]
        b = self.stock[a["bundleId"]]
        if verb == "pickup" and actor != a["volunteerId"]:
            return 403
        if verb == "cancel" and actor not in (a["volunteerId"], COORD):
            return 403
        if verb == "reallocate" and actor != COORD:
            return 403
        if verb == "receive":
            rid = body["requestId"]
            if not any(s["requestId"] == rid for s in a["stops"]):
                return 403
            if actor != MANAGERS[self.requests[rid]["shelterId"]]:
                return 403
        if body["expectedVersion"] != a["version"]:
            return 409
        if verb in ("pickup", "cancel"):
            if a["status"] != "reserved" or (verb == "pickup" and a["needsReview"]):
                return 409
            if verb == "cancel":
                self.account(aid, a["stops"][0]["requestId"], 0)
                del b["activeAssignmentId"]
                b["status"], a["status"] = "available", "cancelled"
            else:
                a["status"] = b["status"] = "in_transit"
            b["version"] += 1
        elif a["status"] != "in_transit":
            return 409
        elif verb == "reallocate":
            if any(self.requests[r]["version"] != v for r, v in body.get("removedVersions", {}).items()):
                return 409
            stops = body["stops"]
            proposed = {s["requestId"]: s["quantity"] for s in stops}
            if len(proposed) != len(stops) or any(s["quantity"] <= 0 for s in stops):
                return 400
            if sum(proposed.values()) + a["deliveredQuantity"] != a["quantity"]:
                return 400
            if any(self.requests[rid]["item"] != a["item"] for rid in proposed):
                return 400
            for s in stops:
                r = self.requests[s["requestId"]]
                if r["version"] != s["expectedRequestVersion"]:
                    return 409
                others = sum(q for (owner, rid), (q, _) in self.links.items() if rid == r["id"] and owner != aid)
                if r["delivered"] + others + s["quantity"] > r["target"]:
                    return 409
            delivered = {s["requestId"]: s["delivered"] for s in a["stops"]}
            for rid in delivered.keys() | proposed.keys():
                self.account(aid, rid, proposed.get(rid, 0))
            a["stops"] = [
                dict(requestId=rid, quantity=proposed.get(rid, 0) + delivered.get(rid, 0),
                     delivered=delivered.get(rid, 0))
                for rid in dict.fromkeys([*proposed, *delivered])
                if proposed.get(rid) or delivered.get(rid)
            ]
            a["needsReview"] = False
        else:
            assert verb == "receive"
            rid, q = body["requestId"], body["quantity"]
            if a["needsReview"] or (aid, rid) not in self.links:
                return 409
            left = self.links[aid, rid][0]
            if q <= 0 or q > left:
                return 400
            r = self.requests[rid]
            if q > r["allocated"] or r["delivered"] + q > r["target"]:
                return 409
            if status != 200:
                return 200
            self.account(aid, rid, left - q)
            r["delivered"] += q
            next(s for s in a["stops"] if s["requestId"] == rid)["delivered"] += q
            receipt = reply["receipt"]
            assert receipt["id"] not in self.receipts
            self.receipts[receipt["id"]] = dict(
                assignmentId=aid, requestId=rid, quantity=q, receivedBy=actor,
                bundleId=b["id"], item=b["item"], shelterId=r["shelterId"],
                receivedAt=receipt["receivedAt"],
            )
            a["deliveredQuantity"] += q
            b["deliveredQuantity"] += q
            b["version"] += 1
            if not any(owner == aid for owner, _ in self.links):
                a["status"] = b["status"] = "delivered"
                del b["activeAssignmentId"]
        a["version"] += 1
        return 200

    def check(self, rows):
        by_type = {kind: {} for kind in ("REQUEST", "BUNDLE", "ASSIGNMENT", "RECEIPT")}
        events, links, actual_saved = Counter(), {}, set()
        for row in rows:
            kind = row["entityType"]
            if kind in by_type:
                assert row["id"] not in by_type[kind]
                by_type[kind][row["id"]] = row
            elif kind == "ACTIVE":
                assert row["pk"] == "REQUEST#" + row["requestId"]
                assert row["sk"] == "ACTIVE#" + row["assignmentId"]
                links[row["assignmentId"], row["requestId"]] = (row["quantity"], row["version"])
            elif kind == "EVENT":
                events[row["actorSub"], row["action"]] += 1
            elif kind == "IDEMP":
                scope = (row["actorSub"], row["action"], row["resourceId"], row["keyHash"])
                assert scope not in actual_saved
                actual_saved.add(scope)
        assert events == self.events, (events, self.events)
        assert actual_saved == set(self.saved.keys()), (actual_saved ^ set(self.saved.keys()))
        assert links == self.links, (links, self.links)
        for kind, expected in zip(by_type, [self.requests, self.stock, self.assignments, self.receipts]):
            actual = by_type[kind]
            assert actual.keys() == expected.keys(), (kind, actual.keys(), expected.keys())
            for identifier, fields in expected.items():
                observed = {k: actual[identifier][k] for k in fields}
                assert observed == fields, (kind, identifier, observed, fields)
                if kind == "BUNDLE":
                    assert actual[identifier].get("activeAssignmentId") == fields.get("activeAssignmentId")
        for rid, r in self.requests.items():
            assert r["allocated"] == sum(q for (_, dest), (q, _) in links.items() if dest == rid)
            assert r["delivered"] == sum(s["quantity"] for s in self.receipts.values() if s["requestId"] == rid)
            assert r["target"] >= r["delivered"]
            if r["allocated"] + r["delivered"] > r["target"]:
                assert all(self.assignments[aid]["needsReview"] for aid, dest in links if dest == rid)
        for item in ("blanket", "jacket"):
            registered = sum(b["quantity"] for b in self.stock.values() if b["item"] == item)
            free = sum(b["quantity"] for b in self.stock.values() if b["item"] == item and b["status"] == "available")
            held = sum(q for (aid, _), (q, _) in links.items() if self.assignments[aid]["item"] == item)
            received = sum(r["quantity"] for r in self.receipts.values() if r["item"] == item)
            assert registered == free + held + received


def verify_concurrent_pair(model, ops, results, after_rows, retry_fn=None):
    """Verify a concurrent pair via (a) legal serial order, OR (b) overlapping-footprint 409 + zero writes + retry."""
    serial_failures = []
    for order in [(0, 1), (1, 0)]:
        trial = deepcopy(model)
        try:
            for j in order:
                trial.step(ops[j], results[j])
            trial.check(after_rows)
        except AssertionError as exc:
            serial_failures.append(f"order {order}: {exc}")
            continue
        return trial, "serial", None

    statuses = [code for code, _ in results]
    if sorted(statuses) != [200, 409]:
        raise AssertionError(f"Neither serial order matched and statuses={statuses}: {serial_failures}")

    winner_idx = statuses.index(200)
    loser_idx = statuses.index(409)
    winner_op, winner_res = ops[winner_idx], results[winner_idx]
    loser_op = ops[loser_idx]

    # Winner-only state must match after_rows exactly (proves zero writes by loser).
    trial = deepcopy(model)
    trial.step(winner_op, winner_res)
    trial.check(after_rows)

    # Footprint overlap computed strictly from pre-pair ledger state.
    winner_writes = model.writes(winner_op, winner_res[1])
    loser_footprint = model.footprint(loser_op)
    overlap = winner_writes & loser_footprint
    if not overlap:
        raise AssertionError(
            f"Illegal 409 with disjoint footprints: winner_writes={winner_writes}, "
            f"loser_footprint={loser_footprint}, serial_failures={serial_failures}"
        )

    assert retry_fn is not None, "Refreshed retry verifier required for overlapping-footprint 409"
    retry_op = trial.refresh(loser_op)
    retry_res, post_retry_rows = retry_fn(retry_op)
    trial.step(retry_op, retry_res)
    trial.check(post_retry_rows)
    return trial, "legal_conflict", (retry_op, retry_res)


def _split_proposal(model, rng, a, *, prefer_feasible=True, force_other_only=False):
    choices = [r for r in model.requests.values() if r["item"] == a["item"]]
    remaining = a["quantity"] - a["deliveredQuantity"]
    if force_other_only and len(choices) >= 2:
        current_rids = {rid for (aid, rid) in model.links if aid == a["id"]}
        others = [r for r in choices if r["id"] not in current_rids]
        target = others[0] if others else choices[0]
        return [dict(requestId=target["id"], quantity=remaining, expectedRequestVersion=target["version"])]
    if prefer_feasible:
        caps = []
        for r in choices:
            other_alloc = sum(q for (owner, rid), (q, _) in model.links.items()
                              if rid == r["id"] and owner != a["id"])
            caps.append((r, max(0, r["target"] - r["delivered"] - other_alloc)))
        rng.shuffle(caps)
        if sum(c for _, c in caps) >= remaining:
            left = remaining
            plan = []
            for idx, (r, cap) in enumerate(caps):
                if idx == len(caps) - 1:
                    q = left
                else:
                    min_q = max(0, left - sum(c for _, c in caps[idx + 1:]))
                    max_q = min(cap, left)
                    q = rng.randint(min_q, max_q) if min_q <= max_q else 0
                if q > 0:
                    plan.append(dict(requestId=r["id"], quantity=q, expectedRequestVersion=r["version"]))
                    left -= q
            if left == 0 and plan:
                return plan
    rng.shuffle(choices)
    cut = rng.randint(1, remaining)
    return [
        dict(requestId=r["id"], quantity=q, expectedRequestVersion=r["version"])
        for r, q in zip(choices, (cut, remaining - cut)) if q
    ]


def plan_body(model, a, version, stops):
    old = {s["requestId"] for s in a["stops"] if s["quantity"] > s["delivered"]}
    removed = old - {s["requestId"] for s in stops}
    body = dict(expectedVersion=version, stops=stops)
    if removed:
        body["removedVersions"] = {rid: model.requests[rid]["version"] for rid in removed}
    return body


def choose(model, rng, key):
    requests = model.requests
    if model.saved and rng.random() < .1:
        # Replay a previously committed op (or mutate version with same key to test 409).
        saved_ops = [op for op in getattr(model, "_history", [])]
        if saved_ops:
            args = rng.choice(saved_ops)
            if rng.random() < .3 and "expectedVersion" in args[2]:
                return (*args[:2], dict(args[2], expectedVersion=999), args[3])
            return args
    available = [b for b in model.stock.values() if b["status"] == "available"]
    active = [a for a in model.assignments.values() if a["status"] in ("reserved", "in_transit")]
    if rng.random() < .2 or not (active or available):
        r = rng.choice(list(requests.values()))
        target = rng.choice([0, r["delivered"], rng.randint(5, 80), r["allocated"] + r["delivered"]])
        return (MANAGERS[r["shelterId"]], "/requests/" + r["id"],
                dict(target=target, expectedVersion=r["version"]), key)
    if available and (not active or rng.random() < .35):
        b = rng.choice(available)
        compatible = [r for r in requests.values() if r["item"] == b["item"]]
        feasible = [r for r in compatible if r["target"] >= r["allocated"] + r["delivered"] + b["quantity"]]
        r = rng.choice(list(requests.values()) if rng.random() < .1 else feasible or compatible)
        return (rng.choice(V), "/bundles/" + b["id"] + "/claim",
                dict(requestId=r["id"], expectedBundleVersion=b["version"],
                     expectedRequestVersion=r["version"]), key)
    a = rng.choice(active)
    path = "/assignments/" + a["id"]
    version = a["version"] + int(rng.random() < .07)
    if a["status"] == "reserved":
        cancel = rng.random() < (.8 if a["needsReview"] else .22)
        actor = COORD if cancel and rng.random() < .5 else a["volunteerId"]
        if rng.random() < .12:
            actor = next(v for v in V if v != a["volunteerId"])
        return actor, path + ("/cancel" if cancel else "/pickup"), dict(expectedVersion=version), key
    if rng.random() < (.80 if a["needsReview"] else .35):
        proposal = _split_proposal(model, rng, a, prefer_feasible=rng.random() < .75)
        return COORD, path + "/reallocate", plan_body(model, a, version, proposal), key
    stop = rng.choice([s for s in a["stops"] if s["delivered"] < s["quantity"]])
    rid = stop["requestId"]
    actor = MANAGERS[requests[rid]["shelterId"]]
    if rng.random() < .08:
        actor = next(m for m in MANAGERS.values() if m != actor)
    left = stop["quantity"] - stop["delivered"]
    q = rng.choice([left, rng.randint(1, left), left + int(rng.random() < .25)])
    return actor, path + "/receive", dict(expectedVersion=version, requestId=rid, quantity=q), key


def choose_pair(model, rng, step_idx, pair_counts):
    """Generate a concurrent pair covering all 12 required pair types."""
    k0, k1 = str(step_idx), f"{step_idx}-b"
    requests = model.requests
    available = [b for b in model.stock.values() if b["status"] == "available"]
    avail_by_item = {item: [b for b in available if b["item"] == item] for item in ("blanket", "jacket")}
    reserved = [a for a in model.assignments.values() if a["status"] == "reserved"]
    in_transit = [a for a in model.assignments.values() if a["status"] == "in_transit"]

    feasible = ["change_need_vs_change_need"]
    if available:
        feasible.extend(["claim_same_bundle", "change_need_vs_claim"])
    if any(len(bs) >= 2 for bs in avail_by_item.values()):
        feasible.append("claim_same_request")
    if reserved:
        feasible.extend(["change_need_vs_pickup", "change_need_vs_cancel", "cancel_vs_pickup"])
    if in_transit:
        feasible.extend([
            "change_need_vs_receive", "change_need_vs_reallocate",
            "receive_vs_receive", "reallocate_vs_reallocate", "reallocate_vs_receive",
        ])

    # Pick among the least-exercised feasible pair types for balanced coverage across seeds.
    min_seen = min(pair_counts[t] for t in feasible)
    candidates = [t for t in feasible if pair_counts[t] == min_seen]
    pair_type = rng.choice(candidates)

    def make_change(r, key, *, force_review=None):
        over = r["allocated"] + r["delivered"]
        if force_review is True and r["allocated"] > 0:
            target = rng.randint(r["delivered"], over - 1)
        elif force_review is False:
            target = over + rng.randint(1, 30)
        else:
            target = rng.choice([r["delivered"], max(r["delivered"], over - 1), over + rng.randint(5, 30)])
        return (MANAGERS[r["shelterId"]], "/requests/" + r["id"],
                dict(target=target, expectedVersion=r["version"]), key)

    if pair_type == "change_need_vs_change_need":
        shared_pairs = []
        by_aid = {}
        for aid, rid in model.links:
            by_aid.setdefault(aid, []).append(rid)
        for rids in by_aid.values():
            if len(rids) >= 2:
                shared_pairs.append((rids[0], rids[1]))
        if shared_pairs and rng.random() < .6:
            r1_id, r2_id = rng.choice(shared_pairs)
            op0 = make_change(requests[r1_id], k0, force_review=True)
            op1 = make_change(requests[r2_id], k1, force_review=rng.choice([True, False]))
        elif rng.random() < .5:
            r = rng.choice(list(requests.values()))
            op0 = make_change(r, k0)
            op1 = make_change(r, k1)
        else:
            r1, r2 = rng.sample(list(requests.values()), 2)
            op0 = make_change(r1, k0)
            op1 = make_change(r2, k1)
        return pair_type, [op0, op1]

    if pair_type == "claim_same_bundle":
        b = rng.choice(available)
        compatible = [r for r in requests.values() if r["item"] == b["item"]]
        ok = [r for r in compatible if r["target"] >= r["allocated"] + r["delivered"] + b["quantity"]]
        r = rng.choice(ok or compatible)
        body = dict(requestId=r["id"], expectedBundleVersion=b["version"], expectedRequestVersion=r["version"])
        return pair_type, [(V[0], "/bundles/" + b["id"] + "/claim", body, k0),
                           (V[1], "/bundles/" + b["id"] + "/claim", deepcopy(body), k1)]

    if pair_type == "claim_same_request":
        item = rng.choice([it for it, bs in avail_by_item.items() if len(bs) >= 2])
        b1, b2 = rng.sample(avail_by_item[item], 2)
        compatible = [r for r in requests.values() if r["item"] == item]
        ok = [r for r in compatible if r["target"] >= r["allocated"] + r["delivered"] + min(b1["quantity"], b2["quantity"])]
        r = rng.choice(ok or compatible)
        return pair_type, [
            (V[0], "/bundles/" + b1["id"] + "/claim",
             dict(requestId=r["id"], expectedBundleVersion=b1["version"], expectedRequestVersion=r["version"]), k0),
            (V[1], "/bundles/" + b2["id"] + "/claim",
             dict(requestId=r["id"], expectedBundleVersion=b2["version"], expectedRequestVersion=r["version"]), k1),
        ]

    if pair_type == "change_need_vs_claim":
        b = rng.choice(available)
        compatible = [r for r in requests.values() if r["item"] == b["item"]]
        ok = [r for r in compatible if r["target"] >= r["allocated"] + r["delivered"] + b["quantity"]]
        r = rng.choice(ok or compatible)
        op0 = (rng.choice(V), "/bundles/" + b["id"] + "/claim",
               dict(requestId=r["id"], expectedBundleVersion=b["version"], expectedRequestVersion=r["version"]), k0)
        op1 = make_change(r, k1)
        return pair_type, [op0, op1]

    if pair_type in ("change_need_vs_pickup", "change_need_vs_cancel", "cancel_vs_pickup"):
        clean = [a for a in reserved if not a["needsReview"]]
        a = rng.choice(clean or reserved)
        path = "/assignments/" + a["id"]
        rid = a["stops"][0]["requestId"]
        r = requests[rid]
        if pair_type == "cancel_vs_pickup":
            op0 = (a["volunteerId"], path + "/pickup", dict(expectedVersion=a["version"]), k0)
            op1 = (COORD if rng.random() < .7 else a["volunteerId"], path + "/cancel",
                   dict(expectedVersion=a["version"]), k1)
            return pair_type, [op0, op1]
        if pair_type == "change_need_vs_pickup":
            op0 = make_change(r, k0, force_review=rng.choice([True, False]))
            op1 = (a["volunteerId"], path + "/pickup", dict(expectedVersion=a["version"]), k1)
            return pair_type, [op0, op1]
        op0 = make_change(r, k0, force_review=rng.choice([True, False]))
        op1 = (COORD if rng.random() < .5 else a["volunteerId"], path + "/cancel",
               dict(expectedVersion=a["version"]), k1)
        return pair_type, [op0, op1]

    # in_transit pairs
    clean = [a for a in in_transit if not a["needsReview"]]
    a = rng.choice(clean or in_transit)
    path = "/assignments/" + a["id"]
    outstanding_stops = [s for s in a["stops"] if s["delivered"] < s["quantity"]]
    stop = rng.choice(outstanding_stops)
    rid = stop["requestId"]
    left = stop["quantity"] - stop["delivered"]

    if pair_type == "change_need_vs_receive":
        linked_rids = [r_id for (aid, r_id) in model.links if aid == a["id"]]
        target_rid = rng.choice(linked_rids)
        op0 = make_change(requests[target_rid], k0, force_review=rng.choice([True, False]))
        op1 = (MANAGERS[requests[rid]["shelterId"]], path + "/receive",
               dict(expectedVersion=a["version"], requestId=rid, quantity=rng.randint(1, left)), k1)
        return pair_type, [op0, op1]

    if pair_type == "change_need_vs_reallocate":
        proposal = _split_proposal(model, rng, a, prefer_feasible=True)
        affected_rids = sorted({r_id for (aid, r_id) in model.links if aid == a["id"]}
                               | {s["requestId"] for s in proposal})
        target_rid = rng.choice(affected_rids)
        op0 = make_change(requests[target_rid], k0, force_review=rng.choice([True, False]))
        op1 = (COORD, path + "/reallocate", plan_body(model, a, a["version"], proposal), k1)
        return pair_type, [op0, op1]

    if pair_type == "receive_vs_receive":
        actor = MANAGERS[requests[rid]["shelterId"]]
        op0 = (actor, path + "/receive",
               dict(expectedVersion=a["version"], requestId=rid, quantity=rng.randint(1, left)), k0)
        op1 = (actor, path + "/receive",
               dict(expectedVersion=a["version"], requestId=rid, quantity=rng.randint(1, left)), k1)
        return pair_type, [op0, op1]

    if pair_type == "reallocate_vs_reallocate":
        p0 = _split_proposal(model, rng, a, prefer_feasible=True)
        p1 = _split_proposal(model, rng, a, prefer_feasible=True)
        op0 = (COORD, path + "/reallocate", plan_body(model, a, a["version"], p0), k0)
        op1 = (COORD, path + "/reallocate", plan_body(model, a, a["version"], p1), k1)
        return pair_type, [op0, op1]

    assert pair_type == "reallocate_vs_receive"
    proposal = _split_proposal(model, rng, a, prefer_feasible=True, force_other_only=rng.random() < .3)
    op0 = (COORD, path + "/reallocate", plan_body(model, a, a["version"], proposal), k0)
    op1 = (MANAGERS[requests[rid]["shelterId"]], path + "/receive",
           dict(expectedVersion=a["version"], requestId=rid, quantity=rng.randint(1, left)), k1)
    return pair_type, [op0, op1]


def read(store):
    rows = []
    for page in store.client.get_paginator("scan").paginate(TableName=store.table, ConsistentRead=True):
        for raw in page["Items"]:
            kind = raw["entityType"]["S"]
            if kind == "EVENT":
                raw = {k: raw[k] for k in ("entityType", "action", "actorSub")}
            elif kind == "IDEMP":
                raw = {k: raw[k] for k in ("entityType", "action", "actorSub", "resourceId", "keyHash")}
            rows.append(db.decode(raw))
    return rows


def run_seed(endpoint, seed, stop):
    rng = random.Random(seed)
    store = local_store(endpoint, "warmroute-demo-" + uuid4().hex)
    THREAD.store = store
    setup(store)
    model = Ledger(store, seed, rng)
    model._history = []
    trace, counts, pair_types, outcomes = [], Counter(), Counter(), Counter()
    try:
        for i in range(100):
            if stop.is_set():
                return Counter(), Counter(), Counter()
            pair = i % 10 == 9
            if pair:
                pair_type, args = choose_pair(model, rng, i, pair_types)
                pair_types[pair_type] += 1
            else:
                pair_type = None
                args = [choose(model, rng, str(i))]
            trace.append({"step": i, "pairType": pair_type, "calls": args})
            if pair:
                barrier = Barrier(2)

                def worker(op):
                    THREAD.store = store
                    barrier.wait(10)
                    return invoke(*op)

                with ThreadPoolExecutor(2) as pool:
                    results = list(pool.map(worker, args))
            else:
                results = [invoke(*args[0])]
            trace[-1]["results"] = results
            for op, (code, _) in zip(args, results):
                _, verb, _, _, _ = parse_op(op)
                counts[verb] += 1
                counts[str(code)] += 1
            rows = read(store)
            if pair:
                def run_retry(retry_op):
                    THREAD.store = store
                    r_res = invoke(*retry_op)
                    _, r_verb, _, _, _ = parse_op(retry_op)
                    counts["retry_" + r_verb] += 1
                    counts["retry_" + str(r_res[0])] += 1
                    return r_res, read(store)

                prev_history = list(model._history)
                model, kind, retry_info = verify_concurrent_pair(model, args, results, rows, retry_fn=run_retry)
                model._history = prev_history
                outcomes[kind] += 1
                for op, (code, _) in zip(args, results):
                    if code == 200 and op not in model._history:
                        model._history.append(op)
                if retry_info is not None:
                    trace[-1]["retry"] = list(retry_info)
                    if retry_info[1][0] == 200 and retry_info[0] not in model._history:
                        model._history.append(retry_info[0])
            else:
                model.step(args[0], results[0])
                model.check(rows)
                if results[0][0] == 200 and args[0] not in model._history:
                    model._history.append(args[0])
    except Exception:
        stop.set()
        print("FAILED SEED", seed, json.dumps(trace), flush=True)
        raise
    return counts, pair_types, outcomes


def test_random_sequences(endpoint, monkeypatch):
    monkeypatch.setattr(db, "default_store", lambda: THREAD.store)
    n = int(os.getenv("WARMROUTE_SEEDS", "50"))
    stop = Event()
    counts, pair_types, outcomes = Counter(), Counter(), Counter()
    with ThreadPoolExecutor(4) as pool:
        futures = [pool.submit(run_seed, endpoint, seed, stop) for seed in range(n)]
        for i, future in enumerate(futures):
            c, pt, out = future.result()
            counts.update(c)
            pair_types.update(pt)
            outcomes.update(out)
            if (i + 1) % 5 == 0 or (i + 1) == n:
                print("Completed seeds", i + 1, flush=True)
    total_ops = sum(v for k, v in counts.items() if k.isdigit())
    print(f"Seeds 0..{n-1}, {100*n} steps, {total_ops} primary ops, {sum(pair_types.values())} parallel pairs")
    print("Outcomes:", dict(outcomes))
    print("Counts:", dict(counts))
    print("Pair types:", dict(sorted(pair_types.items())))
    assert total_ops == 110 * n
    if n >= 10:
        for t in ALL_PAIR_TYPES:
            assert pair_types[t] > 0, f"Pair type never generated: {t}"


def test_seed32_step69_regression(endpoint, monkeypatch):
    """Permanent regression test for seed 32 step 69 overlapping change_need conflict."""
    monkeypatch.setattr(db, "default_store", lambda: THREAD.store)
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    store = local_store(endpoint, "warmroute-demo-" + uuid4().hex)
    THREAD.store = store
    setup(store)
    model = Ledger(
        store,
        initial_requests=fixture["initialRequests"],
        initial_bundles=fixture["initialBundles"],
    )
    bound = {}

    def resolve(obj):
        if isinstance(obj, str):
            for alias, real_id in bound.items():
                obj = obj.replace(alias, real_id)
            return obj
        if isinstance(obj, list):
            return [resolve(x) for x in obj]
        if isinstance(obj, dict):
            return {k: resolve(v) for k, v in obj.items()}
        return obj

    for entry in fixture["steps"]:
        ops = [tuple(resolve(call)) for call in entry["calls"]]
        if entry["step"] < 69:
            if entry["concurrent"]:
                barrier = Barrier(2)

                def worker(op):
                    THREAD.store = store
                    barrier.wait(10)
                    return invoke(*op)

                with ThreadPoolExecutor(2) as pool:
                    results = list(pool.map(worker, ops))
            else:
                results = [invoke(*ops[0])]
            if "bindAssignment" in entry:
                for op, (code, reply) in zip(ops, results):
                    if code == 200 and op[1].endswith("/claim"):
                        bound[entry["bindAssignment"]] = reply["id"]
            rows = read(store)
            if entry["concurrent"]:
                def retry_fn(retry_op):
                    THREAD.store = store
                    res = invoke(*retry_op)
                    return res, read(store)
                model, _, _ = verify_concurrent_pair(model, ops, results, rows, retry_fn=retry_fn)
            else:
                model.step(ops[0], results[0])
                model.check(rows)
        else:
            # Step 69: force deterministic overlap using a barrier right before TransactWriteItems
            # so both threads read the shared assignments at their pre-commit versions.
            tx_barrier = Barrier(2)

            def sync_tx(**kwargs):
                tx_barrier.wait(10)

            store.client.meta.events.register("before-parameter-build.dynamodb.TransactWriteItems", sync_tx)
            try:
                def step69_worker(op):
                    THREAD.store = store
                    return invoke(*op)

                with ThreadPoolExecutor(2) as pool:
                    results = list(pool.map(step69_worker, ops))
            finally:
                store.client.meta.events.unregister("before-parameter-build.dynamodb.TransactWriteItems", sync_tx)

            assert sorted(code for code, _ in results) == [200, 409]
            rows = read(store)

            def step69_retry(retry_op):
                THREAD.store = store
                res = invoke(*retry_op)
                return res, read(store)

            model, kind, retry_info = verify_concurrent_pair(model, ops, results, rows, retry_fn=step69_retry)
            assert kind == "legal_conflict"
            assert retry_info is not None and retry_info[1][0] == 200
            # Verify final replay of the retried loser returns the stored 200 with zero writes.
            retry_op, retry_res = retry_info
            before_replay = read(store)
            assert invoke(*retry_op) == retry_res
            assert read(store) == before_replay


# --- Step 2: Meta-tests verifying that the independent ledger itself catches illegal outcomes ---

def _rows_from_ledger(model):
    """Materialize a fake DB row snapshot from a Ledger instance for pure meta-tests."""
    rows = []
    for r in model.requests.values():
        rows.append({"entityType": "REQUEST", "pk": "REQUEST#" + r["id"], "sk": "META", **deepcopy(r)})
    for b in model.stock.values():
        rows.append({"entityType": "BUNDLE", "pk": "BUNDLE#" + b["id"], "sk": "META", **deepcopy(b)})
    for a in model.assignments.values():
        rows.append({"entityType": "ASSIGNMENT", "pk": "ASSIGNMENT#" + a["id"], "sk": "META", **deepcopy(a)})
    for rec_id, rec in model.receipts.items():
        rows.append({"entityType": "RECEIPT", "id": rec_id, **deepcopy(rec)})
    for (aid, rid), (qty, ver) in model.links.items():
        rows.append({
            "entityType": "ACTIVE", "pk": "REQUEST#" + rid, "sk": "ACTIVE#" + aid,
            "assignmentId": aid, "requestId": rid, "quantity": qty, "version": ver,
        })
    for (actor, action), count in model.events.items():
        for _ in range(count):
            rows.append({"entityType": "EVENT", "actorSub": actor, "action": action})
    for (actor, action, resource, key_hash) in model.saved:
        rows.append({
            "entityType": "IDEMP", "actorSub": actor, "action": action,
            "resourceId": resource, "keyHash": key_hash,
        })
    return rows


def _base_meta_ledger(*, shared_assignment=False):
    m = Ledger()
    m.requests["req-A"] = dict(id="req-A", item="blanket", shelterId="A", target=30, allocated=10, delivered=0, urgency="normal", version=2)
    m.requests["req-B"] = dict(id="req-B", item="blanket", shelterId="B", target=30, allocated=10, delivered=0, urgency="normal", version=2)
    if shared_assignment:
        m.stock["b1"] = dict(id="b1", item="blanket", pointId="P", quantity=20, status="in_transit", version=2, deliveredQuantity=0, activeAssignmentId="a1")
        m.assignments["a1"] = dict(
            id="a1", bundleId="b1", volunteerId="demo-v1", status="in_transit", needsReview=False, version=2,
            quantity=20, item="blanket", deliveredQuantity=0,
            stops=[dict(requestId="req-A", quantity=10, delivered=0), dict(requestId="req-B", quantity=10, delivered=0)],
        )
        m.links["a1", "req-A"] = (10, 1)
        m.links["a1", "req-B"] = (10, 1)
    else:
        m.stock["b1"] = dict(id="b1", item="blanket", pointId="P", quantity=10, status="in_transit", version=2, deliveredQuantity=0, activeAssignmentId="a1")
        m.stock["b2"] = dict(id="b2", item="blanket", pointId="P", quantity=10, status="in_transit", version=2, deliveredQuantity=0, activeAssignmentId="a2")
        m.assignments["a1"] = dict(
            id="a1", bundleId="b1", volunteerId="demo-v1", status="in_transit", needsReview=False, version=2,
            quantity=10, item="blanket", deliveredQuantity=0,
            stops=[dict(requestId="req-A", quantity=10, delivered=0)],
        )
        m.assignments["a2"] = dict(
            id="a2", bundleId="b2", volunteerId="demo-v2", status="in_transit", needsReview=False, version=2,
            quantity=10, item="blanket", deliveredQuantity=0,
            stops=[dict(requestId="req-B", quantity=10, delivered=0)],
        )
        m.links["a1", "req-A"] = (10, 1)
        m.links["a2", "req-B"] = (10, 1)
    return m


def test_ledger_meta_rejects_disjoint_footprint_409():
    # Subcase 1: completely disjoint requests and assignments.
    m = _base_meta_ledger(shared_assignment=False)
    op0 = ("demo-manager-A", "/requests/req-A", dict(target=0, expectedVersion=2), "k0")
    op1 = ("demo-manager-B", "/requests/req-B", dict(target=0, expectedVersion=2), "k1")
    winner = deepcopy(m)
    res0 = (200, dict(m.requests["req-A"], target=0, version=3))
    res1 = (409, {"code": "conflict", "message": "stale"})
    winner.step(op0, res0)
    rows = _rows_from_ledger(winner)
    with pytest.raises(AssertionError, match="disjoint footprints"):
        verify_concurrent_pair(m, [op0, op1], [res0, res1], rows, retry_fn=lambda _: (res1, rows))

    # Subcase 2: shared assignment, but winner only INCREASED demand (did not write shared assignment).
    m2 = _base_meta_ledger(shared_assignment=True)
    op_inc = ("demo-manager-A", "/requests/req-A", dict(target=50, expectedVersion=2), "k0")
    op_dec = ("demo-manager-B", "/requests/req-B", dict(target=0, expectedVersion=2), "k1")
    w2 = deepcopy(m2)
    res_inc = (200, dict(m2.requests["req-A"], target=50, version=3))
    w2.step(op_inc, res_inc)
    rows2 = _rows_from_ledger(w2)
    with pytest.raises(AssertionError, match="disjoint footprints"):
        verify_concurrent_pair(m2, [op_inc, op_dec], [res_inc, res1], rows2, retry_fn=lambda _: (res1, rows2))


@pytest.mark.parametrize("corruption", ["loser_request_changed", "loser_event_written", "loser_idemp_written", "shared_assignment_double_bumped"])
def test_ledger_meta_rejects_loser_partial_write(corruption):
    m = _base_meta_ledger(shared_assignment=True)
    op0 = ("demo-manager-A", "/requests/req-A", dict(target=0, expectedVersion=2), "k0")
    op1 = ("demo-manager-B", "/requests/req-B", dict(target=0, expectedVersion=2), "k1")
    winner = deepcopy(m)
    res0 = (200, dict(m.requests["req-A"], target=0, version=3))
    res1 = (409, {"code": "conflict", "message": "stale"})
    winner.step(op0, res0)
    rows = _rows_from_ledger(winner)

    if corruption == "loser_request_changed":
        next(r for r in rows if r["entityType"] == "REQUEST" and r["id"] == "req-B")["target"] = 0
    elif corruption == "loser_event_written":
        rows.append({"entityType": "EVENT", "actorSub": "demo-manager-B", "action": "change_need"})
    elif corruption == "loser_idemp_written":
        rows.append({
            "entityType": "IDEMP", "actorSub": "demo-manager-B", "action": "change_need",
            "resourceId": "req-B", "keyHash": canonical_hash("k1"),
        })
    elif corruption == "shared_assignment_double_bumped":
        next(r for r in rows if r["entityType"] == "ASSIGNMENT" and r["id"] == "a1")["version"] += 1

    with pytest.raises(AssertionError):
        verify_concurrent_pair(m, [op0, op1], [res0, res1], rows, retry_fn=lambda _: (res1, rows))


def test_ledger_meta_rejects_both_succeeding_impossible_state():
    # Double claim of one available bundle both fabricated as 200.
    m = Ledger()
    m.requests["req-A"] = dict(id="req-A", item="blanket", shelterId="A", target=50, allocated=0, delivered=0, urgency="normal", version=1)
    m.stock["b1"] = dict(id="b1", item="blanket", pointId="P", quantity=20, status="available", version=1, deliveredQuantity=0)
    op0 = ("demo-v1", "/bundles/b1/claim", dict(requestId="req-A", expectedBundleVersion=1, expectedRequestVersion=1), "c0")
    op1 = ("demo-v2", "/bundles/b1/claim", dict(requestId="req-A", expectedBundleVersion=1, expectedRequestVersion=1), "c1")
    res0 = (200, dict(id="a0", bundleId="b1", volunteerId="demo-v1", status="reserved", needsReview=False, version=1, stops=[dict(requestId="req-A", quantity=20, delivered=0)]))
    res1 = (200, dict(id="a1", bundleId="b1", volunteerId="demo-v2", status="reserved", needsReview=False, version=1, stops=[dict(requestId="req-A", quantity=20, delivered=0)]))
    fake = deepcopy(m)
    fake.step(op0, res0)
    rows = _rows_from_ledger(fake)
    with pytest.raises(AssertionError):
        verify_concurrent_pair(m, [op0, op1], [res0, res1], rows)

    # Double receive exceeding stop quantity both fabricated as 200.
    m2 = _base_meta_ledger(shared_assignment=False)
    r0 = ("demo-manager-A", "/assignments/a1/receive", dict(expectedVersion=2, requestId="req-A", quantity=7), "r0")
    r1 = ("demo-manager-A", "/assignments/a1/receive", dict(expectedVersion=2, requestId="req-A", quantity=7), "r1")
    rec0 = (200, {"assignment": {}, "receipt": {"id": "rc0", "receivedAt": "2026-12-19T00:00:00+00:00"}})
    rec1 = (200, {"assignment": {}, "receipt": {"id": "rc1", "receivedAt": "2026-12-19T00:00:00+00:00"}})
    fake2 = deepcopy(m2)
    fake2.step(r0, rec0)
    rows2 = _rows_from_ledger(fake2)
    with pytest.raises(AssertionError):
        verify_concurrent_pair(m2, [r0, r1], [rec0, rec1], rows2)


def test_ledger_meta_rejects_lost_update():
    # Two overlapping change_needs both return 200, but shared assignment version only increments once (lost update).
    m = _base_meta_ledger(shared_assignment=True)
    op0 = ("demo-manager-A", "/requests/req-A", dict(target=0, expectedVersion=2), "k0")
    op1 = ("demo-manager-B", "/requests/req-B", dict(target=0, expectedVersion=2), "k1")
    res0 = (200, dict(m.requests["req-A"], target=0, version=3))
    res1 = (200, dict(m.requests["req-B"], target=0, version=3))
    expected_both = deepcopy(m)
    expected_both.step(op0, res0)
    expected_both.step(op1, res1)
    lost_update_rows = _rows_from_ledger(expected_both)
    # Simulate lost update on shared assignment (version stayed 3 instead of 4).
    next(r for r in lost_update_rows if r["entityType"] == "ASSIGNMENT" and r["id"] == "a1")["version"] = 3
    with pytest.raises(AssertionError):
        verify_concurrent_pair(m, [op0, op1], [res0, res1], lost_update_rows)


def test_ledger_meta_rejects_broken_retry_after_overlap_409():
    m = _base_meta_ledger(shared_assignment=True)
    op0 = ("demo-manager-A", "/requests/req-A", dict(target=0, expectedVersion=2), "k0")
    op1 = ("demo-manager-B", "/requests/req-B", dict(target=0, expectedVersion=2), "k1")
    res0 = (200, dict(m.requests["req-A"], target=0, version=3))
    res1 = (409, {"code": "conflict", "message": "stale"})
    winner = deepcopy(m)
    winner.step(op0, res0)
    rows = _rows_from_ledger(winner)
    # Retry erroneously returns 409 when it must succeed 200 in the post-winner state.
    with pytest.raises(AssertionError):
        verify_concurrent_pair(m, [op0, op1], [res0, res1], rows, retry_fn=lambda _: (res1, rows))
