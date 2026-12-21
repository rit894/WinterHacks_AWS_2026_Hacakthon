from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from backend.algorithms.models import (
    NotReady,
    Request,
    Snapshot,
    Status,
    compute_fingerprint,
)
from backend.algorithms.priority import urgency_rank


@dataclass(frozen=True)
class Limits:
    old_new_union: int = 30
    history_new_union: int = 30

    def __post_init__(self) -> None:
        for value in (self.old_new_union, self.history_new_union):
            if type(value) is not int or not 1 <= value <= 30:
                raise ValueError("Destination limits must be integers from 1 to 30")


@dataclass(frozen=True)
class ProposedStop:
    requestId: str
    quantity: int
    expectedRequestVersion: int
    previousOutstanding: int
    capacity: int
    retained: bool
    rationale: str


@dataclass(frozen=True)
class RemovedStop:
    requestId: str
    previousOutstanding: int
    version: int
    reason: str


@dataclass(frozen=True)
class CapturedVersions:
    assignment: tuple[str, int] | None
    bundle: tuple[str, int] | None
    requests: tuple[tuple[str, int], ...]
    involvedRequests: tuple[str, ...]


@dataclass(frozen=True)
class RedistributionProposal:
    status: Status
    assignmentId: str
    load: int
    shortage: int
    stops: tuple[ProposedStop, ...]
    removed: tuple[RemovedStop, ...]
    unplaced: int
    reasons: tuple[str, ...]
    noop: bool
    captured: CapturedVersions
    inputFingerprint: str
    intentFingerprint: str | None


@dataclass(frozen=True)
class Change:
    entity: str
    id: str
    expectedVersion: int | None = None
    actualVersion: int | None = None
    detail: str = ""


@dataclass(frozen=True)
class FreshnessResult:
    status: Literal["FRESH", "STALE_SNAPSHOT", "INVALID_SNAPSHOT", "INVALID_PROPOSAL"]
    changes: tuple[Change, ...]
    advisory: tuple[Change, ...]
    recomputeRequired: bool


def _empty_captured() -> CapturedVersions:
    return CapturedVersions(
        assignment=None,
        bundle=None,
        requests=(),
        involvedRequests=(),
    )


def _greedy_fill(
    order: list[tuple[Request, int, int]],
    load: int,
) -> tuple[tuple[ProposedStop, ...], int]:
    remaining = load
    stops: list[ProposedStop] = []
    for req, own, cap in order:
        if remaining <= 0:
            break
        qty = min(remaining, cap)
        if qty > 0:
            retained = own > 0
            rationale = (
                f"Allocated {qty} of capacity {cap} "
                f"({'retained' if retained else 'new'}; urgency {req.urgency})"
            )
            stops.append(
                ProposedStop(
                    requestId=req.id,
                    quantity=qty,
                    expectedRequestVersion=req.version,
                    previousOutstanding=own,
                    capacity=cap,
                    retained=retained,
                    rationale=rationale,
                )
            )
            remaining -= qty
    return tuple(stops), remaining


def _within_limits(
    stops: tuple[ProposedStop, ...],
    old_keys: set[str],
    history_keys: set[str],
    limits: Limits,
) -> bool:
    new_keys = {s.requestId for s in stops}
    return (
        len(old_keys | new_keys) <= limits.old_new_union
        and len(history_keys | new_keys) <= limits.history_new_union
    )


