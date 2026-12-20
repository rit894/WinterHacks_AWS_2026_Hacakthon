RECONSTRUCTED DRAFT - not the original team kit - needs MNSS and RVVK review

# WarmRoute recording guide

**Target duration 2:30.** Capture a real local run using fictional data. Keep the final cut under three minutes. The terminal walkthrough works independently of the frontend. Never show private paths, account screens or real identities.

## Browser walkthrough

Start `.\scripts\run_local.ps1 -WithFrontend` after [setup](../README.md). Do not run the terminal demo against this seed. Use the exact origin `http://localhost:5173/app`. Keep the same tab so receipt confirmations stay available.

1. Show the real SAM build and validation output from the commands below. Explain how the Python handler uses DynamoDB Local.
2. In Demo Evidence click **Fire 2 Simultaneous Claims**. Note which volunteer gets 200. The other gets 409.
3. Select the winning volunteer and open Assignments. Confirm pickup. Switch to manager A, open Shelters & Receipts and reduce A's target to 20.
4. Switch to coordinator. Open Redistribution and inspect the review state. Click **Generate route preview**. Show the proposed split. Only **Approve & Commit Reallocation** writes it.
5. Switch to manager A and confirm 20 under Shelters & Receipts. Switch to manager B, refresh if necessary and confirm 30.
6. Switch to coordinator. Open Demo Evidence and replay the B receipt. Show the returned receipt and live Overview totals. The fixed example table is a reference, not proof of the current state.

Use the stop script below before starting the separate terminal fallback.

## Prepare the recording

Follow the [Windows prerequisites](../README.md). Run from the repository root. In PowerShell terminal 1, use the prepared SAM installation below or substitute its actual location. Capture the build result and lint verdict. Trim idle time. These checks package and validate the template locally.

```powershell
$env:SAM_CLI_TELEMETRY = '0'
$env:AWS_EC2_METADATA_DISABLED = 'true'
$sam = 'D:\tools_for_aws\sam-cli-1.150.0\PFiles64\Amazon\AWSSAMCLI\bin\sam.cmd'
& $sam build --no-cached --template-file template.yaml
& $sam validate --lint --template-file template.yaml
.\scripts\run_local.ps1
```

Wait for the DynamoDB Local line with `http://127.0.0.1:8000`, table `warmroute-demo-local` and seed status, then the API announcement on port 3000. The launcher seeds campus C1 with bundle B1. Do not register another 50 blankets.

In terminal 2, inspect the board and run the fallback story on the untouched seed.

```powershell
$headers = @{ 'X-Demo-User' = 'demo-coordinator' }
$board = Invoke-RestMethod -Uri 'http://127.0.0.1:3000/board' -Headers $headers
$board.bundles
$board.requests
python -B -m scripts.demo_run
```

The [script](../scripts/demo_run.py) sends [fixture requests](../examples/demo_sequence.json) over HTTP. It runs continuously. Pause on real output frames or scroll back for narration. The approval is a scripted coordinator action. If the integrated UI passes [joint checks](INTEGRATION.md), film its actual actions in a separate fresh run. Use the script for concurrent claims and replay evidence if the UI cannot demonstrate them. Never mix a partly used board into the scripted run.

## Shot list and narration

| Time | Show | Say |
|---|---|---|
| 0:00–0:15 | Seeded board | “One campus has 50 blankets. Shelter A asks for all 50 and B needs 30. Two volunteers want to help. How do we avoid promising the same blankets twice?” |
| 0:15–0:35 | SAM build and lint results, Java startup and local table | “We built the Lambda package with AWS SAM and validated the template. Here the Python handler runs locally against DynamoDB Local. We simulate identities on this machine. Nothing is deployed to AWS.” |
| 0:35–0:55 | Claim race and reserved row | “Two volunteer requests start together. One transaction reserves all 50. That volunteer gets 200. The other gets 409 and must refresh. There’s only one assignment.” |
| 0:55–1:15 | Pickup, target change and `needsReview=true` | “The winner collects the bundle. Now Shelter A lowers its target to 20. All 50 are still in the van. Receipt is blocked while the route needs review.” |
| 1:15–1:35 | Coordinator approval and reallocation row | “The coordinator approves 20 for A and 30 for B. The backend checks both shelters’ capacity and the full load before saving the split together.” |
| 1:35–1:55 | Both receive rows | “A’s manager confirms 20, leaving 30 in transit. B’s manager confirms 30. Each receipt belongs to a different stop. Only now is the delivery complete.” |
| 1:55–2:15 | Replay row and PASS line | “Imagine the final response was lost. We send the identical receipt again with the same key. The server returns the original result. There are still only two receipts.” |
| 2:15–2:30 | Final four columns | “Zero available, zero reserved, zero in transit and 50 delivered. The route changed, and every donated blanket is accounted for.” |

Either volunteer may win. If the checks fail, retain the output and investigate before recording. [Zero target](../examples/zero_target.json) is a separate case.

## Stop and reset

```powershell
.\scripts\stop_local.ps1
Get-Process java -ErrorAction SilentlyContinue
netstat -ano -p tcp | Select-String ':(3000|8000)\s+.*LISTENING'
```

Wait for terminal 1 to exit. Verify its JVM and both listeners are gone. Leave unrelated Java processes alone. Restart for a fresh in-memory board.

**Review request for MNSS and RVVK** — Please confirm the scoped views, retries, versions, planner split and receipt flow in the handoff. New requests need at least one unit. Updates may reach zero and cannot go below delivered units.
