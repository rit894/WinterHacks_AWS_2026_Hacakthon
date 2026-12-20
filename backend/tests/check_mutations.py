"""Run manually from the repository root. Each isolated mutant must fail its named test."""

import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
MUTATIONS = [
    ("claims", 'bundle["status"] != "available" or bundle.get("activeAssignmentId")',
     "False", "status_guard"),
    ("claims", 'body["expectedBundleVersion"]', 'bundle["version"]', "stale_bundle"),
    ("claims", 'body["expectedRequestVersion"]', 'request["version"]', "stale_request"),
    ("claims", "capacity < quantity", "False", "capacity"),
    ("database", 'condition = {"ConditionExpression": "attribute_not_exists(pk)"}',
     'condition = {} if item["entityType"] == "ASSIGNMENT" else {"ConditionExpression": "attribute_not_exists(pk)"}',
     "assignment_collision"),
    ("database", 'stored["payloadHash"] != payload_hash', "False", "replay"),
    ("auth", 'assignment["volunteerId"] != user["sub"]', "False", "other_item_and_owner"),
]


def run():
    original = {p: p.read_bytes() for p in (ROOT / "backend/app").glob("*.py")}
    for module, check, replacement, test in MUTATIONS:
        with TemporaryDirectory(prefix="warmroute-mutation-") as temp:
            work = Path(temp)
            for folder in ("backend", "scripts", "examples"):
                shutil.copytree(ROOT / folder, work / folder, ignore=shutil.ignore_patterns("__pycache__"))
            target = work / "backend/app" / (module + ".py")
            source = target.read_text(encoding="utf-8")
            assert source.count(check) == 1, check
            target.write_text(source.replace(check, replacement), encoding="utf-8")
            node = f"backend/tests/test_operations.py::test_{test}"
            result = subprocess.run([sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider",
                                     "-q", "--tb=short", node], cwd=work, capture_output=True, text=True)
            expected_failure = any(text in result.stdout for text in ("AssertionError", "ValueError", "E   assert"))
            if result.returncode != 1 or "1 failed" not in result.stdout or not expected_failure:
                raise RuntimeError(f"NOT CAUGHT: {check}\n{result.stdout}\n{result.stderr}")
            print(f"CAUGHT: {check} -> test_{test}", flush=True)
        assert all(p.read_bytes() == data for p, data in original.items())
    print("All seven scratch copies removed. Application source is byte-identical.")


if __name__ == "__main__":
    run()
