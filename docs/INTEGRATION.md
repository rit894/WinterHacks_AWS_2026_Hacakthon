# WarmRoute local integration handoff

The [nine-route API](../openapi.yaml) is a provisionally frozen reconstructed draft. Confirm changes with all three owners before editing the contract. Use fictional data.

## Start together

Use one Windows machine for the browser, frontend, API and database. Follow the [prerequisites](../README.md). In PowerShell from the repository root, leave this running.

```powershell
.\scripts\run_local.ps1 -WithFrontend
```

Wait for the seed and API announcements. Check the board in a second shell.

```powershell
Invoke-RestMethod -Uri 'http://127.0.0.1:3000/board' -Headers @{'X-Demo-User'='demo-coordinator'}
```

Stop from the second shell with `.\scripts\stop_local.ps1`. Restart to reset the board. A second start by itself preserves the existing state.

## MNSS · connect the browser

Serve the frontend at exactly **http://localhost:5173**. Call **http://127.0.0.1:3000** directly without a stage prefix. Keep the identity selector local to the demo. No public hosting, network sharing, tunnels or port forwarding. Any local caller can impersonate these users.

| Single `X-Demo-User` value | Scope |
|---|---|
| `demo-coordinator` | Full board, register donations, cancel reservations and approve splits |
| `demo-volunteer-1` | Volunteer with subject `demo-v1` |
| `demo-volunteer-2` | Independent volunteer with subject `demo-v2` |
| `demo-manager-a` | Shelter A |
| `demo-manager-b` | Shelter B |

Send the selector on every API call. The adapter creates simulated access claims. The handler still checks server-owned user records. Never send role, subject or ownership as proof. Let the browser handle OPTIONS (204 for valid preflight). Use `Content-Type: application/json` on writes.

Refresh `GET /board` after switching users, writes and conflicts. Discard the previous role's cache. Volunteers see available or assigned stock and their own assignments. Managers see their own requests and stops, redacted volunteer ID and no bundles. Render scoped totals accordingly. Keep completed receipt confirmations even after the active assignment disappears from the board.

## Walk through the wire format

These are illustrative JSON examples based on the [seed](../examples/board.json) and [sequence](../examples/demo_sequence.json). Use returned IDs and refreshed versions. All nine routes return 200 on success. Run registration examples on a separate board to preserve the scripted seed.

| Operation | Body | Result |
|---|---|---|
| Coordinator `POST /bundles` | `{"pointId":"C1","item":"jacket","quantity":8}` | Bundle |
| Manager A `POST /requests` | `{"shelterId":"A","item":"jacket","target":8,"urgency":"high"}` | Request |
| Winner `POST /assignments/{id}/pickup` | `{"expectedVersion":1}` | In-transit assignment |
| Assigned volunteer or coordinator `POST /assignments/{id}/cancel` | `{"expectedVersion":1}` | Cancelled assignment, only before pickup |

**Claim** · Each volunteer sends `POST /bundles/B1/claim` with a separate key.

```json
{"requestId":"A-blanket","expectedBundleVersion":1,"expectedRequestVersion":1}
```

**Assignment** · Example if volunteer 1 wins. Use the returned assignment ID for pickup and subsequent actions.

```json
{"id":"run-1","bundleId":"B1","volunteerId":"demo-v1","status":"reserved","needsReview":false,"version":1,"stops":[{"requestId":"A-blanket","quantity":50,"delivered":0}]}
```

**ChangeNeed** · After pickup, manager A sends `PATCH /requests/A-blanket`.

```json
{"target":20,"expectedVersion":2}
```

**Request** · The response preserves the allocation. Refresh the board to see assignment version 3 and `needsReview=true`.

```json
{"id":"A-blanket","shelterId":"A","item":"blanket","target":20,"allocated":50,"delivered":0,"urgency":"high","version":3}
```

Creation requires a positive target. Updates allow zero down to the delivered floor. Disable pickup and receipt during review. A reviewed reservation needs cancellation and a fresh claim. An in-transit load needs coordinator reconciliation.

## RVVK · preview and approve

The integrated launcher starts the read-only planner on http://127.0.0.1:3001. The frontend sends the current coordinator snapshot and assignment ID to the local preview process. It invokes RVVK's CLI and returns its JSON. Manual import remains available. This preview is separate from the nine backend operations.

