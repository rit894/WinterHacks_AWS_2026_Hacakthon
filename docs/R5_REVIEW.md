# R5 adversarial review

The provisional API stays unchanged. All references below are local pytest cases in backend/tests. Names omit the test_ prefix. The seven mutations below establish that those specific changes fail. Other rows identify regression coverage by inspection, without claiming a separate mutation run for each.

## Common conditions for claim, pickup and cancellation

| Condition | Failure if absent | Regression evidence |
| --- | --- | --- |
| Verified access subject, one recognized group, permitted role and active matching USER | Impersonation, disabled access or unauthorized transition | permission_matrix, invalid_identity_or_token_type, missing_inactive_or_mismatched_user |
| Compare that USER version in the write | Revocation during preparation can lose a race | revoke_between_authorization_and_commit, stale_transaction_snapshots |
| Require a nonempty key and exact request fields, positive integer versions | Ambiguous retry or client override of stock | donation, permission_matrix, stale_bundle, stale_request, other_item_and_owner |
| Replay only for the authenticated actor, action, resource, key and canonical payload hash before state guards | Cross-user disclosure, replay of a different action, or false conflict after success | authenticated_replay_before_transition_guard, replay |
| Insert retry result only if absent or expired, retain seven days, reread on a racing failure | Duplicate execution or lost successful response, expired keys blocked by slow TTL | expiry_ignores_delayed_ttl, concurrent_same_key, replay |
| One conditional event insert, same atomic commit as state and retry result | Lost history, overwritten event or partial state | conditional_insert_guards, immutable_and_transaction_rollback, same_bundle_races, pickup_cancel_race |
| Unique keys, bounded count and size, immutable record identity, new version 1 or exactly one increment | Invalid transaction, lost version ordering or excess fan-out | preflight_bounds, same_bundle_races, pickup_cancel_race |
| Conditional failure yields conflict. Only transient conflicts retry with backoff and a stable request token, four attempts maximum | Stale write accepted or endless retry | stale_transaction_snapshots, simulated_conflict_retry_and_exhaustion, real_service_error_is_sanitized |

Strongly read predicates rely on the transaction comparing each changed record's old version. All writers must increment versions and avoid reusing record identities. Manual edits that keep a version unchanged defeat this protection.

## Claim

| Condition | Failure if absent | Regression evidence |
| --- | --- | --- |
| Existing bundle and request, available bundle with no active assignment | Missing references or two volunteers reserve one bundle | status_guard, claim_requires_both_availability_and_no_pointer, eight_volunteers |
| Identical item, entire original quantity fits target less allocated and delivered | Wrong goods, split or excess commitment, including against a zero target | other_item_and_owner, capacity, different_bundles |
| Match both client versions and compare both stored versions at commit | Accept stale intent or lose another reservation | stale_bundle, stale_request, stale_transaction_snapshots, same_bundle_races |
| Assignment and ACTIVE link keys unused | Overwrite history or strand an inconsistent commitment | assignment_collision, conditional_insert_guards |

## Pickup

| Condition | Failure if absent | Regression evidence |
| --- | --- | --- |
| Existing reserved assignment owned by the calling volunteer, needsReview explicitly false | Theft, repeat pickup or dispatch despite a demand change | other_item_and_owner, transition_rejects_inconsistent_records, current_version_cannot_cancel_after_pickup |
| Reserved bundle points to that assignment | Move the wrong stock to transit | transition_rejects_inconsistent_records |
| Client assignment version matches, both bundle and assignment versions still current | Pickup races through cancellation or review | other_item_and_owner, stale_transaction_snapshots, pickup_cancel_race |

## Cancellation

| Condition | Failure if absent | Regression evidence |
| --- | --- | --- |
| Existing reserved assignment, assigned volunteer or coordinator only | Stranger releases another reservation or releases stock in transit | other_item_and_owner, current_version_cannot_cancel_after_pickup, transition_rejects_inconsistent_records |
| Reserved bundle still references the assignment | Reopen another volunteer's stock | transition_rejects_inconsistent_records, claim_cancel_race |
| Request allocation covers the full quantity and matching ACTIVE link exists with equal quantity | Negative allocation or release the wrong commitment | transition_rejects_inconsistent_records |
| Match client assignment version. Compare assignment, bundle, request and deleted link versions at commit | Lost update or delete a revised link | other_item_and_owner, stale_transaction_snapshots, pickup_cancel_race |

## Scratch mutation results

