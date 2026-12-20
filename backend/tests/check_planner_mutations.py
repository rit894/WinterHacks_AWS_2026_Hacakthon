"""Run from repo root with python -B -m backend.tests.check_planner_mutations."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2]
R = "redistribution.py"
M = "models.py"
CASES = [
    (R, "other = r.allocated - own", "other = r.allocated"),
    (R, "load = sum(old.values())", "load = bundle.quantity"),
    ("allocation.py", "if r.item == bundle.item and open_need", "if open_need"),
    (R, "elif shortage == 0:", "elif True:"),
    (R, "expectedRequestVersion=req.version,", "expectedRequestVersion=1,"),
    (R, "if rid in req_map),", "if rid in new_ids),"),
    (R, "quantity=qty,", "quantity=qty + req.delivered,"),
    (R, "if qty > 0:", "if qty >= 0:"),
    (M, "return type(value) is int", "return isinstance(value, int)"),
    (R, "len(old_keys | new_keys) <= limits.old_new_union", "True"),
    ("priority.py", "slack, request.id)", "slack, '')"),
    (M, "places: list[Place] = []", "board['places'].reverse()\n    places: list[Place] = []"),
    (R, 'if assignment.status != "in_transit":', 'if assignment.status not in ("in_transit", "reserved"):'),
    (M, "if not a.needsReview:", "if True:"),
    (M, "if r.allocated != alloc_by_req[r.id]:", "if False:"),
]


def run(case):
    with tempfile.TemporaryDirectory(prefix="planner-check-") as folder:
        root = Path(folder)
        algorithms = root / "backend/algorithms"
        tests = root / "backend/tests"
        shutil.copytree(ROOT / "backend/algorithms", algorithms, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copytree(ROOT / "backend/tests/fixtures/planner", tests / "fixtures/planner")
        for name in ("algorithms", "redistribution", "planner_bounds"):
            shutil.copy(ROOT / f"backend/tests/test_{name}.py", tests)
        if case:
            name, before, after = case
            path = algorithms / name
            source = path.read_text(encoding="utf-8")
            if before == "if qty > 0:":
                source = source.replace("if remaining <= 0:", "if remaining < 0:")
            if source.count(before) != 1:
                return "UNVERIFIED anchor " + before
            path.write_text(source.replace(before, after), encoding="utf-8")
        env = dict(os.environ, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", PYTEST_ADDOPTS="")
        env.pop("PYTHONPATH", None)
        result = subprocess.run([sys.executable, "-B", "-m", "pytest", "-q", "--noconftest",
                                 "--junitxml=report.xml", "backend/tests"], cwd=root, env=env,
                                text=True, capture_output=True, timeout=90)
        report = root / "report.xml"
        if result.returncode not in (0, 1) or not report.exists():
            return "UNVERIFIED " + result.stdout[-300:]
        xml = ElementTree.parse(report)
        if xml.findall(".//error") or xml.findall(".//skipped") or not xml.findall(".//testcase"):
            return "UNVERIFIED test error"
        if result.returncode == 0:
            return "NOT CAUGHT" if case else "BASELINE OK"
        for test in xml.findall(".//testcase"):
            failure = test.find("failure")
            if failure is not None and failure.get("message", "").startswith(("assert ", "AssertionError")):
                return "CAUGHT " + test.get("name")
        return "UNVERIFIED no assertion failure"


def main():
    baseline = run(None)
    print(baseline, flush=True)
    if baseline != "BASELINE OK":
        return 1
    ok = True
    for i, case in enumerate(CASES, 1):
        outcome = run(case)
        print(f"M{i:02} {outcome}", flush=True)
        ok &= outcome.startswith("CAUGHT ")
    return int(not ok)


if __name__ == "__main__":
    raise SystemExit(main())
