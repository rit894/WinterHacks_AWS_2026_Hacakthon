"""Run from the repository root with python -m scripts.demo_run on a fresh launcher."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
import json
from pathlib import Path
from string import Template
from threading import Barrier

from local.client import request


ROOT = Path(__file__).resolve().parents[1]
FIELDS = ("available", "reserved", "inTransit", "delivered")


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def run(port, fixture):
    scenario = json.loads(fixture.read_text(encoding="utf-8"))
    initial = json.loads((ROOT / scenario["initialBoard"]).read_text(encoding="utf-8"))["board"]
    steps = scenario["steps"]
    claims = steps[0]["parallel"]
    bundle = next(b for b in initial["bundles"] if b["id"] == claims[0]["path"].split("/")[2])
    item = bundle["item"]
    registered = sum(b["quantity"] for b in initial["bundles"] if b["item"] == item)
    http = partial(request, port)
    variables = {}
    receipts = {}

    def send(step):
        actor = Template(step["actor"]).substitute(variables)
        path = Template(step["path"]).substitute(variables)
        return http(actor, step["method"], path, step["body"], step["headers"])

    def ledger(label, expected):
        status, board = http("coordinator", "GET", "/board")
        check(status == 200, "Board unavailable")
        totals = next(row for row in board["inventory"] if row["item"] == item)
        values = [totals[k] for k in FIELDS]
        print(f"{label:<24}" + "".join(f"{n:>12}" for n in values), flush=True)
        check(sum(values) == registered and min(values) >= 0, "Inventory mismatch")
        check(all(totals[k] == expected[k] for k in FIELDS), "Unexpected inventory. Restart for a fresh demo.")
        return board

    print(f"WarmRoute | {item} | local HTTP + DynamoDB Local")
    print(f"{'Step':<24}" + "".join(f"{name:>12}" for name in FIELDS))
    board = ledger("Seeded", next(row for row in initial["inventory"] if row["item"] == item))
    check(board["bundles"] == initial["bundles"] and board["requests"] == initial["requests"]
          and not board["assignments"], "Restart the launcher to reset demo data.")
    barrier = Barrier(len(claims))

    def race(step):
        barrier.wait(10)
        return send(step)

    with ThreadPoolExecutor(len(claims)) as pool:
        results = list(pool.map(race, claims))
    codes = [code for code, _ in results]
    check(sorted(codes) == sorted(steps[0]["expectStatusesUnordered"]), f"Unexpected race: {codes}")
    index = codes.index(200)
    variables.update(winner=claims[index]["actor"], assignmentId=results[index][1]["id"])
    print("Claim race:", ", ".join(f"{c['actor']}={code}" for c, code in zip(claims, codes)))
    board = ledger("Claim", claims[index]["expect"]["inventory"])
    check(len(board["assignments"]) == 1, "Expected one assignment")

    for step in steps[1:]:
        status, response = send(step)
        check(status == step["expect"]["status"], f"{step['method']} {step['path']} returned {status}")
        operation = step["path"].split("/")[-1]
        if "receipt" in response:
            receipt = response["receipt"]
            check(receipt["id"] not in receipts and receipt["assignmentId"] == variables["assignmentId"]
                  and receipt["requestId"] == step["body"]["requestId"]
                  and receipt["quantity"] == step["body"]["quantity"], "Receipt mismatch")
            receipts[receipt["id"]] = receipt
            operation = f"Receive {receipt['requestId']}"
        if "stops" in step["body"]:
            split = {s["requestId"]: s["quantity"] for s in step["body"]["stops"]}
            check(not response["needsReview"] and split == {s["requestId"]: s["quantity"]
                  for s in response["stops"]}, "Plan mismatch")
            print("Coordinator approved", split)
        if "expectAssignment" in step:
            operation = f"Target -> {response['target']}"
        board = ledger(operation, step["expect"]["inventory"])
        if "expectAssignment" in step:
            current = next(a for a in board["assignments"] if a["id"] == variables["assignmentId"])
            check(all(current[k] == v for k, v in step["expectAssignment"].items()), "Review flag mismatch")
            print("needsReview=" + json.dumps(current["needsReview"]))

    check("receipt" in response and response["assignment"]["status"] == "delivered", "Incomplete delivery")
    check(send(steps[-1]) == (status, response), "Duplicate receipt did not replay")
    check(ledger("Replay final receipt", steps[-1]["expect"]["inventory"]) == board, "Replay changed board")
    for row in board["requests"]:
        confirmed = sum(r["quantity"] for r in receipts.values() if r["requestId"] == row["id"])
        check(row["allocated"] == 0 and row["delivered"] == confirmed, "Request summary mismatch")
    check(not board["assignments"] and sum(r["quantity"] for r in receipts.values()) == registered,
          "Outstanding assignments or delivery mismatch")
    print(f"PASS: {registered} registered = {registered} delivered, {len(receipts)} distinct receipts, "
          "no outstanding allocations. Replay unchanged.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3000)
    parser.add_argument("--fixture", type=Path, default=ROOT / "examples/demo_sequence.json")
    args = parser.parse_args()
    try:
        run(args.port, args.fixture)
    except (OSError, RuntimeError, ValueError, StopIteration, KeyError) as error:
        raise SystemExit(f"Demo stopped: {error}") from None