def _bounded_order(candidates: list[tuple[Request, int, int]], old: set[str],
                   history: set[str], limits: Limits, load: int) -> list[tuple[Request, int, int]]:
    """Find a feasible subset when the priority and retention orders both fail.

    For a fixed number of entirely new stops the two remaining budgets
    are independent. Within each class the largest capacities dominate.
    """
    old_room = limits.old_new_union - len(old)
    history_room = limits.history_new_union - len(history)
    groups: dict[tuple[bool, bool], list[tuple[Request, int, int]]] = {
        (a, b): [] for a in (True, False) for b in (True, False)
    }
    for row in sorted(candidates, key=lambda x: (-x[2], x[0].id)):
        rid = row[0].id
        groups[rid in old, rid in history].append(row)
    new = groups[False, False]
    for n in range(min(old_room, history_room, len(new)) + 1):
        chosen = (groups[True, True] + groups[True, False][:history_room - n]
                  + groups[False, True][:old_room - n] + new[:n])
        if sum(row[2] for row in chosen) >= load:
            ids = {row[0].id for row in chosen}
            return [row for row in candidates if row[0].id in ids]
    return []


def propose_redistribution(
    snapshot: Snapshot,
    assignment_id: str,
    *,
    limits: Limits = Limits(),
) -> RedistributionProposal:
    if snapshot.scope != "coordinator":
        return RedistributionProposal(
            status="INVALID_SNAPSHOT",
            assignmentId=assignment_id,
            load=0,
            shortage=0,
            stops=(),
            removed=(),
            unplaced=0,
            reasons=("Redistribution requires a coordinator-scope snapshot",),
            noop=False,
            captured=_empty_captured(),
            inputFingerprint=snapshot.fingerprint,
            intentFingerprint=None,
        )

    assignment = next((a for a in snapshot.assignments if a.id == assignment_id), None)
    if assignment is None:
        return RedistributionProposal(
            status="INVALID_SNAPSHOT",
            assignmentId=assignment_id,
            load=0,
            shortage=0,
            stops=(),
            removed=(),
            unplaced=0,
            reasons=(f"Assignment {assignment_id!r} not found (E_MISSING_REF)",),
            noop=False,
            captured=_empty_captured(),
            inputFingerprint=snapshot.fingerprint,
            intentFingerprint=None,
        )

    bundle = next((b for b in snapshot.bundles if b.id == assignment.bundleId), None)
    if bundle is None:
        return RedistributionProposal(
            status="INVALID_SNAPSHOT",
            assignmentId=assignment_id,
            load=0,
            shortage=0,
            stops=(),
            removed=(),
            unplaced=0,
            reasons=(f"Bundle {assignment.bundleId!r} not found (E_MISSING_REF)",),
            noop=False,
            captured=_empty_captured(),
            inputFingerprint=snapshot.fingerprint,
            intentFingerprint=None,
        )

    if assignment.status != "in_transit":
        return RedistributionProposal(
            status="NOT_APPLICABLE",
            assignmentId=assignment_id,
            load=0,
            shortage=0,
            stops=(),
            removed=(),
            unplaced=0,
            reasons=(f"Assignment status is {assignment.status!r}; only in_transit can be redistributed",),
            noop=False,
            captured=CapturedVersions(
                assignment=(assignment.id, assignment.version),
                bundle=(bundle.id, bundle.version),
                requests=(),
                involvedRequests=(),
            ),
            inputFingerprint=snapshot.fingerprint,
            intentFingerprint=None,
        )

    old = {s.requestId: s.quantity - s.delivered for s in assignment.stops if s.quantity - s.delivered > 0}
    history = {s.requestId: s.delivered for s in assignment.stops if s.delivered > 0}
    load = sum(old.values())
    if load == 0:
        return RedistributionProposal(
            status="NOT_APPLICABLE",
            assignmentId=assignment_id,
            load=0,
            shortage=0,
            stops=(),
            removed=(),
            unplaced=0,
            reasons=("Nothing left to move (load is 0)",),
            noop=False,
            captured=CapturedVersions(
                assignment=(assignment.id, assignment.version),
                bundle=(bundle.id, bundle.version),
                requests=(),
                involvedRequests=(),
            ),
            inputFingerprint=snapshot.fingerprint,
            intentFingerprint=None,
        )

    place_map = {p.id: p for p in snapshot.places}
    req_map = {r.id: r for r in snapshot.requests}

    cands: list[tuple[Request, int, int]] = []
    for r in snapshot.requests:
        if r.item != bundle.item:
            continue
        pl = place_map.get(r.shelterId)
        if pl is None or pl.role != "shelter":
            continue
        own = old.get(r.id, 0)
        other = r.allocated - own
        if other < 0:
            return RedistributionProposal(
                status="INVALID_SNAPSHOT",
                assignmentId=assignment_id,
                load=load,
                shortage=load,
                stops=(),
                removed=(),
                unplaced=load,
                reasons=(f"Negative other_alloc for request {r.id!r} (E_OWN_OLD)",),
                noop=False,
                captured=_empty_captured(),
                inputFingerprint=snapshot.fingerprint,
                intentFingerprint=None,
            )
        cap = max(0, r.target - r.delivered - other)
        if cap > 0:
            cands.append((r, own, cap))

    total_cap = sum(cap for _, _, cap in cands)
    old_keys = set(old.keys())
    history_keys = set(history.keys())
    reasons: list[str] = []

    # Pass 1: policy order (-urgency_rank, retained_first, -cap, id)
    order1 = sorted(
        cands,
        key=lambda x: (-urgency_rank(x[0].urgency), 0 if x[1] > 0 else 1, -x[2], x[0].id),
    )
    stops, shortage = _greedy_fill(order1, load)

    if not _within_limits(stops, old_keys, history_keys, limits):
        # Pass 2: limit-minimising heuristic (retained or history first, -cap, id)
        order2 = sorted(
            cands,
            key=lambda x: (0 if (x[1] > 0 or x[0].id in history_keys) else 1, -x[2], x[0].id),
        )
        stops2, shortage2 = _greedy_fill(order2, load)
        if total_cap >= load and not _within_limits(stops2, old_keys, history_keys, limits):
            exact = _bounded_order(order1, old_keys, history_keys, limits, load)
            stops2, shortage2 = _greedy_fill(exact, load)
        if shortage2 == 0 and _within_limits(stops2, old_keys, history_keys, limits):
            stops, shortage = stops2, shortage2
            status = "READY"
            reasons.append("reordered to fit backend limits")
        else:
            if total_cap >= load:
                status: Status = "LIMIT_EXCEEDED"
                reasons.append(
                    f"Sufficient capacity ({total_cap} >= {load}), but plan exceeds backend stop limits "
                    f"(old+new<={limits.old_new_union}, history+new<={limits.history_new_union})"
                )
            else:
                status = "INSUFFICIENT_CAPACITY"
                reasons.append(
                    f"Insufficient capacity for load {load}: placed {load - shortage}, shortage {shortage}"
                )
    elif shortage == 0:
        status = "READY"
    else:
        status = "INSUFFICIENT_CAPACITY"
        reasons.append(
            f"Insufficient capacity for load {load}: placed {load - shortage}, shortage {shortage}"
        )

    new_ids = {s.requestId for s in stops}
    removed: list[RemovedStop] = []
    for rid in sorted(old_keys):
        if rid not in new_ids:
            r = req_map[rid]
            removed.append(
                RemovedStop(
                    requestId=rid,
                    previousOutstanding=old[rid],
                    version=r.version,
                    reason="capacity_zero_or_reassigned",
                )
            )

    noop = status == "READY" and {s.requestId: s.quantity for s in stops} == old

    involved_ids = sorted(old_keys | new_ids)
    captured_ids = sorted(old_keys | new_ids | {r.id for r, _, _ in cands})
    captured = CapturedVersions(
        assignment=(assignment.id, assignment.version),
        bundle=(bundle.id, bundle.version),
        requests=tuple((rid, req_map[rid].version) for rid in captured_ids if rid in req_map),
        involvedRequests=tuple(involved_ids),
    )

    intent_fp: str | None = None
    if status == "READY":
        body = {
            "expectedVersion": assignment.version,
            "stops": [
                {
                    "requestId": s.requestId,
                    "quantity": s.quantity,
                    "expectedRequestVersion": s.expectedRequestVersion,
                }
                for s in stops
            ],
        }
        if removed:
            body["removedVersions"] = {r.requestId: r.version for r in removed}
        intent_fp = compute_fingerprint({"assignmentId": assignment_id, "body": body})

    return RedistributionProposal(
        status=status,
        assignmentId=assignment_id,
        load=load,
        shortage=shortage,
        stops=stops,
        removed=tuple(removed),
        unplaced=shortage,
        reasons=tuple(reasons),
        noop=noop,
        captured=captured,
        inputFingerprint=snapshot.fingerprint,
        intentFingerprint=intent_fp,
    )


