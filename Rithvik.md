# Rith (V. Nagarithwik) — WarmRoute workstream

Branch `rith` · Winter Hacks 2026

- Define the nine routes with MNSS and RVVK. Hand off draft schemas and fictional fixtures.
- Build Cognito access-token authorization and enforce roles, shelter scope and assignment ownership in Lambda.
- Design the DynamoDB model. Implement versioned, idempotent and atomic donation, demand, whole-bundle claim, pickup, cancellation, redistribution and receipt operations.
- Validate RVVK's proposed allocations and commit coordinator-approved splits while preserving outstanding and delivered stock.
- Author SAM infrastructure, run the fictional seed, verify the local HTTP demo and collect sanitized evidence.
- Integrate reviewed teammate changes once authorized, verify the browser flow with MNSS and prepare the submission.

```text
backend/
  app/
    __init__.py      Package marker
    api.py           Wire projections, board scoping and input validation
    handler.py       Route dispatch and responses
    auth.py          Role, shelter and assignment checks
    database.py      DynamoDB reads, idempotency and transactions
    inventory.py     Inventory rules and reconciliation
    donations.py     Donation and request registration
    requests.py      Shelter demand changes and review flagging
    claims.py        Claim, pickup and cancellation
    delivery.py      Redistribution and receipts
  requirements.txt   Pinned local dependencies
  tests/             Unit, integration, race, randomized, matrix and mutation suites
    fixtures/        Saved fictional regression traces (seed32_step69_trace.json)
local/               Windows runtime, simulated identities and HTTP client
scripts/
  run_local.ps1      Start the API and in-memory database
  stop_local.ps1     Stop the demo
  demo_run.py        Scripted HTTP walkthrough
  setup_local_db.py  Loopback DynamoDB Local table setup
  seed_demo.py       Atomic fictional demo fixture bootstrap
docs/
  DEMO.md            Demo guide and teammate review note
  R5_REVIEW.md       R5 adversarial guard review and mutation results
  R6_REVIEW.md       R6 adversarial guard review, 70-mutation table and seed 32 resolution
  DEVIATIONS.md      Deliberate deviations from the master plan
  R3_PLAN.md         Local scope and superseded deployment plan
  INTEGRATION.md     Joint browser and planner checks
  WRITEUP.md         Submission draft and credits
examples/            Shared fictional fixtures
template.yaml        AWS SAM infrastructure
openapi.yaml         Shared API contract (provisional draft)
README.md            Project setup, local verification and status
PROGRESS.md          Phase handoff, verification history and open items
.env.example         Local configuration placeholders
.gitignore           Local artifact exclusions
```

Approved sequence is R0 → R1 → R2 → R4 → R5 → R6 → R3 Local → R7 → final audit → submission.
