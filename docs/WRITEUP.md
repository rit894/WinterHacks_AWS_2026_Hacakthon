# WarmRoute · Winter Hacks submission draft

## When a shelter’s needs change mid-trip

A campus has 50 donated blankets. Two volunteers see them at once. After pickup, the destination shelter calls back. It needs only 20. A group chat can spread that news quickly, but who is carrying the blankets, and who will confirm where the other 30 went?

WarmRoute gives coordinators, volunteers and shelter managers one record of the trip. A volunteer reserves a whole bundle. A manager can change demand. A coordinator approves a revised route, and managers confirm what actually arrived. The goal is to spare volunteers duplicate journeys and help shelters find supplies still on the road. Field impact remains to be measured.

## What we built

Our contribution is the connection between a changing request and a physical load. Conditional writes let one volunteer claim a bundle. If allocations exceed revised demand, the assignment stays visible under review. Stock remains reserved or in transit. A coordinator can split an in-transit load only when the new plan accounts for every outstanding unit and fits each shelter’s capacity. Previous deliveries stay on the record.

Each receipt moves units from in transit to delivered. Retrying the same receipt returns the stored result. At every step, available, reserved, in-transit and delivered units add up to the registered quantity for each item.

## Evidence and limits

We used AWS SAM to build the Python Lambda package and lint the infrastructure template. A local HTTP server calls the handler with simulated identities. The handler uses boto3 for real transactions against DynamoDB Local. **No AWS cloud deployment took place.**

At the Step 3 checkpoint, 223 automated tests passed. In 20 HTTP races, each pair produced one successful claim and one conflict. The scripted example delivered 20 blankets to A and 30 to B. Replaying the last confirmation left two distinct receipts and 50 delivered.

The prototype uses fictional data and an in-memory database. Real Cognito, API Gateway, IAM and cloud concurrency remain unverified. Next we need joint browser and planner testing, then field feedback on review and handoff decisions.

## Credits to confirm before submission

- Rith (V. Nagarithwik) owns the backend and local demonstration. MNSS owns frontend integration and RVVK owns recommendations and maps. Confirm which team components appear in the final build.
- The backend work log records AI assistance from OpenAI Codex and Antigravity with Gemini for implementation, testing, review and documentation. Confirm the final tool list and uses with all three contributors.
- Third-party tools include Python and its standard library, AWS SAM CLI, DynamoDB Local, AWS SDK for Python (boto3 and botocore), Java and pytest. See [pinned Python dependencies](../backend/requirements.txt). Add any frontend libraries, map or weather providers, datasets and media actually used, with required attribution and licenses.
