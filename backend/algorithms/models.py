from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

Scope = Literal["coordinator", "volunteer"]
Status = Literal[
    "READY",
    "INSUFFICIENT_CAPACITY",
    "NO_ELIGIBLE_REQUEST",
    "INVALID_SNAPSHOT",
    "INVALID_PROPOSAL",
    "STALE_SNAPSHOT",
    "NOT_APPLICABLE",
    "LIMIT_EXCEEDED",
]

ITEMS = frozenset({"blanket", "jacket"})
PLACE_ROLES = frozenset({"collection", "shelter"})
BUNDLE_STATUSES = frozenset({"available", "reserved", "in_transit", "delivered"})
REQUEST_URGENCIES = frozenset({"normal", "high", "critical"})
ASSIGNMENT_STATUSES = frozenset({"reserved", "in_transit", "cancelled", "delivered"})
LIVE_ASSIGNMENT_STATUSES = frozenset({"reserved", "in_transit"})

TORN_READ_CODES = frozenset(
    {
        "E_ALLOC_MISMATCH",
        "E_DELIVERED_MISMATCH",
        "E_INVENTORY_MISMATCH",
        "E_UNREVIEWED_EXCESS",
        "E_STATUS_MISMATCH",
    }
)

MAX_FINDINGS = 50


class NotReady(ValueError):
    """Raised when materializing an API body from a non-READY proposal."""


@dataclass(frozen=True)
class Finding:
    code: str
    path: str
    message: str


@dataclass(frozen=True)
class Place:
    id: str
    name: str
    role: str


@dataclass(frozen=True)
class Bundle:
    id: str
    pointId: str
    item: str
    quantity: int
    status: str
    version: int


@dataclass(frozen=True)
class Request:
    id: str
    shelterId: str
    item: str
    target: int
    allocated: int
    delivered: int
    urgency: str
    version: int


@dataclass(frozen=True)
class Stop:
    requestId: str
    quantity: int
    delivered: int


@dataclass(frozen=True)
class Assignment:
    id: str
    bundleId: str
    volunteerId: str
    status: str
    needsReview: bool
    version: int
    stops: tuple[Stop, ...]


@dataclass(frozen=True)
class InventoryRow:
    item: str
    available: int
    reserved: int
    inTransit: int
    delivered: int


@dataclass(frozen=True)
class Snapshot:
    scope: Scope
    places: tuple[Place, ...]
    bundles: tuple[Bundle, ...]
    requests: tuple[Request, ...]
    assignments: tuple[Assignment, ...]
    inventory: tuple[InventoryRow, ...]
    fingerprint: str


@dataclass(frozen=True)
class ValidationResult:
    ok: bool
    errors: tuple[Finding, ...]
    snapshot: Snapshot | None
    retryable: bool


