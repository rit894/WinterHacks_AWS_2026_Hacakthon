from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, NoReturn

from backend.algorithms.allocation import materialize_claim_body, recommend_claims
from backend.algorithms.models import (
    canonical_json,
    compute_fingerprint,
    validate_snapshot,
)
from backend.algorithms.redistribution import (
    CapturedVersions,
    ProposedStop,
    RemovedStop,
    RedistributionProposal,
    check_freshness,
    explain_shortage,
    materialize_reallocate_body,
    propose_redistribution,
)


def _emit_error(
    message: str,
    *,
    status: str = "INVALID_INPUT",
    errors: list[dict[str, str]] | None = None,
    retryable: bool = False,
) -> NoReturn:
    payload: dict[str, Any] = {
        "error": message,
        "retryable": retryable,
        "status": status,
    }
    if errors is not None:
        payload["errors"] = errors
    sys.stderr.write(canonical_json(payload) + "\n")
    raise SystemExit(1)


class _JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        _emit_error(message, status="BAD_ARGUMENTS")


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate object field")
    return obj


def _invalid_constant(value: str) -> NoReturn:
    raise ValueError(f"Non-JSON number {value}")


def _read_json(source: str) -> Any:
    try:
        if source == "-":
            raw = sys.stdin.read().removeprefix("\ufeff")
        else:
            raw = Path(source).read_text(encoding="utf-8-sig")
        return json.loads(raw, object_pairs_hook=_unique_fields, parse_constant=_invalid_constant)
    except OSError as exc:
        _emit_error(f"Failed to read {source!r}: {exc}", status="IO_ERROR")
    except (ValueError, RecursionError) as exc:
        _emit_error(f"Invalid JSON in {source!r}: {exc}", status="INVALID_JSON")


def _unwrap_board(data: Any) -> Any:
    if (
        isinstance(data, dict)
        and set(data.keys()) <= {"_meta", "_notice", "board"}
        and isinstance(data.get("board"), dict)
    ):
        return data["board"]
    return data


def _load_validated_snapshot(source: str, *, scope: str) -> Any:
    data = _unwrap_board(_read_json(source))
    res = validate_snapshot(data, scope=scope)  # type: ignore[arg-type]
    if not res.ok or res.snapshot is None:
        _emit_error(
            "Snapshot validation failed",
            status="INVALID_SNAPSHOT",
            errors=[{"code": f.code, "message": f.message, "path": f.path} for f in res.errors],
            retryable=res.retryable,
        )
    return res.snapshot


def _cmd_recommend_claims(args: argparse.Namespace) -> int:
    scope = "volunteer" if args.volunteer else "coordinator"
    snap = _load_validated_snapshot(args.board, scope=scope)
    recs = recommend_claims(snap)

    per_bundle_out: list[dict[str, Any]] = []
    bundle_versions: dict[str, int] = {}
    req_versions: dict[str, int] = {}
    top_body: dict[str, Any] | None = None
    top_bundle_id: str | None = None

    for bundle_id, candidates in recs.perBundle:
        cand_list: list[dict[str, Any]] = []
        for c in candidates:
            bundle_versions[c.bundleId] = c.expectedBundleVersion
            req_versions[c.requestId] = c.expectedRequestVersion
            body = materialize_claim_body(c)
            if top_body is None:
                top_body = body
                top_bundle_id = c.bundleId
            cand_list.append(
                {
                    "body": body,
                    "bundleId": c.bundleId,
                    "expectedBundleVersion": c.expectedBundleVersion,
                    "expectedRequestVersion": c.expectedRequestVersion,
                    "openNeed": c.openNeed,
                    "quantity": c.quantity,
                    "rank": c.rank,
                    "rationale": list(c.rationale),
                    "requestId": c.requestId,
                    "slack": c.slack,
                    "urgency": c.urgency,
                }
            )
        per_bundle_out.append({"bundleId": bundle_id, "candidates": cand_list})

    intent_fp = (
        compute_fingerprint({"bundleId": top_bundle_id, "body": top_body})
        if recs.status == "READY" and top_body is not None
        else None
    )

    reasons = [f"{bid}: {reason}" for bid, reason in recs.skipped]
    output: dict[str, Any] = {
        "captured": {
            "bundles": [[bid, ver] for bid, ver in sorted(bundle_versions.items())],
            "requests": [[rid, ver] for rid, ver in sorted(req_versions.items())],
        },
        "inputFingerprint": snap.fingerprint,
        "intentFingerprint": intent_fp,
        "perBundle": per_bundle_out,
        "reasons": reasons,
        "removed": [],
        "shortage": 0,
        "skipped": [{"bundleId": bid, "reason": reason} for bid, reason in recs.skipped],
        "status": recs.status,
        "stops": [],
    }
    if recs.status == "READY" and top_body is not None:
        output["requestBody"] = top_body

    sys.stdout.write(canonical_json(output) + "\n")
    return 0 if recs.status == "READY" else 2


