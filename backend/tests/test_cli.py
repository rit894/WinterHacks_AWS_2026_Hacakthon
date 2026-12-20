from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "planner"
REPO_ROOT = Path(__file__).parent.parent.parent


def _run_cli(*args: str, stdin_data: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", "-m", "backend.algorithms.cli", *args],
        cwd=REPO_ROOT,
        input=stdin_data,
        capture_output=True,
        text=True,
    )


def _load_board(name: str) -> dict:
    with (FIXTURES_DIR / f"{name}.json").open("r", encoding="utf-8") as f:
        return json.load(f)["board"]


def _write_json(path: Path, data: dict) -> str:
    path.write_text(json.dumps(data), encoding="utf-8")
    return str(path)


def test_recommend_claims_ready_file_and_stdin(tmp_path: Path) -> None:
    board = _load_board("fx_seed")
    board_path = _write_json(tmp_path / "seed.json", board)

    res = _run_cli("recommend-claims", "--board", board_path)
    assert res.returncode == 0, res.stderr
    assert res.stderr == ""
    data = json.loads(res.stdout)
    assert data["status"] == "READY"
    assert data["requestBody"] == {
        "requestId": "A-blanket",
        "expectedBundleVersion": 1,
        "expectedRequestVersion": 1,
    }
    assert "inputFingerprint" in data
    assert "intentFingerprint" in data
    assert "captured" in data
    assert "stops" in data
    assert "shortage" in data
    assert "removed" in data
    assert "reasons" in data

    # Same output via stdin and canonical (sorted keys)
    res_stdin = _run_cli("recommend-claims", "--board", "-", stdin_data=json.dumps(board))
    assert res_stdin.returncode == 0
    assert res_stdin.stdout == res.stdout
    assert list(json.loads(res.stdout).keys()) == sorted(json.loads(res.stdout).keys())


def test_recommend_claims_volunteer_scope(tmp_path: Path) -> None:
    board = _load_board("fx_seed")
    # Make inventory mismatch so coordinator would fail, volunteer still succeeds
    board["inventory"][0]["available"] = 999
    board_path = _write_json(tmp_path / "vol.json", board)

    res_coord = _run_cli("recommend-claims", "--board", board_path)
    assert res_coord.returncode == 1
    err = json.loads(res_coord.stderr)
    assert "error" in err

    res_vol = _run_cli("recommend-claims", "--board", board_path, "--volunteer", "v1")
    assert res_vol.returncode == 0, res_vol.stderr
    data = json.loads(res_vol.stdout)
    assert data["status"] == "READY"
    assert data["requestBody"]["requestId"] == "A-blanket"


def test_recommend_claims_no_eligible_request(tmp_path: Path) -> None:
    board = _load_board("fx_seed")
    board["requests"][0]["target"] = 10
    board["requests"][1]["target"] = 10
    board_path = _write_json(tmp_path / "none.json", board)

    res = _run_cli("recommend-claims", "--board", board_path)
    assert res.returncode == 2
    data = json.loads(res.stdout)
    assert data["status"] == "NO_ELIGIBLE_REQUEST"
    assert "requestBody" not in data


def test_redistribute_ready(tmp_path: Path) -> None:
    board = _load_board("fx_transit")
    board_path = _write_json(tmp_path / "transit.json", board)

    res = _run_cli("redistribute", "--board", board_path, "--assignment", "AS1")
    assert res.returncode == 0, res.stderr
    data = json.loads(res.stdout)
    assert data["status"] == "READY"
    assert data["shortage"] == 0
    assert data["removed"] == []
    assert data["requestBody"] == {
        "expectedVersion": 3,
        "stops": [
            {"requestId": "A-blanket", "quantity": 20, "expectedRequestVersion": 3},
            {"requestId": "B-blanket", "quantity": 30, "expectedRequestVersion": 1},
        ],
    }
    assert data["captured"]["assignment"] == ["AS1", 3]
    assert data["captured"]["bundle"] == ["B1", 3]
    assert data["inputFingerprint"]
    assert data["intentFingerprint"]
    assert "Idempotency-Key" not in data["requestBody"]


