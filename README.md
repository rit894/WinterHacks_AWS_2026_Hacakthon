# WarmRoute

Two volunteers see the same 50 blankets on a campus donation board. Who collects them? If the destination needs only 20 by the time the van leaves, where do the other 30 go? WarmRoute gives volunteers, shelter managers and coordinators a shared record from donation to signed-off delivery.

**Runs locally with AWS tooling. No AWS deployment.** The nine backend routes work on this branch. The frontend and planner still need joint integration. Start with the [recording guide](docs/DEMO.md) or [team handoff](docs/INTEGRATION.md).

## Two transaction challenges

1. **Competing pickups.** Two volunteers can read the same available bundle. A conditional DynamoDB transaction reserves the whole bundle, allocates demand and creates one assignment. In the demo one caller gets HTTP 200 and the other gets 409 and refreshes.
2. **Demand changes on the road.** A shelter can reduce its target without making stock disappear. Overcommitment flags affected assignments for review. A coordinator can redirect the remaining load after pickup. Each receiving manager confirms only their own stop. Replaying a successful receipt with its original key and body leaves the totals unchanged.

For each item, **registered = available + reserved + in transit + delivered**. Count only outstanding units in transit. For example, after the first 20 blankets arrive, 30 remain in transit. Request allocations describe commitments to those same units and must never be added again. Receipts account for delivered units.

## Architecture and ownership

```text
Same Windows machine
  scripts.demo_run or pending browser integration (http://localhost:5173)
    -> local/ HTTP adapter (http://127.0.0.1:3000)
    -> simulated gateway event and access claims
    -> backend/app/handler.py -> authorization and role-scoped projections
    -> domain operations -> boto3 -> DynamoDB Local (127.0.0.1:8000)
       single table, versions, commitment links, audit events, receipts and retry records
```

[template.yaml](template.yaml) defines an HTTP API, Cognito groups and JWT authorizer, Python 3.12 Lambda, IAM policies, logs and an on-demand DynamoDB table. AWS SAM builds and lints this design locally. The running server calls the Python handler directly. Live Cognito, API Gateway, IAM enforcement, TTL cleanup and cloud isolation remain **unverified**.

| Owner | Scope |
|---|---|
| Rith (V. Nagarithwik) | Backend, transactions, authorization, SAM, local launcher and integration |
| MNSS | Frontend, role dashboards and browser flow |
| RVVK | Recommendations, redistribution preview, distance, weather and maps |

## Run on Windows

Use PowerShell from the repository root in both terminals. Install Python 3.12, Java on PATH (tested with 25.0.1), and DynamoDB Local 3.3.1 with its adjacent `DynamoDBLocal_lib` directory. Keep tools outside the checkout. The launcher defaults to `D:\tools_for_aws\dynamodb-local-2026-07-31\DynamoDBLocal.jar`. Set `WARMROUTE_DDB_LOCAL_JAR` and `WARMROUTE_PYTHON` to absolute file paths for another layout.

For a **new** environment only, create a venv and install the hash-pinned dependencies including boto3 and pytest. Skip this block on the prepared demo machine.

```powershell
py -3.12 -m venv D:\tools_for_aws\venvs\warmroute
& D:\tools_for_aws\venvs\warmroute\Scripts\python.exe -m pip install --require-hashes -r backend/requirements.txt
```

**Terminal 1** starts the API and seeds the in-memory table. Leave it open.

```powershell
.\scripts\run_local.ps1
```

**Terminal 2** runs the story once against a fresh seed, then stops the launcher. Use the same Python override in both shells if applicable.

```powershell
python -B -m scripts.demo_run
.\scripts\stop_local.ps1
```

Starting twice preserves the running instance. Stop and restart to reset. No Docker, AWS credentials or account required. Use fictional data only. Keep both services private and block inbound network access. Never tunnel the API or publish the demo identity selector.

Send one `X-Demo-User` header with `demo-coordinator`, `demo-volunteer-1`, `demo-volunteer-2`, `demo-manager-a` or `demo-manager-b`. Anyone with local access can choose a role. Only `http://localhost:5173` is allowed as a browser origin.

