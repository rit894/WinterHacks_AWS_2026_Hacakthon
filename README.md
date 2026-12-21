# WarmRoute

Two volunteers see the same 50 blankets on a campus donation board. Who collects them? If the destination needs only 20 by the time the van leaves, where do the other 30 go? WarmRoute gives volunteers, shelter managers and coordinators a shared record from donation to signed-off delivery.

**Runs locally with AWS tooling. No AWS deployment.** The React dashboard, RVVK planner and all nine backend routes run together on one Windows machine. Start with the [recording guide](docs/DEMO.md) or [team handoff](docs/INTEGRATION.md).

[Try the guided browser demo](https://rit894.github.io/WinterHacks_AWS_2026_Hacakthon/#/app). Follow the eight steps to split a delivery, replay the last receipt and reset. GitHub Pages simulates these outcomes with fictional data in memory. Use the local setup below to exercise the actual API and database.

### Check the public build locally

From `frontend` after installing dependencies, run these commands in a new PowerShell session. Close that session before starting the local API demo so its settings stay separate.

```powershell
$env:VITE_BASE_PATH = '/WinterHacks_AWS_2026_Hacakthon/'
$env:VITE_USE_HASH_ROUTER = '1'
$env:VITE_DEFAULT_DATA_SOURCE = 'seed_fixture'
$env:BROWSER_CHANNEL = 'msedge'
npm run build
node check-pages.mjs
```

The check serves the compiled site on localhost, scans the initial dashboard with axe, and checks keyboard navigation, reload, all eight steps and reset at two viewport widths. It requires Edge or a compatible installed Playwright browser. Publishing uses the `gh-pages` branch.

## Two transaction challenges

1. **Competing pickups.** Two volunteers can read the same available bundle. A conditional DynamoDB transaction reserves the whole bundle, allocates demand and creates one assignment. In the demo one caller gets HTTP 200 and the other gets 409 and refreshes.
2. **Demand changes on the road.** A shelter can reduce its target without making stock disappear. Overcommitment flags affected assignments for review. A coordinator can redirect the remaining load after pickup. Each receiving manager confirms only their own stop. Replaying a successful receipt with its original key and body leaves the totals unchanged.

For each item, **registered = available + reserved + in transit + delivered**. Count only outstanding units in transit. For example, after the first 20 blankets arrive, 30 remain in transit. Request allocations describe commitments to those same units and must never be added again. Receipts account for delivered units.

## Architecture and ownership

```mermaid
flowchart TD
    UI["React + TypeScript dashboard - localhost:5173"]
    UI -->|Board and eight writes| API["Local HTTP adapter ? 127.0.0.1:3000"]
    API -->|Simulated identity| H["Python handler ? authorization and version checks"]
    H -->|boto3 transactions| D["DynamoDB Local ? in-memory single table"]
    UI -->|Coordinator snapshot| P["Preview only ? 127.0.0.1:3001"]
    P --> C["RVVK planner CLI"]
    C -->|Suggested stops only| UI
    S["SAM CLI ? build and lint"] -. packages .-> H
```

[template.yaml](template.yaml) defines an HTTP API, Cognito groups and JWT authorizer, Python 3.12 Lambda, IAM policies, logs and an on-demand DynamoDB table. AWS SAM builds and lints this design locally. The running server calls the Python handler directly. Live Cognito, API Gateway, IAM enforcement, TTL cleanup and cloud isolation remain **unverified**.

| Owner | Scope |
|---|---|
| Rith (V. Nagarithwik) | Backend, transactions, authorization, SAM, local launcher and integration |
| MNSS | Frontend, role dashboards and browser flow |
| RVVK | Request ranking, capacity checks and redistribution previews |

## Run on Windows

Use PowerShell from the repository root in both terminals. Install Python 3.12, Java on PATH (tested with 25.0.1), and DynamoDB Local 3.3.1 with its adjacent `DynamoDBLocal_lib` directory. Keep tools outside the checkout. The launcher defaults to `D:\tools_for_aws\dynamodb-local-2026-07-31\DynamoDBLocal.jar`. Set `WARMROUTE_DDB_LOCAL_JAR` and `WARMROUTE_PYTHON` to absolute file paths for another layout.

For a **new** environment only, create a venv and install the hash-pinned dependencies including boto3 and pytest. Skip this block on the prepared demo machine.

```powershell
py -3.12 -m venv D:\tools_for_aws\venvs\warmroute
& D:\tools_for_aws\venvs\warmroute\Scripts\python.exe -m pip install --require-hashes -r backend/requirements.txt
```

### Start the complete demo

Install Node.js and npm (tested with Node 24.15 and npm 11.12). From the repository root, install frontend dependencies once from the lockfile.

```powershell
npm.cmd ci --prefix frontend --ignore-scripts --no-audit --no-fund
```

Start the full stack in PowerShell. Wait for Vite to announce readiness.

```powershell
.\scripts\run_local.ps1 -WithFrontend
```

Open [Mission Control](http://localhost:5173/app) in the same computer's browser. Choose **Demo Evidence** to run the two-volunteer race. See [the walkthrough](docs/DEMO.md) for the remaining steps. **Generate route preview** invokes the planner without changing the board. The coordinator must approve the proposal separately. Stop from another terminal with `.\scripts\stop_local.ps1`. Restart for a clean seed.

Use a trusted machine with inbound connections blocked. The local API and planner bind to loopback. DynamoDB Local 3.3.1 may listen on all interfaces on port 8000. Keep that port private and decline inbound firewall exceptions. No real credentials or personal records belong in this demo.

### Terminal-only alternative

Stop any existing launcher before switching modes. **Terminal 1** starts the API and seeds the in-memory table. Leave it open.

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
$env:PLANNER_ISOLATED = '1'
& $py -B -m pytest -p no:cacheprovider -q --tb=short --basetemp=D:/tools_for_aws/pytest-tmp backend/tests -s
```

Use `npm.cmd --prefix frontend run typecheck`, `npm.cmd --prefix frontend run lint`, `npm.cmd --prefix frontend test` and `npm.cmd --prefix frontend run build` for frontend checks. For a standalone preview build set `VITE_API_BASE_URL=http://127.0.0.1:3000`, `VITE_APP_MODE=local` and `VITE_PLANNER_BASE_URL=http://127.0.0.1:3001` before building. The full launcher sets these for Vite automatically.

See [release verification](docs/RELEASE.md) for integrated results. Step 3 at `b18d218` recorded **223 passed in 280.30s**, including 20/20 HTTP claim races with one 200, one 409 and reconciled inventory each. The scripted run finished with 50 delivered and two distinct receipts. SAM build, lint and package isolation passed. Local threaded tests cannot establish production concurrency behavior or native transaction conflicts.

## Repository guide

- `frontend/` contains the React dashboard and browser tests. `backend/algorithms/` provides the advisory planner.
- `backend/app/` contains the handler and domain code. `backend/tests/` holds the local transaction, HTTP, randomized and mutation checks.
- `local/` contains the adapter, client and Windows runtime. `scripts/` handles setup, seed, start, stop and replayable demonstrations. `examples/` contains fictional fixtures.
- [Progress](PROGRESS.md) tracks evidence and decisions. See [Rith's files](Rithvik.md), [R5](docs/R5_REVIEW.md), [R6](docs/R6_REVIEW.md), [local scope](docs/R3_PLAN.md), [deviations](docs/DEVIATIONS.md) and [submission draft](docs/WRITEUP.md).

The demo resets on shutdown and targets small workloads (80 board records, 30 affected assignments or destinations). Distance, weather and map routing remain optional future work. When a plan drops outstanding stops, send exactly their request IDs and original snapshot versions in `removedVersions`. Omit the field otherwise. The server rejects incomplete coverage with 400 and version drift with 409. Refresh the board and obtain fresh approval after a conflict.
