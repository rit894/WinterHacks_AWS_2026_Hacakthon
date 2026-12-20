> Historical workstream notes. See the [integrated release](RELEASE.md) and [launcher instructions](../README.md) for current status. Automatic preview is now available with `-WithFrontend`.

# R3 Local · demonstration scope

**SUPERSEDED — the previous cloud deployment plan is retired.** Its historical version is available in Git at `b18d218`. Account activation, credits, cloud budgets, deployment, hosted login and teardown are outside the final hackathon demonstration.

The team chose a local run to avoid cloud spending and account setup. AWS SAM packages and checks the infrastructure definition. Windows PowerShell starts the Python HTTP adapter and an in-memory DynamoDB Local process. A fictional identity selector supplies simulated claims only in the adapter. The package isolation test checks the fresh SAM build for local code and the demo header.

| Checkpoint | Evidence or next action |
|---|---|
| Local execution | Step 3 passed the scripted run, 20 HTTP claim races, package isolation and 223 tests. See [progress](../PROGRESS.md). |
| Recording | Follow the [demo guide](DEMO.md) and show the actual local commands. Keep services private. |
| R7 | Check the [integration handoff](INTEGRATION.md) with MNSS and RVVK on one machine. Retain the terminal fallback. |
| Submission review | Confirm event acceptance of local AWS tooling, team credits, student verification and submission rules before publication. |

Live Cognito, API Gateway, IAM, Lambda runtime behavior, hosted frontend and AWS transaction isolation remain unverified. Local verification does not establish those properties.
