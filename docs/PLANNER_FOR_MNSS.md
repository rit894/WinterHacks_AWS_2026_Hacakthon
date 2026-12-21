# WarmRoute Planner — Handoff for MNSS (Frontend)

Pure, deterministic recommendation engine on branch `RVVK` (`backend/algorithms/`). It never writes to the database, never calls the API, and never creates idempotency keys.

## 1. How to Get Planner Output
- **Today (approved transport):** CLI subprocess: `python -B -m backend.algorithms.cli <subcommand> [options]`
  - `recommend-claims --board FILE [--volunteer ID]`
  - `redistribute --board FILE --assignment ID`
  - `freshness --proposal FILE --board FILE`
- **Future option:** a loopback HTTP preview adapter in `local/` only if Rith and MNSS agree later.
- **Input snapshot:** always fetch `GET /board` using the **`demo-coordinator`** identity for redistribution and freshness checks. (Volunteer boards are scoped and only usable for `recommend-claims --volunteer ID`.)

## 2. Exit Codes & Status List

| Exit | Status | Meaning | UI Action |
|---:|---|---|---|
| `0` | `READY` | Valid plan/recommendation; `requestBody` is present | Show as read-only **Preview**; enable **Approve** |
| `0` | `FRESH` | Captured versions match the fresh board | Safe to proceed to approval (note any `advisory` entries) |
| `2` | `NO_ELIGIBLE_REQUEST` | No available bundle fits any request's open need (no splitting) | Show empty state; no claim button |
| `2` | `INSUFFICIENT_CAPACITY` | Not enough capacity to place the full remaining load `L` | Show exact `shortage`, clear **not ready** state, **no Approve button** |
| `2` | `LIMIT_EXCEEDED` | Capacity exists, but plan exceeds backend 30-destination limits | Show `reasons` distinguishing limit from shortage; **no Approve button** |
| `2` | `NOT_APPLICABLE` | Assignment is not `in_transit` or remaining load is 0 | Show reason text; no Approve button |
| `2` | `STALE_SNAPSHOT` | Assignment, bundle, or an involved request (including removed old destinations) changed version | Refetch `GET /board`, recompute, and show the new proposal before any approval |
| `1` | `INVALID_SNAPSHOT` | Board JSON failed validation (error JSON on `stderr`) | Show error message; refresh board |

## 3. JSON Fields
Every CLI response on `stdout` is canonical sorted-key JSON with:
- `status` — status string from the table above
- `reasons` — array of human-readable strings
- `stops` — proposed stops (`requestId`, `quantity` outstanding only, `expectedRequestVersion`, `previousOutstanding`, `capacity`, `retained`, `rationale`)
- `shortage` / `unplaced` — integer units not placed (`0` when `READY`)
- `removed` — old destinations dropped (`requestId`, `previousOutstanding`, `version`, `reason`)
- `captured` — captured versions (`assignment`, `bundle`, `requests`, `involvedRequests`)
- `inputFingerprint` — SHA-256 of the canonical input snapshot
- `intentFingerprint` — SHA-256 of `{assignmentId, body}` (use to recognise identical intent for idempotency-key reuse)
- `requestBody` — **present ONLY when `status == "READY"`**. Exact body for `POST /bundles/{id}/claim` or `POST /assignments/{id}/reallocate`.

Real generated examples: [`docs/planner_examples/`](planner_examples/README.md).

## 4. Strict UI Rules
1. Show every planner recommendation as **read-only** ("Preview — nothing changed yet").
2. Enable **Approve** **only** when `status === "READY"` and `requestBody` exists.
3. For `INSUFFICIENT_CAPACITY`, display the exact `shortage` and a clear **"not ready"** state with **no Approve button**.
4. For `LIMIT_EXCEEDED`, display the `reasons` (never say "no capacity").
5. For `STALE_SNAPSHOT`, refetch `GET /board`, recompute, and show the new proposal before allowing approval.
6. On HTTP `409` from the backend, refresh `GET /board` and recompute.
7. Approve by sending the existing `POST /assignments/{id}/reallocate` with the exact `requestBody` and a **stable `Idempotency-Key`** kept across retries of the same attempt (never create a new key while the first outcome is unknown).
8. `needsReview === true` blocks `pickup` and `receive` on the backend (`409`). Disable those buttons and show "Route under review."

### Approval and retries

Pass the complete, unedited READY redistribution output to freshness with a newly read coordinator board. Require FRESH for the same intent before submitting the original requestBody. A null reasons list, incomplete affected requests, inconsistent body or altered quantities must block submission. On INVALID_PROPOSAL discard the preview and generate a new one. Require fresh explicit approval after recomputing. A READY noop may still need approval to clear needsReview.

On 503 or unknown outcome keep the identical user, route, body and idempotency key for retry. Never auto-submit a recomputed plan. Freshness is a preflight check. When a plan drops outstanding stops, send exactly their request IDs and original snapshot versions in `removedVersions`. Omit the field otherwise. The server rejects incomplete coverage with 400 and version drift with 409. Refresh the board and obtain fresh approval after a conflict.