def explain_shortage(proposal: RedistributionProposal) -> tuple[str, ...]:
    lines: list[str] = []
    if proposal.status == "READY":
        lines.append(f"Ready: full load {proposal.load} placed across {len(proposal.stops)} stop(s).")
    elif proposal.status == "LIMIT_EXCEEDED":
        lines.append(
            f"Backend limit exceeded for load {proposal.load}: capacity exists within the board, "
            "but the plan exceeds the allowed destination count."
        )
    elif proposal.status == "INSUFFICIENT_CAPACITY":
        lines.append(
            f"Shortage of {proposal.shortage} out of load {proposal.load} "
            f"({proposal.load - proposal.shortage} placed)."
        )
    else:
        lines.append(f"Status {proposal.status} for assignment {proposal.assignmentId}.")
    lines.extend(proposal.reasons)
    return tuple(lines)


def _validate_captured(proposal: RedistributionProposal) -> list[Change]:
    issues: list[Change] = []
    cap = proposal.captured

    if (not isinstance(cap, CapturedVersions) or not isinstance(cap.requests, tuple)
            or not isinstance(cap.involvedRequests, tuple)
            or not isinstance(proposal.stops, tuple) or not isinstance(proposal.removed, tuple)
            or not all(isinstance(s, ProposedStop) for s in proposal.stops)
            or not all(isinstance(s, RemovedStop) for s in proposal.removed)
            or not isinstance(proposal.reasons, tuple)
            or not all(isinstance(r, str) for r in proposal.reasons)):
        return [Change("proposal", "structure", detail="Malformed proposal fields")]

    def _valid_pair(pair: object) -> bool:
        return (
            isinstance(pair, tuple)
            and len(pair) == 2
            and isinstance(pair[0], str)
            and len(pair[0]) >= 1
            and type(pair[1]) is int
            and pair[1] >= 1
        )

    if not isinstance(proposal.assignmentId, str) or len(proposal.assignmentId) < 1:
        issues.append(Change("proposal", "assignmentId", detail="assignmentId must be a non-empty string"))

    if not _valid_pair(cap.assignment):
        issues.append(Change("proposal", "captured.assignment", detail="captured.assignment must be (non-empty str, int >= 1)"))
    elif proposal.assignmentId and cap.assignment is not None and cap.assignment[0] != proposal.assignmentId:
        issues.append(Change("proposal", "captured.assignment", detail="captured.assignment id must equal assignmentId"))

    if not _valid_pair(cap.bundle):
        issues.append(Change("proposal", "captured.bundle", detail="captured.bundle must be (non-empty str, int >= 1)"))

    req_ids: list[str] = []
    if not cap.requests:
        issues.append(Change("proposal", "captured.requests", detail="captured.requests must be non-empty"))
    else:
        seen: set[str] = set()
        for entry in cap.requests:
            if not _valid_pair(entry):
                issues.append(Change("proposal", "captured.requests", detail="Each captured.requests entry must be (non-empty str, int >= 1)"))
                break
            if entry[0] in seen:
                issues.append(Change("proposal", "captured.requests", detail=f"Duplicate request id {entry[0]!r} in captured.requests"))
                break
            seen.add(entry[0])
            req_ids.append(entry[0])

    if not cap.involvedRequests:
        issues.append(Change("proposal", "captured.involvedRequests", detail="captured.involvedRequests must be non-empty"))
    else:
        seen_inv: set[str] = set()
        req_id_set = set(req_ids)
        for rid in cap.involvedRequests:
            if not isinstance(rid, str) or len(rid) < 1:
                issues.append(Change("proposal", "captured.involvedRequests", detail="involvedRequests entries must be non-empty strings"))
                break
            if rid in seen_inv:
                issues.append(Change("proposal", "captured.involvedRequests", detail=f"Duplicate id {rid!r} in involvedRequests"))
                break
            if req_id_set and rid not in req_id_set:
                issues.append(Change("proposal", "captured.involvedRequests", detail=f"involvedRequests id {rid!r} absent from captured.requests"))
                break
            seen_inv.add(rid)

    if not issues:
        problem = _intent_error(proposal)
        if problem:
            issues.append(Change("proposal", "intent", detail=problem))
    return issues