Compute whole units of the same item from a fresh coordinator snapshot. For each request, available capacity is `max(0, target - delivered - (allocated - this assignment's outstanding units))`. Exclude its own outstanding units only once. Submit unique positive stops covering exactly the remaining load. Both the union of old and proposed outstanding destinations and the union of historical delivered and proposed destinations must fit 30 each. Show shortages to the coordinator. Never silently drop units.

**Reallocate** · RVVK supplies a preview. Only after explicit coordinator approval should MNSS send `POST /assignments/run-1/reallocate` for the in-transit assignment.

```json
{"expectedVersion":3,"stops":[{"requestId":"A-blanket","quantity":20,"expectedRequestVersion":3},{"requestId":"B-blanket","quantity":30,"expectedRequestVersion":1}]}
```

**Assignment** · The server preserves delivered history. Response quantities include previously delivered units. Input quantities cover outstanding units only.

```json
{"id":"run-1","bundleId":"B1","volunteerId":"demo-v1","status":"in_transit","needsReview":false,"version":4,"stops":[{"requestId":"A-blanket","quantity":20,"delivered":0},{"requestId":"B-blanket","quantity":30,"delivered":0}]}
```

A failed plan preserves the original state. When a plan drops outstanding stops, send exactly their request IDs and original snapshot versions in `removedVersions`. Omit the field otherwise. The server rejects incomplete coverage with 400 and version drift with 409. Refresh the board and obtain fresh approval after a conflict. `Place` exposes only `id`, `name` and `role`. Keep explanatory metadata out of the write body.

**Receive** · Manager A sends `POST /assignments/run-1/receive`.

```json
{"expectedVersion":4,"requestId":"A-blanket","quantity":20}
```

**ReceiveResult** · Only A's stop appears. Manager B refreshes and sends `{"expectedVersion":5,"requestId":"B-blanket","quantity":30}` with a separate key to finish.

```json
{"assignment":{"id":"run-1","bundleId":"B1","volunteerId":"redacted","status":"in_transit","needsReview":false,"version":5,"stops":[{"requestId":"A-blanket","quantity":20,"delivered":20}]},"receipt":{"id":"receipt-1","assignmentId":"run-1","requestId":"A-blanket","receivedBy":"demo-manager-A","quantity":20,"receivedAt":"2026-12-19T10:00:00Z"}}
```

## Retry and error handling

Generate one unique `Idempotency-Key` per intended POST or PATCH. Save the user, route, key and body together before sending. On timeout, lost response or 503, retry with bounded backoff and **exactly the same** identity, action, resource, key and payload including versions. Successful results replay for seven days while the database persists. A reset loses the records. Never create a new receipt key while the first outcome is unknown. A fresh key and updated version can record another partial delivery.

**Error** · Example stale write response (409).

```json
{"code":"conflict","message":"State changed. Refresh and review the current version."}
```

| HTTP | Client response |
|---|---|
| 400 | Check body, integer ranges, versions and key. Correct invalid input. |
| 401 | Choose one recognized local identity. |
| 403 | Check role, assignment owner, shelter and browser origin. A blocked origin can appear as a browser CORS error. |
| 404 | Check path and IDs, refresh and remove stale selections. |
| 409 | Refresh and review contention, stale versions, review state, capacity or key reuse. Retry unchanged intent with the same key. Obtain approval and a fresh key for a revised payload. Escalate bounded-limit errors for manual review. |

## Joint regression checklist

- [ ] MNSS and Rith verify preflight, five identities, missing identity, wrong shelter and role switching without cached data leakage.
- [ ] Two independent volunteers race on B1. Observe 200/409, one assignment and consistent totals. Check pre-pickup cancellation and reclaim separately.
- [ ] Verify zero-target validation and both review paths. Refresh all views after conflicting writes.
- [ ] RVVK and MNSS preview a shortage, a stale plan and a valid split. Verify no writes before approval and no partial writes on failure.
- [ ] Confirm partial delivery followed by replanning preserves history. Check own-stop redaction and cross-shelter denial.
- [ ] Replay the final receipt after a simulated lost response. Verify two distinct receipts for the scripted story, 50 delivered and no outstanding allocations.
- [ ] Restart and repeat the [recording walkthrough](DEMO.md) on a fresh board. Record evidence and unresolved issues.
