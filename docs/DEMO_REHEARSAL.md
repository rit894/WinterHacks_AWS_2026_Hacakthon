# WarmRoute Demo Rehearsal (Local Only)

All commands run locally on macOS against `rith@073e955` + DynamoDB Local (`-inMemory` port `8000`) + `local.local_api` (`http://127.0.0.1:3000`). **No cloud or AWS deployment is claimed or tested.**

## 1. Reset & Run the Backend
From the parent workspace directory (see `../BACKEND_START.md` for full start/stop details):
```bash
cd "/Users/vamsi/Desktop/aws hackathon"
./reset_backend.sh
curl -s -H "X-Demo-User: demo-coordinator" http://127.0.0.1:3000/board
```

## 2. Run the Automated Demo Transcript
```bash
cd "/Users/vamsi/Desktop/aws hackathon/WinterHacks_AWS_2026_Hacakthon"
source .venv/bin/activate
../reset_backend.sh && python -B -m scripts.planner_demo
```

## 3. Run the Planner CLI by Hand
```bash
cd "/Users/vamsi/Desktop/aws hackathon/WinterHacks_AWS_2026_Hacakthon"
source .venv/bin/activate

# Claim recommendation (seeded board)
python -B -m backend.algorithms.cli recommend-claims --board docs/planner_examples/input_recommend_claims_ready.json

# Redistribution proposal (50 -> 20 live situation)
python -B -m backend.algorithms.cli redistribute --board docs/planner_examples/input_redistribute_ready_20_30.json --assignment <ASSIGNMENT_ID>

# Freshness check
python -B -m backend.algorithms.cli freshness --proposal docs/planner_examples/redistribute_ready_20_30.json --board docs/planner_examples/input_redistribute_ready_20_30.json
```

## 4. 13-Step Talk Track
1. Show the seeded board: 50 blankets available at `C1`; `A-blanket` wants 50 (`high`), `B-blanket` wants 30 (`normal`).
2. Run `recommend-claims`: planner recommends whole bundle `B1 -> A-blanket` (slack 0, no splitting).
3. Two volunteers (`demo-volunteer-1`, `demo-volunteer-2`) race to claim `B1` at the same time with separate `Idempotency-Key`s.
4. Show the race result: one `200`, one `409`; inventory moves to `reserved=50`.
5. Refresh the loser's view: `B1` is no longer available; planner returns `NO_ELIGIBLE_REQUEST`.
6. Winning volunteer calls `pickup`: inventory moves to `inTransit=50`.
7. Manager A lowers `A-blanket` target from `50 -> 20`: assignment is flagged `needsReview=true`, `inTransit` stays `50`.
8. Run `redistribute`: planner proposes `A-blanket: 20, B-blanket: 30`, `shortage=0`, `status=READY`.
9. Run `freshness` on the proposal against a fresh `GET /board`: `FRESH`.
10. Coordinator explicitly approves by sending `POST /assignments/{id}/reallocate` with the exact `requestBody` and a stable `Idempotency-Key`.
11. Manager A receives `20` (`inTransit=30, delivered=20`); Manager B receives `30` (`inTransit=0, delivered=50`).
12. Note that the completed assignment leaves `GET /board`, while totals and `validate_snapshot` remain `ok=True`.
13. Replay Manager B's final receipt with the same `Idempotency-Key` and body: identical response, board unchanged, `50 registered = 50 delivered`.

## 5. Failure Handling per Step
- **Backend down (connection refused / `503`):** Check `../ddb.log` and `../api.log`, run `../reset_backend.sh`, and retry with the **same** `Idempotency-Key` and body if a write outcome was unknown.
- **HTTP `409` Conflict:** Expected for the losing volunteer in the claim race or for stale versions during reallocate. Refresh `GET /board`, recompute with the planner, and review the new proposal before approving with a fresh key.
- **`STALE_SNAPSHOT` (CLI exit `2`):** Do not send the old `requestBody`. Refetch `GET /board`, re-run `redistribute`, and show the updated proposal.
- **`INSUFFICIENT_CAPACITY` (CLI exit `2`):** Show the exact `shortage` and keep **Approve** disabled. Nothing was changed; `50` remain in transit and `needsReview` stays `true`.