| Condition | Scratch change | Failing test |
| --- | --- | --- |
| Availability | Disable status and pointer predicate | test_status_guard |
| Bundle version | Substitute current version | test_stale_bundle |
| Request version | Substitute current version | test_stale_request |
| Capacity | Disable whole-bundle fit check | test_capacity |
| Assignment uniqueness | Allow unconditional assignment insert | test_assignment_collision |
| Idempotency | Ignore payload hash mismatch | test_replay |
| Ownership | Disable volunteer ID comparison | test_other_item_and_owner |

Run backend/tests/check_mutations.py from the repository root with the local Python environment. Each temporary copy runs one targeted test, then is removed. The runner compares application files byte for byte after each iteration. The collision test forces an ID collision while retaining real database transactions.

## Limits and integration risks

- The handler tests use simulated verified gateway events and real DynamoDB Local transactions. Consistent scans reconcile after each sequential handler call and after each parallel batch has joined. An intermediate scan during concurrent commits could mix snapshots. Deliberate corruption tests restore data before reconciling.
- No native TransactionConflict was observed during the 50 races. Injected retry classification does not establish live behavior. Physical TTL, live permissions, login, latency and network failures remain UNVERIFIED.
- The directory reserves one assignment slot per bundle. Separate discovery reads increase board latency. A changing directory or pointer forces a fresh snapshot or safe failure. Test the Lambda time budget in R3.
- Cancellation assumes one reserved stop. Before supporting pre-pickup splits in R6, revisit release of every affected commitment. No automatic expiry. Coordinator age display requires approval for an optional reservedAt.

## Local verification commands

Run each block separately in PowerShell from D:\BlanketRun. The SAM block suppresses telemetry and the version check in the workspace cache.

```powershell
& D:/tools_for_aws/venvs/warmroute/bin/python.exe -B -m pytest -p no:cacheprovider -q backend/tests -s --tb=short
```

```powershell
& D:/tools_for_aws/venvs/warmroute/bin/python.exe -B backend/tests/check_mutations.py
```

```powershell
$samRoot = 'D:/tools_for_aws/sam-cli-1.150.0/PFiles64/Amazon/AWSSAMCLI'
$env:__SAM_CLI_APP_DIR = Join-Path (Get-Location) '.aws-sam/sam-cli-cache'
$env:SAM_CLI_TELEMETRY = '0'
$env:AWS_EC2_METADATA_DISABLED = 'true'
$env:PYTHONDONTWRITEBYTECODE = '1'
& "$samRoot/runtime/python.exe" -B -c "from time import time; from samcli.cli.global_config import GlobalConfig; GlobalConfig().last_version_check = time()"
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
& "$samRoot/bin/sam.cmd" build --template-file template.yaml --no-cached
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
& "$samRoot/bin/sam.cmd" validate --lint --template-file template.yaml
if ($LASTEXITCODE -ne 0) {exit $LASTEXITCODE}
@'
import importlib.util
import json
from pathlib import Path
from samcli.yamlhelper import yaml_parse

root = Path(".")
draft = json.loads((root / "openapi.yaml").read_text(encoding="utf-8").split("\n", 1)[1])
expected_routes = {(method.upper(), path) for path, methods in draft["paths"].items() for method in methods}
template = yaml_parse((root / "template.yaml").read_text(encoding="utf-8"))
resources = template["Resources"]
events = resources["WarmRouteFunction"]["Properties"]["Events"]
assert len(events) == 9
assert {(event["Properties"]["Method"], event["Properties"]["Path"]) for event in events.values()} == expected_routes
assert all(event["Properties"]["ApiId"] == {"Ref": "WarmRouteApi"} for event in events.values())
assert all("Auth" not in event["Properties"] for event in events.values())
assert resources["WarmRouteApi"]["Properties"]["Auth"]["DefaultAuthorizer"] == "CognitoJwt"

artifact = root / ".aws-sam/build/WarmRouteFunction"
expected_files = {p.name for p in (root / "backend/app").glob("*.py")}
actual_files = {str(p.relative_to(artifact)) for p in artifact.rglob("*") if p.is_file()}
assert expected_files == actual_files, actual_files
import sys
sys.path.insert(0, str(artifact.resolve()))
import handler
assert handler.handler({"rawPath": "/board", "requestContext":{"http":{"method":"GET"}}}, None)["statusCode"] == 401
print("PASS: nine protected SAM events, ten packaged modules, missing claims return 401")
'@ | & "$samRoot/runtime/python.exe" -B -
exit $LASTEXITCODE
```