def test_redistribute_insufficient_capacity_no_body(tmp_path: Path) -> None:
    board = _load_board("fx_transit")
    board["requests"][0]["target"] = 0
    board_path = _write_json(tmp_path / "short.json", board)

    res = _run_cli("redistribute", "--board", board_path, "--assignment", "AS1")
    assert res.returncode == 2
    data = json.loads(res.stdout)
    assert data["status"] == "INSUFFICIENT_CAPACITY"
    assert data["shortage"] == 20
    assert "requestBody" not in data
    assert len(data["removed"]) == 1
    assert data["removed"][0]["requestId"] == "A-blanket"
    assert data["removed"][0]["version"] == 3


def test_redistribute_not_applicable(tmp_path: Path) -> None:
    board = _load_board("fx_transit")
    board["assignments"][0]["status"] = "reserved"
    board["bundles"][0]["status"] = "reserved"
    board["inventory"][0]["inTransit"] = 0
    board["inventory"][0]["reserved"] = 50
    board_path = _write_json(tmp_path / "reserved.json", board)

    res = _run_cli("redistribute", "--board", board_path, "--assignment", "AS1")
    assert res.returncode == 2
    data = json.loads(res.stdout)
    assert data["status"] == "NOT_APPLICABLE"
    assert "requestBody" not in data


def test_freshness_fresh_and_stale_removed_destination(tmp_path: Path) -> None:
    board = _load_board("fx_transit")
    board["requests"][0]["target"] = 0
    board["requests"][1]["target"] = 50
    board_path = _write_json(tmp_path / "base.json", board)

    prop_res = _run_cli("redistribute", "--board", board_path, "--assignment", "AS1")
    assert prop_res.returncode == 0
    prop_path = tmp_path / "proposal.json"
    prop_path.write_text(prop_res.stdout, encoding="utf-8")

    # Fresh against same board
    fresh_res = _run_cli("freshness", "--proposal", str(prop_path), "--board", board_path)
    assert fresh_res.returncode == 0, fresh_res.stderr
    fresh_data = json.loads(fresh_res.stdout)
    assert fresh_data["status"] == "FRESH"
    assert fresh_data["recomputeRequired"] is False
    assert "requestBody" not in fresh_data

    # Stale when removed old destination version moves 3 -> 4
    stale_board = copy.deepcopy(board)
    stale_board["requests"][0]["version"] = 4
    stale_path = _write_json(tmp_path / "stale.json", stale_board)
    stale_res = _run_cli("freshness", "--proposal", str(prop_path), "--board", stale_path)
    assert stale_res.returncode == 2
    stale_data = json.loads(stale_res.stdout)
    assert stale_data["status"] == "STALE_SNAPSHOT"
    assert stale_data["recomputeRequired"] is True
    assert any(c["id"] == "A-blanket" for c in stale_data["changes"])
    assert "requestBody" not in stale_data


def test_invalid_snapshot_and_bad_args_exit_1(tmp_path: Path) -> None:
    bad_board_path = _write_json(tmp_path / "bad.json", {"places": []})
    res = _run_cli("redistribute", "--board", bad_board_path, "--assignment", "AS1")
    assert res.returncode == 1
    assert res.stdout == ""
    err = json.loads(res.stderr)
    assert err["status"] == "INVALID_SNAPSHOT"
    assert "errors" in err

    # Unknown subcommand / missing required flag
    res_arg = _run_cli("redistribute", "--board", bad_board_path)
    assert res_arg.returncode == 1
    assert res_arg.stdout == ""
    err_arg = json.loads(res_arg.stderr)
    assert "error" in err_arg

    # Missing file
    res_missing = _run_cli("recommend-claims", "--board", str(tmp_path / "does_not_exist.json"))
    assert res_missing.returncode == 1
    assert res_missing.stdout == ""
    err_missing = json.loads(res_missing.stderr)
    assert "error" in err_missing