def _cmd_redistribute(args: argparse.Namespace) -> int:
    snap = _load_validated_snapshot(args.board, scope="coordinator")
    proposal = propose_redistribution(snap, args.assignment)
    if proposal.status == "INVALID_SNAPSHOT":
        _emit_error(
            "; ".join(proposal.reasons) or "Invalid snapshot for redistribution",
            status="INVALID_SNAPSHOT",
        )

    reasons = list(explain_shortage(proposal))
    output: dict[str, Any] = {
        "assignmentId": proposal.assignmentId,
        "captured": {
            "assignment": list(proposal.captured.assignment) if proposal.captured.assignment else None,
            "bundle": list(proposal.captured.bundle) if proposal.captured.bundle else None,
            "involvedRequests": list(proposal.captured.involvedRequests),
            "requests": [[rid, ver] for rid, ver in proposal.captured.requests],
        },
        "inputFingerprint": proposal.inputFingerprint,
        "intentFingerprint": proposal.intentFingerprint,
        "load": proposal.load,
        "noop": proposal.noop,
        "reasons": reasons,
        "removed": [
            {
                "previousOutstanding": r.previousOutstanding,
                "reason": r.reason,
                "requestId": r.requestId,
                "version": r.version,
            }
            for r in proposal.removed
        ],
        "shortage": proposal.shortage,
        "status": proposal.status,
        "stops": [
            {
                "capacity": s.capacity,
                "expectedRequestVersion": s.expectedRequestVersion,
                "previousOutstanding": s.previousOutstanding,
                "quantity": s.quantity,
                "rationale": s.rationale,
                "requestId": s.requestId,
                "retained": s.retained,
            }
            for s in proposal.stops
        ],
        "unplaced": proposal.unplaced,
    }
    if proposal.status == "READY":
        output["requestBody"] = materialize_reallocate_body(proposal)

    sys.stdout.write(canonical_json(output) + "\n")
    return 0 if proposal.status == "READY" else 2


def _parse_pair(value: Any, label: str) -> tuple[str, int]:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or not isinstance(value[0], str)
        or len(value[0]) < 1
        or type(value[1]) is not int
        or value[1] < 1
    ):
        _emit_error(f"{label} must be [non-empty string id, int >= 1]", status="INVALID_PROPOSAL")
    return (value[0], value[1])


def _parse_proposal_for_freshness(raw: Any) -> RedistributionProposal:
    if not isinstance(raw, dict) or not isinstance(raw.get("captured"), dict):
        _emit_error("Proposal JSON must be an object containing 'captured'", status="INVALID_PROPOSAL")
    assignment_id = raw.get("assignmentId")
    if not isinstance(assignment_id, str) or len(assignment_id) < 1:
        _emit_error("assignmentId must be a non-empty string", status="INVALID_PROPOSAL")
    cap = raw["captured"]
    assignment = _parse_pair(cap.get("assignment"), "captured.assignment")
    if assignment[0] != assignment_id:
        _emit_error("captured.assignment id must equal assignmentId", status="INVALID_PROPOSAL")
    bundle = _parse_pair(cap.get("bundle"), "captured.bundle")

    reqs_raw = cap.get("requests")
    if not isinstance(reqs_raw, list) or not reqs_raw:
        _emit_error("captured.requests must be a non-empty list", status="INVALID_PROPOSAL")
    reqs: list[tuple[str, int]] = []
    seen_reqs: set[str] = set()
    for idx, entry in enumerate(reqs_raw):
        pair = _parse_pair(entry, f"captured.requests[{idx}]")
        if pair[0] in seen_reqs:
            _emit_error(f"Duplicate request id {pair[0]!r} in captured.requests", status="INVALID_PROPOSAL")
        seen_reqs.add(pair[0])
        reqs.append(pair)

    involved_raw = cap.get("involvedRequests")
    if not isinstance(involved_raw, list) or not involved_raw:
        _emit_error("captured.involvedRequests must be a non-empty list", status="INVALID_PROPOSAL")
    involved: list[str] = []
    seen_inv: set[str] = set()
    for idx, rid in enumerate(involved_raw):
        if not isinstance(rid, str) or len(rid) < 1:
            _emit_error(f"captured.involvedRequests[{idx}] must be a non-empty string", status="INVALID_PROPOSAL")
        if rid in seen_inv:
            _emit_error(f"Duplicate id {rid!r} in captured.involvedRequests", status="INVALID_PROPOSAL")
        if rid not in seen_reqs:
            _emit_error(
                f"captured.involvedRequests[{idx}] {rid!r} absent from captured.requests",
                status="INVALID_PROPOSAL",
            )
        seen_inv.add(rid)
        involved.append(rid)

    captured = CapturedVersions(
        assignment=assignment,
        bundle=bundle,
        requests=tuple(reqs),
        involvedRequests=tuple(involved),
    )
    reasons = raw.get("reasons")
    if not isinstance(reasons, list) or not all(isinstance(r, str) for r in reasons):
        _emit_error("reasons must be a list of strings", status="INVALID_PROPOSAL")
    if not isinstance(raw.get("stops"), list) or not isinstance(raw.get("removed"), list):
        _emit_error("stops and removed must be arrays", status="INVALID_PROPOSAL")
    try:
        proposal = RedistributionProposal(
            status=raw["status"], assignmentId=assignment_id, load=raw["load"],
            shortage=raw["shortage"], unplaced=raw["unplaced"],
            stops=tuple(ProposedStop(**row) for row in raw["stops"]),
            removed=tuple(RemovedStop(**row) for row in raw["removed"]),
            reasons=tuple(reasons), noop=raw["noop"], captured=captured,
            inputFingerprint=raw["inputFingerprint"], intentFingerprint=raw["intentFingerprint"],
        )
        expected = materialize_reallocate_body(proposal)
        if canonical_json(raw.get("requestBody")) != canonical_json(expected):
            _emit_error("requestBody disagrees with proposal", status="INVALID_PROPOSAL")
    except (KeyError, TypeError, ValueError, RecursionError) as exc:
        _emit_error(f"Invalid redistribution proposal: {exc}", status="INVALID_PROPOSAL")
    return proposal