def _intent_error(p: RedistributionProposal) -> str | None:
    """Only complete READY proposals may be checked or materialized."""
    def count(n: object, minimum: int = 0) -> bool:
        return type(n) is int and n >= minimum

    if (p.status != "READY" or not count(p.load, 1)
            or not count(p.shortage) or p.shortage or not count(p.unplaced) or p.unplaced
            or type(p.noop) is not bool or not isinstance(p.inputFingerprint, str)
            or not p.inputFingerprint or not p.stops):
        return "Expected a complete READY proposal"
    versions = dict(p.captured.requests)
    seen: set[str] = set()
    for row in (*p.stops, *p.removed):
        rid = row.requestId
        if not isinstance(rid, str) or not rid or rid in seen:
            return "Invalid or repeated destination"
        seen.add(rid)
        if isinstance(row, ProposedStop):
            version = row.expectedRequestVersion
            if (not count(row.quantity, 1) or not count(row.capacity, row.quantity)
                    or not count(row.previousOutstanding)
                    or row.retained is not (row.previousOutstanding > 0)
                    or not isinstance(row.rationale, str)):
                return "Invalid proposed stop"
        else:
            version = row.version
            if not count(row.previousOutstanding, 1) or not isinstance(row.reason, str):
                return "Invalid removed stop"
        if not count(version, 1) or versions.get(rid) != version:
            return "Missing or inconsistent destination version"
    if len(seen) > Limits().old_new_union:
        return "Too many affected destinations"
    if seen != set(p.captured.involvedRequests):
        return "Involved requests must cover exactly the proposed and removed stops"
    if (sum(s.quantity for s in p.stops) != p.load
            or sum(s.previousOutstanding for s in (*p.stops, *p.removed)) != p.load):
        return "Outstanding load mismatch"
    if p.noop != (not p.removed and all(s.previousOutstanding == s.quantity for s in p.stops)):
        return "Inconsistent noop flag"
    if compute_fingerprint({"assignmentId": p.assignmentId, "body": _body(p)}) != p.intentFingerprint:
        return "Intent fingerprint mismatch"
    return None