## Nine Implemented Routes (Locally Verified)

| Method & Path | Role | Behavior |
|---|---|---|
| `GET /board` | All authenticated | Role- and shelter-scoped board snapshot and inventory totals |
| `POST /bundles` | `coordinator` | Register donation bundle at an active collection point |
| `POST /requests` | `shelter_manager` | Create shelter demand request (`target >= 1`) for assigned shelter |
| `PATCH /requests/{id}` | `shelter_manager` | Update target (`>= 0`, `>= delivered`); flags affected assignments `needsReview=true` without deleting stock |
| `POST /bundles/{id}/claim` | `volunteer` | Atomic whole-bundle claim (`200` winner, `409` loser on contention) |
| `POST /assignments/{id}/pickup` | Assigned `volunteer` | Move `reserved` → `in_transit` (blocked with `409` while `needsReview=true`) |
| `POST /assignments/{id}/cancel` | Assigned `volunteer` or `coordinator` | Release `reserved` assignment back to `available` before pickup (allowed while `needsReview=true`) |
| `POST /assignments/{id}/reallocate` | `coordinator` | Atomically redistribute full outstanding `in_transit` load, retain delivered history, clear `needsReview` |
| `POST /assignments/{id}/receive` | Receiving `shelter_manager` | Record immutable partial/final receipt, update accounting, complete bundle/assignment once; returns own stops only with `volunteerId: "redacted"` |

All eight writes require `Idempotency-Key`. See [retry rules and examples](docs/INTEGRATION.md). The [reconstructed contract](openapi.yaml) is provisionally frozen pending MNSS and RVVK review.

## Verify locally

Install AWS SAM CLI 1.150.0 for the package and policy tests. With Python 3.12 discoverable by SAM, run the following from the root. The prepared venv uses `bin`. A standard Windows venv uses `Scripts`. Adjust the tool paths to match your installation. Use a dedicated disposable pytest directory because pytest clears it.

```powershell
$tools = 'D:\tools_for_aws'
$py = "$tools\venvs\warmroute\bin\python.exe"
if (!(Test-Path $py)) { $py = "$tools\venvs\warmroute\Scripts\python.exe" }
$samRoot = "$tools\sam-cli-1.150.0\PFiles64\Amazon\AWSSAMCLI"
$env:WARMROUTE_SAM = "$samRoot\bin\sam.cmd"
$env:SAM_PYTHON = "$samRoot\runtime\python.exe"
$env:DYNAMODB_LOCAL_DIR = "$tools\dynamodb-local-2026-07-31"
$env:SAM_CLI_TELEMETRY = '0'
$env:AWS_EC2_METADATA_DISABLED = 'true'
& $py -B -m pytest -p no:cacheprovider -q --tb=short --basetemp=D:/tools_for_aws/pytest-tmp backend/tests -s
```

Step 3 at `b18d218` recorded **223 passed in 280.30s**, including 20/20 HTTP claim races with one 200, one 409 and reconciled inventory each. The scripted run finished with 50 delivered and two distinct receipts. SAM build, lint and package isolation passed. Local threaded tests cannot establish production concurrency behavior or native transaction conflicts.

## Repository guide

- `backend/app/` contains the handler and domain code. `backend/tests/` holds the local transaction, HTTP, randomized and mutation checks.
- `local/` contains the adapter, client and Windows runtime. `scripts/` handles setup, seed, start, stop and replayable demonstrations. `examples/` contains fictional fixtures.
- [Progress](PROGRESS.md) tracks evidence and decisions. See [Rith's files](Rithvik.md), [R5](docs/R5_REVIEW.md), [R6](docs/R6_REVIEW.md), [local scope](docs/R3_PLAN.md), [deviations](docs/DEVIATIONS.md) and [submission draft](docs/WRITEUP.md).

The demo resets on shutdown and targets small workloads (80 board records, 30 affected assignments or destinations). Browser integration, planner inputs and event eligibility for local-only AWS tooling still need confirmation.