def _cmd_freshness(args: argparse.Namespace) -> int:
    if args.proposal == "-" and args.board == "-":
        _emit_error("Cannot read both --proposal and --board from stdin", status="BAD_ARGUMENTS")
    proposal_raw = _read_json(args.proposal)
    proposal = _parse_proposal_for_freshness(proposal_raw)
    fresh_snap = _load_validated_snapshot(args.board, scope="coordinator")
    result = check_freshness(proposal, fresh_snap)

    if result.status == "INVALID_PROPOSAL":
        _emit_error("; ".join(c.detail for c in result.changes), status="INVALID_PROPOSAL")

    output: dict[str, Any] = {
        "advisory": [
            {
                "actualVersion": c.actualVersion,
                "detail": c.detail,
                "entity": c.entity,
                "expectedVersion": c.expectedVersion,
                "id": c.id,
            }
            for c in result.advisory
        ],
        "captured": {
            "assignment": list(proposal.captured.assignment) if proposal.captured.assignment else None,
            "bundle": list(proposal.captured.bundle) if proposal.captured.bundle else None,
            "involvedRequests": list(proposal.captured.involvedRequests),
            "requests": [[rid, ver] for rid, ver in proposal.captured.requests],
        },
        "changes": [
            {
                "actualVersion": c.actualVersion,
                "detail": c.detail,
                "entity": c.entity,
                "expectedVersion": c.expectedVersion,
                "id": c.id,
            }
            for c in result.changes
        ],
        "inputFingerprint": fresh_snap.fingerprint,
        "intentFingerprint": proposal.intentFingerprint,
        "reasons": [f"{c.entity} {c.id}: {c.detail}" for c in result.changes],
        "recomputeRequired": result.recomputeRequired,
        "removed": [],
        "shortage": 0,
        "status": result.status,
        "stops": [],
    }
    sys.stdout.write(canonical_json(output) + "\n")
    if result.status == "FRESH":
        return 0
    if result.status == "STALE_SNAPSHOT":
        return 2
    return 1


def build_parser() -> _JsonArgumentParser:
    parser = _JsonArgumentParser(prog="python -B -m backend.algorithms.cli")
    sub = parser.add_subparsers(dest="command", required=True)

    p_claims = sub.add_parser("recommend-claims", help="Recommend whole-bundle claim candidates")
    p_claims.add_argument("--board", required=True, help="Path to board JSON file or '-' for stdin")
    p_claims.add_argument("--volunteer", required=False, help="Optional volunteer ID (uses volunteer scope)")
    p_claims.set_defaults(func=_cmd_recommend_claims)

    p_red = sub.add_parser("redistribute", help="Propose safe redistribution for an in-transit assignment")
    p_red.add_argument("--board", required=True, help="Path to board JSON file or '-' for stdin")
    p_red.add_argument("--assignment", required=True, help="Assignment ID")
    p_red.set_defaults(func=_cmd_redistribute)

    p_fresh = sub.add_parser("freshness", help="Check proposal freshness against a newer coordinator board")
    p_fresh.add_argument("--proposal", required=True, help="Path to redistribute JSON output or '-' for stdin")
    p_fresh.add_argument("--board", required=True, help="Path to fresh board JSON file or '-' for stdin")
    p_fresh.set_defaults(func=_cmd_freshness)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