def check_freshness(
    proposal: RedistributionProposal,
    fresh: Snapshot,
) -> FreshnessResult:
    if fresh.scope != "coordinator":
        return FreshnessResult(
            status="INVALID_SNAPSHOT",
            changes=(
                Change(
                    entity="snapshot",
                    id="scope",
                    detail="Fresh snapshot must have coordinator scope",
                ),
            ),
            advisory=(),
            recomputeRequired=True,
        )

    prop_issues = _validate_captured(proposal)
    if prop_issues:
        return FreshnessResult(
            status="INVALID_PROPOSAL",
            changes=tuple(prop_issues),
            advisory=(),
            recomputeRequired=True,
        )

    changes: list[Change] = []
    advisory: list[Change] = []

    if proposal.captured.assignment is not None:
        aid, exp_ver = proposal.captured.assignment
        actual_a = next((a for a in fresh.assignments if a.id == aid), None)
        if actual_a is None:
            changes.append(Change("assignment", aid, exp_ver, None, "Assignment missing"))
        elif actual_a.version != exp_ver:
            changes.append(Change("assignment", aid, exp_ver, actual_a.version, "Version changed"))

        elif proposal.captured.bundle is not None:
            old = {s.requestId: s.quantity - s.delivered for s in actual_a.stops
                   if s.quantity > s.delivered}
            recorded = {s.requestId: s.previousOutstanding for s in (*proposal.stops, *proposal.removed)
                        if s.previousOutstanding}
            history = {s.requestId for s in actual_a.stops if s.delivered > 0}
            if (not _within_limits(proposal.stops, set(old), history, Limits())
                    or actual_a.bundleId != proposal.captured.bundle[0] or old != recorded
                    or actual_a.status != "in_transit"):
                return FreshnessResult("INVALID_PROPOSAL", (
                    Change("assignment", aid, detail="Bundle or outstanding destinations disagree"),
                ), (), True)

    if proposal.captured.bundle is not None:
        bid, exp_ver = proposal.captured.bundle
        actual_b = next((b for b in fresh.bundles if b.id == bid), None)
        if actual_b is None:
            changes.append(Change("bundle", bid, exp_ver, None, "Bundle missing"))
        elif actual_b.version != exp_ver:
            changes.append(Change("bundle", bid, exp_ver, actual_b.version, "Version changed"))

    req_map = {r.id: r for r in fresh.requests}
    involved = set(proposal.captured.involvedRequests)
    for rid, exp_ver in proposal.captured.requests:
        actual_r = req_map.get(rid)
        if actual_r is None:
            chg = Change("request", rid, exp_ver, None, "Request missing")
            if rid in involved:
                changes.append(chg)
            else:
                advisory.append(chg)
        elif actual_r.version != exp_ver:
            chg = Change("request", rid, exp_ver, actual_r.version, "Version changed")
            if rid in involved:
                changes.append(chg)
            else:
                advisory.append(chg)

    if not changes:
        assert actual_b is not None
        for stop in proposal.stops:
            req = req_map[stop.requestId]
            capacity = max(0, req.target - req.delivered - (req.allocated - stop.previousOutstanding))
            if req.item != actual_b.item or stop.capacity != capacity:
                return FreshnessResult("INVALID_PROPOSAL", (
                    Change("request", req.id, detail="Item or capacity mismatch"),
                ), (), True)

    if changes:
        return FreshnessResult(
            status="STALE_SNAPSHOT",
            changes=tuple(changes),
            advisory=tuple(advisory),
            recomputeRequired=True,
        )
    return FreshnessResult(
        status="FRESH",
        changes=(),
        advisory=tuple(advisory),
        recomputeRequired=False,
    )


def materialize_reallocate_body(proposal: RedistributionProposal) -> dict[str, object]:
    if proposal.status != "READY":
        raise NotReady(f"Cannot materialize proposal with status {proposal.status!r}")
    issues = _validate_captured(proposal)
    if issues:
        raise NotReady(issues[0].detail)
    return _body(proposal)


def _body(proposal: RedistributionProposal) -> dict[str, object]:
    assert proposal.captured.assignment is not None
    return {
        **({"removedVersions": {r.requestId: r.version for r in proposal.removed}} if proposal.removed else {}),
        "expectedVersion": proposal.captured.assignment[1],
        "stops": [
            {
                "requestId": s.requestId,
                "quantity": s.quantity,
                "expectedRequestVersion": s.expectedRequestVersion,
            }
            for s in proposal.stops
        ],
    }