def canonical_json(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def compute_fingerprint(obj: Any) -> str:
    return hashlib.sha256(canonical_json(obj).encode("ascii")).hexdigest()


def _is_exact_int(value: Any) -> bool:
    return type(value) is int


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and len(value) >= 1


def open_need(r: Request) -> int:
    return max(0, r.target - r.delivered - r.allocated)


def validate_snapshot(
    board: Mapping[str, Any],
    *,
    scope: Scope,
    strict_fields: bool = True,
) -> ValidationResult:
    findings: list[Finding] = []

    def add(code: str, path: str, message: str) -> None:
        if len(findings) < MAX_FINDINGS:
            findings.append(Finding(code=code, path=path, message=message))

    if scope not in ("coordinator", "volunteer"):
        add("E_ENUM", "$.scope", f"Invalid scope: {scope!r}")

    if not isinstance(board, Mapping):
        add("E_TYPE", "$", "Board must be a mapping")
        return ValidationResult(ok=False, errors=tuple(findings), snapshot=None, retryable=False)

    required_top = ("places", "bundles", "requests", "assignments", "inventory")
    for key in required_top:
        if key not in board:
            add("E_TYPE", f"$.{key}", f"Missing top-level key {key!r}")
        elif not isinstance(board[key], list):
            add("E_TYPE", f"$.{key}", f"{key!r} must be a list")

    if findings:
        return ValidationResult(ok=False, errors=tuple(findings), snapshot=None, retryable=False)

    def check_fields(obj: Any, path: str, required: set[str]) -> bool:
        if not isinstance(obj, Mapping):
            add("E_TYPE", path, "Object must be a mapping")
            return False
        ok = True
        for req_k in sorted(required):
            if req_k not in obj:
                add("E_TYPE", f"{path}.{req_k}", f"Missing required field {req_k!r}")
                ok = False
        if strict_fields:
            for k in obj:
                if k not in required:
                    add("E_UNKNOWN_FIELD", f"{path}.{k}", f"Unknown field {k!r}")
                    ok = False
        return ok

    places: list[Place] = []
    place_ids: set[str] = set()
    for i, raw in enumerate(board["places"]):
        p = f"$.places[{i}]"
        if not check_fields(raw, p, {"id", "name", "role"}):
            continue
        ok = True
        if not _is_nonempty_str(raw["id"]):
            add("E_TYPE", f"{p}.id", "id must be a non-empty string")
            ok = False
        elif raw["id"] in place_ids:
            add("E_DUP_ID", f"{p}.id", f"Duplicate place id {raw['id']!r}")
            ok = False
        if not _is_nonempty_str(raw["name"]):
            add("E_TYPE", f"{p}.name", "name must be a non-empty string")
            ok = False
        if not isinstance(raw["role"], str):
            add("E_TYPE", f"{p}.role", "role must be a string")
            ok = False
        elif raw["role"] not in PLACE_ROLES:
            add("E_ENUM", f"{p}.role", f"Invalid role {raw['role']!r}")
            ok = False
        if ok:
            place_ids.add(raw["id"])
            places.append(Place(id=raw["id"], name=raw["name"], role=raw["role"]))

    bundles: list[Bundle] = []
    bundle_ids: set[str] = set()
    for i, raw in enumerate(board["bundles"]):
        p = f"$.bundles[{i}]"
        if not check_fields(raw, p, {"id", "pointId", "item", "quantity", "status", "version"}):
            continue
        ok = True
        if not _is_nonempty_str(raw["id"]):
            add("E_TYPE", f"{p}.id", "id must be a non-empty string")
            ok = False
        elif raw["id"] in bundle_ids:
            add("E_DUP_ID", f"{p}.id", f"Duplicate bundle id {raw['id']!r}")
            ok = False
        if not _is_nonempty_str(raw["pointId"]):
            add("E_TYPE", f"{p}.pointId", "pointId must be a non-empty string")
            ok = False
        if not isinstance(raw["item"], str):
            add("E_TYPE", f"{p}.item", "item must be a string")
            ok = False
        elif raw["item"] not in ITEMS:
            add("E_ENUM", f"{p}.item", f"Invalid item {raw['item']!r}")
            ok = False
        if not _is_exact_int(raw["quantity"]):
            add("E_QTY_TYPE", f"{p}.quantity", "quantity must be an exact int")
            ok = False
        elif raw["quantity"] < 1:
            add("E_QTY_RANGE", f"{p}.quantity", "bundle quantity must be >= 1")
            ok = False
        if not isinstance(raw["status"], str):
            add("E_TYPE", f"{p}.status", "status must be a string")
            ok = False
        elif raw["status"] not in BUNDLE_STATUSES:
            add("E_ENUM", f"{p}.status", f"Invalid status {raw['status']!r}")
            ok = False
        if not _is_exact_int(raw["version"]) or raw["version"] < 1:
            add("E_VERSION", f"{p}.version", "version must be an exact int >= 1")
            ok = False
        if ok:
            bundle_ids.add(raw["id"])
            bundles.append(
                Bundle(
                    id=raw["id"],
                    pointId=raw["pointId"],
                    item=raw["item"],
                    quantity=raw["quantity"],
                    status=raw["status"],
                    version=raw["version"],
                )
            )

    requests: list[Request] = []
    request_ids: set[str] = set()
    for i, raw in enumerate(board["requests"]):
        p = f"$.requests[{i}]"
        if not check_fields(
            raw, p, {"id", "shelterId", "item", "target", "allocated", "delivered", "urgency", "version"}
        ):
            continue
        ok = True
        if not _is_nonempty_str(raw["id"]):
            add("E_TYPE", f"{p}.id", "id must be a non-empty string")
            ok = False
        elif raw["id"] in request_ids:
            add("E_DUP_ID", f"{p}.id", f"Duplicate request id {raw['id']!r}")
            ok = False
        if not _is_nonempty_str(raw["shelterId"]):
            add("E_TYPE", f"{p}.shelterId", "shelterId must be a non-empty string")
            ok = False
        if not isinstance(raw["item"], str):
            add("E_TYPE", f"{p}.item", "item must be a string")
            ok = False
        elif raw["item"] not in ITEMS:
            add("E_ENUM", f"{p}.item", f"Invalid item {raw['item']!r}")
            ok = False
        for qf in ("target", "allocated", "delivered"):
            if not _is_exact_int(raw[qf]):
                add("E_QTY_TYPE", f"{p}.{qf}", f"{qf} must be an exact int")
                ok = False
            elif raw[qf] < 0:
                add("E_QTY_RANGE", f"{p}.{qf}", f"{qf} must be >= 0")
                ok = False
        if (
            _is_exact_int(raw["target"])
            and _is_exact_int(raw["delivered"])
            and raw["delivered"] > raw["target"]
        ):
            add("E_QTY_RANGE", f"{p}.delivered", "request delivered cannot exceed target")
            ok = False
        if not isinstance(raw["urgency"], str):
            add("E_TYPE", f"{p}.urgency", "urgency must be a string")
            ok = False
        elif raw["urgency"] not in REQUEST_URGENCIES:
            add("E_ENUM", f"{p}.urgency", f"Invalid urgency {raw['urgency']!r}")
            ok = False
        if not _is_exact_int(raw["version"]) or raw["version"] < 1:
            add("E_VERSION", f"{p}.version", "version must be an exact int >= 1")
            ok = False
        if ok:
            request_ids.add(raw["id"])
            requests.append(
                Request(
                    id=raw["id"],
                    shelterId=raw["shelterId"],
                    item=raw["item"],
                    target=raw["target"],
                    allocated=raw["allocated"],
                    delivered=raw["delivered"],
                    urgency=raw["urgency"],
                    version=raw["version"],
                )
            )

    assignments: list[Assignment] = []
    assignment_ids: set[str] = set()
    for i, raw in enumerate(board["assignments"]):
        p = f"$.assignments[{i}]"
        if not check_fields(
            raw, p, {"id", "bundleId", "volunteerId", "status", "needsReview", "version", "stops"}
        ):
            continue
        ok = True
        if not _is_nonempty_str(raw["id"]):
            add("E_TYPE", f"{p}.id", "id must be a non-empty string")
            ok = False
        elif raw["id"] in assignment_ids:
            add("E_DUP_ID", f"{p}.id", f"Duplicate assignment id {raw['id']!r}")
            ok = False
        if not _is_nonempty_str(raw["bundleId"]):
            add("E_TYPE", f"{p}.bundleId", "bundleId must be a non-empty string")
            ok = False
        if not _is_nonempty_str(raw["volunteerId"]):
            add("E_TYPE", f"{p}.volunteerId", "volunteerId must be a non-empty string")
            ok = False
        elif raw["volunteerId"] == "redacted":
            add("E_REDACTED", f"{p}.volunteerId", "Redacted view is not valid for planner")
            ok = False
        if not isinstance(raw["status"], str):
            add("E_TYPE", f"{p}.status", "status must be a string")
            ok = False
        elif raw["status"] not in ASSIGNMENT_STATUSES:
            add("E_ENUM", f"{p}.status", f"Invalid status {raw['status']!r}")
            ok = False
        if type(raw["needsReview"]) is not bool:
            add("E_TYPE", f"{p}.needsReview", "needsReview must be a bool")
            ok = False
        if not _is_exact_int(raw["version"]) or raw["version"] < 1:
            add("E_VERSION", f"{p}.version", "version must be an exact int >= 1")
            ok = False
        if not isinstance(raw["stops"], list):
            add("E_TYPE", f"{p}.stops", "stops must be a list")
            ok = False
            stops: list[Stop] = []
        else:
            stops = []
            stop_req_ids: set[str] = set()
            for j, sraw in enumerate(raw["stops"]):
                sp = f"{p}.stops[{j}]"
                if not check_fields(sraw, sp, {"requestId", "quantity", "delivered"}):
                    ok = False
                    continue
                sok = True
                if not _is_nonempty_str(sraw["requestId"]):
                    add("E_TYPE", f"{sp}.requestId", "requestId must be a non-empty string")
                    sok = False
                elif sraw["requestId"] in stop_req_ids:
                    add("E_DUP_ID", f"{sp}.requestId", f"Duplicate stop requestId {sraw['requestId']!r}")
                    sok = False
                if not _is_exact_int(sraw["quantity"]):
                    add("E_QTY_TYPE", f"{sp}.quantity", "stop quantity must be an exact int")
                    sok = False
                elif sraw["quantity"] < 1:
                    add("E_QTY_RANGE", f"{sp}.quantity", "stop quantity must be >= 1")
                    sok = False
                if not _is_exact_int(sraw["delivered"]):
                    add("E_QTY_TYPE", f"{sp}.delivered", "stop delivered must be an exact int")
                    sok = False
                elif sraw["delivered"] < 0:
                    add("E_QTY_RANGE", f"{sp}.delivered", "stop delivered must be >= 0")
                    sok = False
                if (
                    _is_exact_int(sraw["quantity"])
                    and _is_exact_int(sraw["delivered"])
                    and sraw["delivered"] > sraw["quantity"]
                ):
                    add("E_QTY_RANGE", f"{sp}.delivered", "stop delivered cannot exceed quantity")
                    sok = False
                if sok:
                    stop_req_ids.add(sraw["requestId"])
                    stops.append(
                        Stop(
                            requestId=sraw["requestId"],
                            quantity=sraw["quantity"],
                            delivered=sraw["delivered"],
                        )
                    )
                else:
                    ok = False
        if ok:
            assignment_ids.add(raw["id"])
            assignments.append(
                Assignment(
                    id=raw["id"],
                    bundleId=raw["bundleId"],
                    volunteerId=raw["volunteerId"],
                    status=raw["status"],
                    needsReview=raw["needsReview"],
                    version=raw["version"],
                    stops=tuple(stops),
                )
            )

    inventory: list[InventoryRow] = []
    for i, raw in enumerate(board["inventory"]):
        p = f"$.inventory[{i}]"
        if not check_fields(raw, p, {"item", "available", "reserved", "inTransit", "delivered"}):
            continue
        ok = True
        if not isinstance(raw["item"], str):
            add("E_TYPE", f"{p}.item", "item must be a string")
            ok = False
        elif raw["item"] not in ITEMS:
            add("E_ENUM", f"{p}.item", f"Invalid item {raw['item']!r}")
            ok = False
        for qf in ("available", "reserved", "inTransit", "delivered"):
            if not _is_exact_int(raw[qf]):
                add("E_QTY_TYPE", f"{p}.{qf}", f"{qf} must be an exact int")
                ok = False
            elif raw[qf] < 0:
                add("E_QTY_RANGE", f"{p}.{qf}", f"{qf} must be >= 0")
                ok = False
        if ok:
            inventory.append(
                InventoryRow(
                    item=raw["item"],
                    available=raw["available"],
                    reserved=raw["reserved"],
                    inTransit=raw["inTransit"],
                    delivered=raw["delivered"],
                )
            )

    if findings:
        retryable = all(f.code in TORN_READ_CODES for f in findings)
        return ValidationResult(ok=False, errors=tuple(findings), snapshot=None, retryable=retryable)

    # Cross-reference & semantic checks
    place_map = {pl.id: pl for pl in places}
    bundle_map = {b.id: b for b in bundles}
    req_map = {r.id: r for r in requests}

    for i, b in enumerate(bundles):
        pl = place_map.get(b.pointId)
        if pl is None:
            add("E_MISSING_REF", f"$.bundles[{i}].pointId", f"Unknown pointId {b.pointId!r}")
        elif pl.role != "collection":
            add("E_ROLE", f"$.bundles[{i}].pointId", f"pointId {b.pointId!r} is not a collection place")

    for i, r in enumerate(requests):
        pl = place_map.get(r.shelterId)
        if pl is None:
            add("E_MISSING_REF", f"$.requests[{i}].shelterId", f"Unknown shelterId {r.shelterId!r}")
        elif pl.role != "shelter":
            add("E_ROLE", f"$.requests[{i}].shelterId", f"shelterId {r.shelterId!r} is not a shelter place")

    live_by_bundle: dict[str, list[Assignment]] = {}
    for i, a in enumerate(assignments):
        if a.status == "reserved" and any(s.delivered for s in a.stops):
            add("E_STATUS_MISMATCH", f"$.assignments[{i}]", "Reserved load has recorded deliveries")
        if a.status == "in_transit" and not any(s.quantity > s.delivered for s in a.stops):
            add("E_STATUS_MISMATCH", f"$.assignments[{i}]", "In-transit load has no outstanding units")
        b = bundle_map.get(a.bundleId)
        if b is None:
            add("E_MISSING_REF", f"$.assignments[{i}].bundleId", f"Unknown bundleId {a.bundleId!r}")
        else:
            if a.status in LIVE_ASSIGNMENT_STATUSES:
                live_by_bundle.setdefault(b.id, []).append(a)
                if sum(s.quantity for s in a.stops) != b.quantity:
                    add("E_TOTALS", f"$.assignments[{i}].stops", "Sum of stop quantities != bundle quantity")
            if a.status in ("reserved", "in_transit", "delivered") and a.status != b.status:
                add(
                    "E_STATUS_MISMATCH",
                    f"$.assignments[{i}].status",
                    f"Assignment status {a.status!r} != bundle status {b.status!r}",
                )

        for j, s in enumerate(a.stops):
            r = req_map.get(s.requestId)
            if r is None:
                add(
                    "E_MISSING_REF",
                    f"$.assignments[{i}].stops[{j}].requestId",
                    f"Unknown requestId {s.requestId!r}",
                )
            else:
                if b is not None and r.item != b.item:
                    add(
                        "E_ITEM_MIX",
                        f"$.assignments[{i}].stops[{j}].requestId",
                        f"Stop request item {r.item!r} != bundle item {b.item!r}",
                    )
                if a.status in LIVE_ASSIGNMENT_STATUSES:
                    own_old = s.quantity - s.delivered
                    if own_old > r.allocated:
                        add(
                            "E_OWN_OLD",
                            f"$.assignments[{i}].stops[{j}]",
                            f"own_old ({own_old}) > request.allocated ({r.allocated})",
                        )

    for b in bundles:
        live = live_by_bundle.get(b.id, [])
        if b.status == "available" and live:
            add("E_STATUS_MISMATCH", f"$.bundles[{b.id}]", "Available bundle has live assignment")
        if scope == "coordinator" and b.status in LIVE_ASSIGNMENT_STATUSES and not live:
            add("E_STATUS_MISMATCH", f"$.bundles[{b.id}]", "Active bundle missing its assignment")
        if len(live) > 1:
            add("E_STATUS_MISMATCH", f"$.bundles[{b.id}]", "Bundle has multiple live assignments")

    if scope == "coordinator":
        # Global-total checks (GET /board exposes only active/live assignments)
        alloc_by_req: dict[str, int] = {r.id: 0 for r in requests}
        live_deliv_by_req: dict[str, int] = {r.id: 0 for r in requests}
        for a in assignments:
            if a.status in LIVE_ASSIGNMENT_STATUSES:
                for s in a.stops:
                    if s.requestId in alloc_by_req:
                        alloc_by_req[s.requestId] += s.quantity - s.delivered
                    if s.requestId in live_deliv_by_req:
                        live_deliv_by_req[s.requestId] += s.delivered

        for i, r in enumerate(requests):
            if r.allocated != alloc_by_req[r.id]:
                add(
                    "E_ALLOC_MISMATCH",
                    f"$.requests[{i}].allocated",
                    f"allocated {r.allocated} != sum of live outstanding {alloc_by_req[r.id]}",
                )
            if r.delivered < live_deliv_by_req[r.id]:
                add(
                    "E_DELIVERED_MISMATCH",
                    f"$.requests[{i}].delivered",
                    f"delivered {r.delivered} < sum of visible live delivered {live_deliv_by_req[r.id]}",
                )
            if r.target < r.allocated + r.delivered:
                for a in assignments:
                    if a.status in LIVE_ASSIGNMENT_STATUSES and any(
                        s.requestId == r.id and (s.quantity - s.delivered) > 0 for s in a.stops
                    ):
                        if not a.needsReview:
                            add(
                                "E_UNREVIEWED_EXCESS",
                                f"$.assignments[{a.id}].needsReview",
                                f"Request {r.id!r} is overcommitted but assignment is not flagged needsReview",
                            )

        # Inventory row completeness: require exactly one row per supported item (blanket, jacket)
        seen_inv_items: set[str] = set()
        for i, inv in enumerate(inventory):
            if inv.item in seen_inv_items:
                add(
                    "E_INVENTORY_DUP",
                    f"$.inventory[{i}].item",
                    f"Duplicate inventory row for item {inv.item!r}",
                )
            else:
                seen_inv_items.add(inv.item)
        for req_item in sorted(ITEMS):
            if req_item not in seen_inv_items:
                add(
                    "E_INVENTORY_MISSING",
                    "$.inventory",
                    f"Missing inventory row for supported item {req_item!r}",
                )

        # Inventory check: available/reserved/inTransit exact from bundles + live assignments;
        # delivered checked by per-item conservation and sum(request.delivered) cross-check.
        live_delivered_by_bundle: dict[str, int] = {}
        for a in assignments:
            if a.status in LIVE_ASSIGNMENT_STATUSES:
                live_delivered_by_bundle[a.bundleId] = sum(s.delivered for s in a.stops)

        for i, inv in enumerate(inventory):
            avail = sum(b.quantity for b in bundles if b.item == inv.item and b.status == "available")
            res = sum(b.quantity for b in bundles if b.item == inv.item and b.status == "reserved")
            in_tr = sum(
                b.quantity - live_delivered_by_bundle.get(b.id, 0)
                for b in bundles
                if b.item == inv.item and b.status == "in_transit"
            )
            if (inv.available, inv.reserved, inv.inTransit) != (avail, res, in_tr):
                add(
                    "E_INVENTORY_MISMATCH",
                    f"$.inventory[{i}]",
                    f"Inventory active buckets for {inv.item!r} do not match derived totals",
                )
            total_bundle_qty = sum(b.quantity for b in bundles if b.item == inv.item)
            if inv.available + inv.reserved + inv.inTransit + inv.delivered != total_bundle_qty:
                add(
                    "E_INVENTORY_MISMATCH",
                    f"$.inventory[{i}]",
                    f"Per-item conservation failed for {inv.item!r}: "
                    f"sum != total bundle quantity ({total_bundle_qty})",
                )
            req_delivered_sum = sum(r.delivered for r in requests if r.item == inv.item)
            if inv.delivered != req_delivered_sum:
                add(
                    "E_DELIVERED_MISMATCH",
                    f"$.inventory[{i}].delivered",
                    f"inventory.delivered ({inv.delivered}) != sum(request.delivered) ({req_delivered_sum}) for {inv.item!r}",
                )

    if findings:
        retryable = all(f.code in TORN_READ_CODES for f in findings)
        return ValidationResult(ok=False, errors=tuple(findings), snapshot=None, retryable=retryable)

    sorted_places = tuple(sorted(places, key=lambda x: x.id))
    sorted_bundles = tuple(sorted(bundles, key=lambda x: x.id))
    sorted_requests = tuple(sorted(requests, key=lambda x: x.id))
    sorted_assignments = tuple(sorted(assignments, key=lambda x: x.id))
    sorted_inventory = tuple(sorted(inventory, key=lambda x: x.item))

    fp = compute_fingerprint(
        {
            "scope": scope,
            "places": [x.__dict__ for x in sorted_places],
            "bundles": [x.__dict__ for x in sorted_bundles],
            "requests": [x.__dict__ for x in sorted_requests],
            "assignments": [
                {**x.__dict__, "stops": [s.__dict__ for s in x.stops]} for x in sorted_assignments
            ],
            "inventory": [x.__dict__ for x in sorted_inventory],
        }
    )

    snapshot = Snapshot(
        scope=scope,
        places=sorted_places,
        bundles=sorted_bundles,
        requests=sorted_requests,
        assignments=sorted_assignments,
        inventory=sorted_inventory,
        fingerprint=fp,
    )
    return ValidationResult(ok=True, errors=(), snapshot=snapshot, retryable=False)
