"""Regression tests for the public planner CLI and approval checks."""
from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from backend.algorithms import (
    NotReady, check_freshness, materialize_reallocate_body, propose_redistribution,
    validate_snapshot,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = Path(__file__).parent / "fixtures" / "planner"


@pytest.fixture
def route(tmp_path):
    board = json.loads((FIXTURES / "fx_transit.json").read_text())["board"]
    board["requests"][0]["target"] = 0
    board["requests"][1]["target"] = 50
    path = tmp_path / "board.json"
    path.write_text(json.dumps(board))
    return path


def cli(*args):
    return subprocess.run([sys.executable, "-B", "-m", "backend.algorithms.cli", *args],
                          text=True, capture_output=True, cwd=ROOT, timeout=15)


@pytest.mark.parametrize("edit", [
    lambda p: p.update(reasons=None),
    lambda p: p.update(reasons="ok"),
    lambda p: p.update(reasons=[{}]),
    lambda p: p.update(removed=[]),
    lambda p: p.update(stops=[None]),
    lambda p: p.update(status="INSUFFICIENT_CAPACITY"),
    lambda p: p.update(load=True),
    lambda p: p["stops"][0].update(capacity=100),
    lambda p: p["captured"].update(bundle=["other", 3]),
    lambda p: p.update(intentFingerprint="wrong"),
    lambda p: p["captured"].update(involvedRequests=["B-blanket"]),
    lambda p: p["captured"].update(involvedRequests=["A-blanket"]),
    lambda p: p["captured"].update(requests=[["B-blanket", 1]], involvedRequests=["B-blanket"]),
    lambda p: p["removed"][0].update(version=9),
    lambda p: p["stops"][0].update(expectedRequestVersion=True),
    lambda p: p["requestBody"]["stops"][0].update(quantity=49),
    lambda p: p["requestBody"]["stops"][0].update(expectedRequestVersion=True),
])
def test_reject_corrupt_approval(route, edit):
    result = cli("redistribute", "--board", route, "--assignment", "AS1")
    assert result.returncode == 0
    proposal = json.loads(result.stdout)
    edit(proposal)
    path = route.with_name("proposal.json")
    path.write_text(json.dumps(proposal))
    failed = cli("freshness", "--proposal", path, "--board", route)
    assert failed.returncode == 1 and not failed.stdout
    assert json.loads(failed.stderr)["status"] == "INVALID_PROPOSAL"


def test_library_cannot_demote_removed_request_to_advisory(route):
    snap = validate_snapshot(json.loads(route.read_text()), scope="coordinator").snapshot
    p = propose_redistribution(snap, "AS1")
    bad = replace(p, captured=replace(p.captured, involvedRequests=("B-blanket",)))
    assert check_freshness(bad, snap).status == "INVALID_PROPOSAL"
    with pytest.raises(NotReady):
        materialize_reallocate_body(bad)


def test_library_checks_actual_assignment_even_if_metadata_agrees(route):
    snap = validate_snapshot(json.loads(route.read_text()), scope="coordinator").snapshot
    p = propose_redistribution(snap, "AS1")
    forged = replace(p, removed=(), noop=True,
                     stops=(replace(p.stops[0], previousOutstanding=50, retained=True),),
                     captured=replace(p.captured, involvedRequests=("B-blanket",)))
    assert check_freshness(forged, snap).status == "INVALID_PROPOSAL"
    wrong = replace(p, captured=replace(p.captured, bundle=("other", 3)))
    assert check_freshness(wrong, snap).status == "INVALID_PROPOSAL"


def test_i08_isolated_cli(route, tmp_path):
    # Run each command in a clean interpreter with no user site, AWS profile or network.
    program = """
import os, runpy, sys
assert not any(k.startswith('AWS_') for k in os.environ)
def guard(event, args):
    if event.startswith('socket.') or event in ('subprocess.Popen', 'os.system'):
        raise AssertionError(event)
sys.addaudithook(guard)
sys.path.insert(0, sys.argv.pop(1))
runpy.run_module('backend.algorithms.cli', run_name='__main__')
"""
    env = {k: os.environ[k] for k in ("SYSTEMROOT", "SystemRoot", "WINDIR") if k in os.environ}
    env.update(HOME=str(tmp_path), USERPROFILE=str(tmp_path))
    def isolated(*args):
        result = subprocess.run([sys.executable, "-I", "-S", "-B", "-c", program, ROOT, *args],
                                env=env, cwd=tmp_path, text=True, capture_output=True, timeout=15)
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)
    assert isolated("recommend-claims", "--board", FIXTURES / "fx_seed.json")["status"] == "READY"
    proposal = isolated("redistribute", "--board", route, "--assignment", "AS1")
    path = tmp_path / "preview.json"
    path.write_text(json.dumps(proposal))
    assert isolated("freshness", "--proposal", path, "--board", route)["status"] == "FRESH"


def test_windows_utf8_board_export(route):
    route.write_bytes(b"\xef\xbb\xbf" + route.read_bytes())
    result = cli("redistribute", "--board", route, "--assignment", "AS1")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "READY"


@pytest.mark.parametrize("status, delivered", [("reserved", 1), ("in_transit", 50)])
def test_reject_impossible_live_load(route, status, delivered):
    board = json.loads(route.read_text())
    board["assignments"][0]["status"] = board["bundles"][0]["status"] = status
    board["assignments"][0]["stops"][0]["delivered"] = delivered
    result = validate_snapshot(board, scope="volunteer")
    assert not result.ok
    assert any(e.code == "E_STATUS_MISMATCH" for e in result.errors)
