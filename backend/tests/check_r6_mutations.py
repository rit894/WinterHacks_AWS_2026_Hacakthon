"""Data-driven R6 mutation runner. Run in one command from the repository root.

Mutates each route-specific guard and accounting update individually in a disposable
scratch copy outside the repository, runs its designated targeted test, verifies
backend/app/*.py is byte-identical, and prints a CAUGHT / NOT CAUGHT / EQUIVALENT / UNVERIFIED table.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
BASETEMP_ROOT = Path(os.getenv("WARMROUTE_MUTATION_BASETEMP", "D:/tools_for_aws/pytest-tmp/r6-mut"))
SCRATCH_ROOT = Path(os.getenv("WARMROUTE_MUTATION_SCRATCH", "D:/tools_for_aws/r6-mutation-scratch"))


@dataclass(frozen=True)
class Mutation:
    mid: str
    group: str
    description: str
    module: str
    target: str
    replacement: str
    test: str
    expected: str = "CAUGHT"
    note: str = ""


MUTATIONS = [
    # --- Change-need (requests.py + query pagination + inventory/api wiring) ---
    Mutation("CN-01", "change_need", "Direct shelter ownership guard",
             "requests", 'if request["shelterId"] not in user["shelterIds"]:', "if False:",
             "backend/tests/test_r6_matrix.py::test_c16_inconsistent_commitments_and_direct_ownership"),
    Mutation("CN-02", "change_need", "Client expectedVersion check",
             "requests", 'body["expectedVersion"]', 'request["version"]',
             "backend/tests/test_change_need.py::test_review_and_reclaim"),
    Mutation("CN-03", "change_need", "Transaction request version condition",
             "requests", "actions = [db.put(changed, request)]",
             'actions = [{"Put": {"Item": db.encode(changed)}}]',
             "backend/tests/test_r6_matrix.py::test_r6_stale_commit_guards[change_need]"),
    Mutation("CN-04", "change_need", "Negative target integer check",
             "inventory", "if type(value) is not int or value < minimum:",
             "if type(value) is not int or value < -100:",
             "backend/tests/test_inventory.py::test_invalid_units[-1]"),
    Mutation("CN-05", "change_need", "Target below delivered check",
             "requests", 'inventory.need(target, request["allocated"], request["delivered"])', "pass",
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("CN-06", "change_need", "Include allocated in review trigger",
             "requests", 'review = target < request["allocated"] + request["delivered"]',
             'review = target < request["delivered"]',
             "backend/tests/test_change_need.py::test_review_and_reclaim"),
    Mutation("CN-07", "change_need", "Paginated ACTIVE link query traversal",
             "database", 'if "LastEvaluatedKey" not in page:', "if True:",
             "backend/tests/test_r6_boundaries.py::test_paged_links"),
    Mutation("CN-08", "change_need", "Sum of ACTIVE links equals allocated",
             "requests", 'if sum(link["quantity"] for link in links.values()) != request["allocated"]:',
             "if False:",
             "backend/tests/test_r6_boundaries.py::test_demand_edges"),
    Mutation("CN-09", "change_need", "Bound 31/30 affected assignments",
             "requests", "if len(links) > 30:", "if len(links) > 31:",
             "backend/tests/test_change_need.py::test_review_bound[31]"),
    Mutation("CN-10", "change_need", "Linked assignment status/item guard",
             "requests", 'assignment["status"] not in {"reserved", "in_transit"}', "False",
             "backend/tests/test_r6_matrix.py::test_c16_inconsistent_commitments_and_direct_ownership"),
    Mutation("CN-11", "change_need", "Flag reserved assignments on reduction",
             "requests", "if review:", 'if review and assignment["status"] != "reserved":',
             "backend/tests/test_change_need.py::test_review_and_reclaim"),
    Mutation("CN-12", "change_need", "Flag in_transit assignments on reduction",
             "requests", "if review:", 'if review and assignment["status"] != "in_transit":',
             "backend/tests/test_reallocate.py::test_reallocate"),
    Mutation("CN-13", "change_need", "Flag all linked assignments (not only first)",
             "requests", "if review:", "if review and len(before) == 1:",
             "backend/tests/test_change_need.py::test_review_bound[10]"),
    Mutation("CN-14", "change_need", "Preserve needsReview when review=False",
             "requests", "actions.append(db.guard(assignment))",
             'actions.append(db.put(inventory.revised(assignment, before[aid], needsReview=False), assignment))',
             "backend/tests/test_r6_boundaries.py::test_failed_plan_and_history"),
    Mutation("CN-15", "change_need", "Transaction assignment version condition (review=True)",
             "requests", "actions.append(db.put(flagged, assignment))",
             'actions.append({"Put": {"Item": db.encode(flagged)}})',
             "backend/tests/test_r6_matrix.py::test_r6_stale_commit_guards[change_need]"),
    Mutation("CN-16", "change_need", "Transaction ACTIVE link version guard",
             "requests", "actions.append(db.guard(link))", "pass",
             "backend/tests/test_r6_matrix.py::test_r6_stale_commit_guards[change_need]"),
    Mutation("CN-17", "change_need", "Preserve allocated stock on demand reduction",
             "requests", 'changed = inventory.revised(request, body["expectedVersion"], target=target)',
             'changed = inventory.revised(request, body["expectedVersion"], target=target, allocated=min(request["allocated"], target))',
             "backend/tests/test_r6_matrix.py::test_c11_stock_and_commitments_preserved"),

    # --- Reallocate (delivery.py + auth/api wiring) ---
    Mutation("RA-01", "reallocate", "Coordinator-only role permission",
             "auth", '"reallocate": {"coordinator"},', '"reallocate": {"coordinator", "volunteer"},',
             "backend/tests/test_handler.py::test_permission_matrix[volunteer-POST-/assignments/example-id/reallocate]"),
    Mutation("RA-02", "reallocate", "In-transit lifecycle guard",
             "delivery", 'if assignment["version"] != version or assignment["status"] != "in_transit":',
             'if assignment["version"] != version:',
             "backend/tests/test_r6_matrix.py::test_ra02_assignment_status_isolated_from_bundle"),
    Mutation("RA-03", "reallocate", "Client assignment expectedVersion guard",
             "delivery", 'if assignment["version"] != version or assignment["status"] != "in_transit":',
             'if assignment["status"] != "in_transit":',
             "backend/tests/test_r6_matrix.py::test_ra03_stale_assignment_version_checked_before_body_sum"),
    Mutation("RA-04", "reallocate", "Bundle activeAssignmentId and status check",
             "delivery", 'bundle["status"] != "in_transit" or bundle.get("activeAssignmentId") != aid', "False",
             "backend/tests/test_r6_boundaries.py::test_broken_summaries[BUNDLE#B1-changes0-409]"),
    Mutation("RA-05", "reallocate", "Transaction bundle version guard",
             "delivery", "actions = [db.guard(bundle)]", "actions = []",
             "backend/tests/test_r6_matrix.py::test_r6_stale_commit_guards[reallocate]"),
    Mutation("RA-06", "reallocate", "Duplicate destination rejection",
             "delivery", 'if len(new) != len(body["stops"]):', "if False:",
             "backend/tests/test_r6_matrix.py::test_ra06_duplicate_stop_isolated_from_sum_check"),
    Mutation("RA-07", "reallocate", "Full outstanding coverage sum check",
             "delivery", 'if sum(new.values()) != assignment["quantity"] - assignment["deliveredQuantity"]:',
             "if False:",
             "backend/tests/test_reallocate.py::test_reallocate"),
    Mutation("RA-08", "reallocate", "Compatible item check",
             "delivery", 'if request["item"] != assignment["item"]:', "if False:",
             "backend/tests/test_r6_boundaries.py::test_failed_plan_and_history"),
    Mutation("RA-09", "reallocate", "Stop positive integer quantity type check",
             "api", "if type(value) is not int or not minimum <= value < 10**38:", "if False:",
             "backend/tests/test_r6_matrix.py::test_a09_reallocate_bad_stop_quantities"),
    Mutation("RA-10", "reallocate", "Bound > 30 affected requests",
             "delivery", "if len(affected) > 30 or len(history.keys() | new.keys()) > 30:",
             "if len(history.keys() | new.keys()) > 30:",
             "backend/tests/test_r6_matrix.py::test_ra10_affected_31_while_new_stops_30"),
    Mutation("RA-11", "reallocate", "Bound > 30 retained + new stops",
             "delivery", "if len(affected) > 30 or len(history.keys() | new.keys()) > 30:",
             "if len(affected) > 30:",
             "backend/tests/test_r6_boundaries.py::test_destination_bounds"),
    Mutation("RA-12", "reallocate", "Client expectedRequestVersion check on stops",
             "delivery", 'if requests[stop["requestId"]]["version"] != stop["expectedRequestVersion"]:',
             "if False:",
             "backend/tests/test_reallocate.py::test_reallocate"),
    Mutation("RA-13", "reallocate", "Transaction request version condition (incl. removed)",
             "delivery", "actions.append(db.put(changed, request))",
             'actions.append({"Put": {"Item": db.encode(changed)}})',
             "backend/tests/test_reallocate.py::test_removed_request_version"),
    Mutation("RA-14", "reallocate", "Transaction zero-delta request version guard",
             "delivery", "actions.append(db.guard(request))", "pass",
             "backend/tests/test_r6_matrix.py::test_r6_stale_commit_guards[reallocate]"),
    Mutation("RA-15", "reallocate", "Own-commitment exclusion in capacity math",
             "delivery", 'others = request["allocated"] - previous', 'others = request["allocated"]',
             "backend/tests/test_reallocate.py::test_reallocate"),
    Mutation("RA-16", "reallocate", "Shortage capacity rejection",
             "delivery", "if shortage:", "if False:",
             "backend/tests/test_r6_boundaries.py::test_failed_plan_and_history"),
    Mutation("RA-17", "reallocate", "Net delta allocation arithmetic",
             "delivery", 'allocated=request["allocated"] + delta', "allocated=planned",
             "backend/tests/test_r6_matrix.py::test_a12_others_allocations_preserved"),
    Mutation("RA-18a", "reallocate", "New commitment pre-check (if link is not None)",
             "delivery", "if link is not None:\n            raise db.Conflict", "pass",
             "backend/tests/test_r6_matrix.py::test_a15_new_commitment_conditional",
             expected="EQUIVALENT",
             note="db.put(db.commitment(...)) enforces attribute_not_exists(pk) atomically in the transaction, yielding the identical 409 Conflict with zero writes"),
    Mutation("RA-18b", "reallocate", "New commitment conditional insert (attribute_not_exists)",
             "delivery", "if link is not None:\n            raise db.Conflict\n        return db.put(db.commitment(rid, aid, new))",
             'return {"Put": {"Item": db.encode(db.commitment(rid, aid, new))}}',
             "backend/tests/test_r6_matrix.py::test_a15_new_commitment_conditional"),
    Mutation("RA-19", "reallocate", "Obsolete commitment removal (remove_link)",
             "delivery", "return db.remove_link(link)", "return db.guard(link)",
             "backend/tests/test_r6_matrix.py::test_a16_existing_commitment_updated_once"),
    Mutation("RA-20", "reallocate", "Existing commitment update (qty + version)",
             "delivery", 'return db.put(inventory.revised(link, link["version"], quantity=new), link)',
             "return db.guard(link)",
             "backend/tests/test_r6_matrix.py::test_a16_existing_commitment_updated_once"),
    Mutation("RA-21", "reallocate", "Delivered historical stop retention",
             "delivery", "for rid in new | history]", "for rid in new]",
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RA-22", "reallocate", "Clear needsReview on successful reallocation",
             "delivery", 'changed = inventory.revised(assignment, body["expectedVersion"], stops=stops, needsReview=False)',
             'changed = inventory.revised(assignment, body["expectedVersion"], stops=stops, needsReview=assignment["needsReview"])',
             "backend/tests/test_reallocate.py::test_reallocate"),

    # --- Receive (delivery.py + auth/database wiring) ---
    Mutation("RC-01", "receive", "Shelter manager role permission",
             "auth", '"receive": {"shelter_manager"},', '"receive": {"shelter_manager", "volunteer"},',
             "backend/tests/test_handler.py::test_permission_matrix[volunteer-POST-/assignments/example-id/receive]"),
    Mutation("RC-02", "receive", "Auth stop-matching check",
             "auth", 'if not any(isinstance(stop, dict) and stop.get("requestId") == request_id for stop in stops):',
             "if False:",
             "backend/tests/test_handler.py::test_receipt_requires_matching_assignment_stop"),
    Mutation("RC-03", "receive", "Direct shelter ownership check in delivery.receive",
             "delivery", 'if request["shelterId"] not in user["shelterIds"]:', "if False:",
             "backend/tests/test_r6_matrix.py::test_r04_direct_receive_ownership"),
    Mutation("RC-04", "receive", "Commit-time USER membership/version guard",
             "database", "self.transact([guard(user), *actions, write])", "self.transact([*actions, write])",
             "backend/tests/test_r6_races.py::test_revocation_before_receipt_commit[changes1]"),
    Mutation("RC-05", "receive", "Unresolved review block",
             "delivery", 'if assignment.get("needsReview") is not False or not remaining.get(rid):',
             "if not remaining.get(rid):",
             "backend/tests/test_r6_matrix.py::test_rc05_review_block_isolated_from_target_bound"),
    Mutation("RC-06", "receive", "Non-outstanding stop block",
             "delivery", 'if assignment.get("needsReview") is not False or not remaining.get(rid):',
             'if assignment.get("needsReview") is not False:',
             "backend/tests/test_r6_matrix.py::test_rc06_non_outstanding_stop_checked_before_destinations"),
    Mutation("RC-07", "receive", "Stop-level overdelivery bound (amount > remaining[rid])",
             "delivery", 'if amount > remaining[rid] or amount > assignment["quantity"] - assignment["deliveredQuantity"]:',
             'if amount > assignment["quantity"] - assignment["deliveredQuantity"]:',
             "backend/tests/test_r6_matrix.py::test_r16_split_stop_overdelivery"),
    Mutation("RC-08", "receive", "Assignment-level overdelivery bound (amount > qty - delivered)",
             "delivery", 'if amount > remaining[rid] or amount > assignment["quantity"] - assignment["deliveredQuantity"]:',
             "if amount > remaining[rid]:",
             "backend/tests/test_r6_matrix.py::test_r16_split_stop_overdelivery",
             expected="EQUIVALENT",
             note="inventory.outstanding() guarantees every stop left >= 0 and sum(remaining.values()) == quantity - deliveredQuantity, so remaining[rid] <= quantity - deliveredQuantity always holds; amount > remaining[rid] strictly implies this guard"),
    Mutation("RC-09", "receive", "Beyond request allocation bound",
             "delivery", 'if amount > request["allocated"] or request["delivered"] + amount > request["target"]:',
             'if request["delivered"] + amount > request["target"]:',
             "backend/tests/test_r6_boundaries.py::test_broken_summaries[REQUEST#A-blanket-changes1-409]"),
    Mutation("RC-10", "receive", "Beyond request target bound",
             "delivery", 'if amount > request["allocated"] or request["delivered"] + amount > request["target"]:',
             'if amount > request["allocated"]:',
             "backend/tests/test_r6_boundaries.py::test_broken_summaries[REQUEST#A-blanket-changes2-409]"),
    Mutation("RC-11", "receive", "Stop delivered quantity increment",
             "delivery", 'delivered=s["delivered"] + amount', 'delivered=s["delivered"]',
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RC-12", "receive", "Assignment deliveredQuantity increment",
             "delivery", 'total = assignment["deliveredQuantity"] + amount',
             'total = assignment["deliveredQuantity"]',
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RC-13", "receive", "Bundle deliveredQuantity increment",
             "delivery", 'stock = inventory.revised(bundle, bundle["version"], deliveredQuantity=total, status=status)',
             'stock = inventory.revised(bundle, bundle["version"], deliveredQuantity=bundle["deliveredQuantity"], status=status)',
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RC-14", "receive", "Request allocated decrement",
             "delivery", 'allocated=request["allocated"] - amount,', 'allocated=request["allocated"],',
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RC-15", "receive", "Request delivered increment",
             "delivery", 'delivered=request["delivered"] + amount)', 'delivered=request["delivered"])',
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RC-16", "receive", "Final receipt transitions status to delivered",
             "delivery", 'status = "delivered" if final else "in_transit"', 'status = "in_transit"',
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RC-17", "receive", "Final receipt removes bundle activeAssignmentId",
             "delivery", 'if final:\n        del stock["activeAssignmentId"]',
             'if False:\n        del stock["activeAssignmentId"]',
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RC-18", "receive", "Immutable receipt insertion in transaction",
             "delivery", "db.put(receipt), db.put(audit)]", "db.put(audit)]",
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("RC-19", "receive", "Duplicate receipt ID conditional insert",
             "database", 'condition = {"ConditionExpression": "attribute_not_exists(pk)"}',
             'condition = {} if item["entityType"] == "RECEIPT" else {"ConditionExpression": "attribute_not_exists(pk)"}',
             "backend/tests/test_r6_boundaries.py::test_receipt_collision"),
    Mutation("RC-20", "receive", "Scoped receipt response (own stops only)",
             "delivery", 'visible = [s for s in stops if requests[s["requestId"]]["shelterId"] in user["shelterIds"]]',
             "visible = stops",
             "backend/tests/test_success.py::test_success_matrix"),
    Mutation("RC-21", "receive", "Transaction bundle version guard on receive",
             "delivery", "actions = [db.put(updated, assignment), db.put(stock, bundle), db.put(destination, request),",
             'actions = [db.put(updated, assignment), {"Put": {"Item": db.encode(stock)}}, db.put(destination, request),',
             "backend/tests/test_r6_matrix.py::test_r6_stale_commit_guards[receive]"),
    Mutation("RC-22", "receive", "Receive replay shelterScope revocation check",
             "database", 'if action == "receive" and not set(stored["shelterScope"]) <= set(user["shelterIds"]):',
             "if False:",
             "backend/tests/test_r6_matrix.py::test_r26_receive_replay_denied_after_shelter_revoked"),

    # --- Shared infrastructure guards (once against representative routes) ---
    Mutation("INF-01", "shared", "Access token token_use check",
             "auth", 'if not isinstance(claims, dict) or claims.get("token_use") != "access":',
             "if not isinstance(claims, dict):",
             "backend/tests/test_handler.py::test_invalid_identity_or_token_type[token_use-id]"),
    Mutation("INF-02", "shared", "Active user record check",
             "auth", 'or user.get("active") is not True', "",
             "backend/tests/test_r6_matrix.py::test_inf02_inactive_user_with_matching_sub_denied"),
    Mutation("INF-03", "shared", "Idempotency actor isolation",
             "database", 'pk = f"IDEMP#{actor}#{action}"', 'pk = f"IDEMP#shared#{action}"',
             "backend/tests/test_database.py::test_authenticated_replay_before_transition_guard"),
    Mutation("INF-04", "shared", "Idempotency payload hash check",
             "database", 'if stored["payloadHash"] != payload_hash:', "if False:",
             "backend/tests/test_receive.py::test_partial_history_and_final_replay"),
    Mutation("INF-05", "shared", "Idempotency 7-day code expiry check",
             "database", 'if stored and stored["expiresAt"] > int(clock()):', "if stored:",
             "backend/tests/test_database.py::test_expiry_ignores_delayed_ttl"),
    Mutation("INF-06", "shared", "Single version increment check in db.put",
             "database", 'if item["version"] != previous["version"] + 1:', "if False:",
             "backend/tests/test_r6_matrix.py::test_inf_version_increment_exactly_once"),
    Mutation("INF-07", "shared", "32 KiB record size preflight limit",
             "database", 'if len(json.dumps(data, separators=(",", ":")).encode()) > MAX_RECORD:', "if False:",
             "backend/tests/test_database.py::test_preflight_bounds"),
    Mutation("INF-08", "shared", "Duplicate transaction key preflight check",
             "database", "if (pk, sk) in seen:", "if False:",
             "backend/tests/test_database.py::test_preflight_bounds"),
]


INFRA_ERRORS = ("SyntaxError", "ImportError", "ModuleNotFoundError", "IndentationError", "INTERNALERROR")
FAILURE_MARKERS = ("AssertionError", "DID NOT RAISE", "Failed:", "E   assert", "ValueError", "Conflict", "Forbidden")


def run_one(m: Mutation):
    SCRATCH_ROOT.mkdir(parents=True, exist_ok=True)
    basetemp = BASETEMP_ROOT / m.mid
    basetemp.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=f"{m.mid}-", dir=SCRATCH_ROOT) as temp:
        work = Path(temp)
        for folder in ("backend", "scripts", "examples"):
            shutil.copytree(ROOT / folder, work / folder, ignore=shutil.ignore_patterns("__pycache__"))
        for fname in ("openapi.yaml", "template.yaml"):
            shutil.copy2(ROOT / fname, work / fname)
        target_file = work / "backend/app" / (m.module + ".py")
        source = target_file.read_text(encoding="utf-8")
        count = source.count(m.target)
        if count != 1:
            return m, "UNVERIFIED", f"Target matched {count} times in {m.module}.py"
        mutated = source.replace(m.target, m.replacement, 1)
        try:
            compile(mutated, str(target_file), "exec")
        except SyntaxError as exc:
            return m, "UNVERIFIED", f"Mutant SyntaxError: {exc}"
        target_file.write_text(mutated, encoding="utf-8")

        cmd = [
            sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider",
            "-q", "--tb=short", f"--basetemp={basetemp}", m.test,
        ]
        res = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
        combined = res.stdout + "\n" + res.stderr
        summary_line = next((line for line in reversed(res.stdout.splitlines()) if line.strip()), "")

        if any(err in combined for err in INFRA_ERRORS):
            return m, "UNVERIFIED", f"Infra/syntax/import error: {summary_line}"
        if res.returncode == 0:
            if m.expected == "EQUIVALENT":
                return m, "EQUIVALENT", m.note
            return m, "NOT CAUGHT", f"Test passed despite mutation ({summary_line})"
        has_failed = bool(re.search(r"\b\d+ failed\b", summary_line))
        has_error = bool(re.search(r"\b\d+ errors?\b", summary_line))
        has_marker = any(tok in combined for tok in FAILURE_MARKERS)
        if res.returncode == 1 and has_failed and not has_error and has_marker:
            return m, "CAUGHT", m.test.split("::", 1)[1]
        return m, "UNVERIFIED", f"Unexpected failure mode (rc={res.returncode}): {summary_line}"


def main():
    original = {p: p.read_bytes() for p in (ROOT / "backend/app").glob("*.py")}
    workers = int(os.getenv("WARMROUTE_MUTATION_WORKERS", "4"))
    try:
        with ThreadPoolExecutor(workers) as pool:
            results = list(pool.map(run_one, MUTATIONS))
    finally:
        if SCRATCH_ROOT.exists():
            shutil.rmtree(SCRATCH_ROOT, ignore_errors=True)
        if BASETEMP_ROOT.exists():
            shutil.rmtree(BASETEMP_ROOT, ignore_errors=True)

    assert all(p.read_bytes() == data for p, data in original.items()), "backend/app source modified!"

    counts = {"CAUGHT": 0, "NOT CAUGHT": 0, "EQUIVALENT": 0, "UNVERIFIED": 0}
    print("| ID | Group | Guard / Update | Status | Test / Explanation |")
    print("|---|---|---|---|---|")
    for m, status, detail in results:
        counts[status] += 1
        print(f"| {m.mid} | {m.group} | {m.description} | {status} | {detail} |")
    print()
    print(f"Summary ({len(results)} mutations): CAUGHT={counts['CAUGHT']}, "
          f"NOT CAUGHT={counts['NOT CAUGHT']}, EQUIVALENT={counts['EQUIVALENT']}, "
          f"UNVERIFIED={counts['UNVERIFIED']}")
    print("All scratch copies removed. Application source under backend/app/ is byte-identical.")
    if counts["NOT CAUGHT"] or counts["UNVERIFIED"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
