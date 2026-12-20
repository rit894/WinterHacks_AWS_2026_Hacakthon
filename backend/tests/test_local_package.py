"""Fresh, offline SAM build. Never accept local authentication code in Lambda."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]


def sam_command():
    configured = os.environ.get("WARMROUTE_SAM") or shutil.which("sam")
    if configured:
        return Path(configured)
    # Portable install next to the venv collection on Windows.
    candidates = sorted(Path(sys.prefix).parents[1].glob("sam-cli-*/PFiles64/Amazon/AWSSAMCLI/bin/sam.cmd"))
    if not candidates:
        raise RuntimeError("Put SAM CLI on PATH or set WARMROUTE_SAM to its executable")
    return candidates[-1]


def test_fresh_sam_build_excludes_local_auth():
    sam = sam_command()
    with tempfile.TemporaryDirectory() as work:
        build = Path(work) / "build"
        env = dict(os.environ, __SAM_CLI_APP_DIR=str(Path(work) / "config"),
                   SAM_CLI_TELEMETRY="0", AWS_EC2_METADATA_DISABLED="true", PYTHONDONTWRITEBYTECODE="1")
        runtime = sam.parent.parent / "runtime" / "python.exe"
        if runtime.is_file():
            # Suppress the SAM CLI update probe in an isolated configuration.
            subprocess.run([runtime, "-B", "-c",
                            "from time import time; from samcli.cli.global_config import GlobalConfig; "
                            "GlobalConfig().last_version_check = time()"], check=True, env=env)
        subprocess.run([sam, "build", "--no-cached", "--template-file", "template.yaml",
                        "--build-dir", build], cwd=ROOT, check=True, env=env, timeout=180)
        artifact = build / "WarmRouteFunction"
        files = {f.relative_to(artifact).as_posix(): f.read_bytes()
                 for f in artifact.rglob("*") if f.is_file()}
        assert files and files == {f.name: f.read_bytes() for f in (ROOT / "backend/app").glob("*.py")}
        for path in build.rglob("*"):
            assert "local" not in path.relative_to(build).parts
            if path.is_file():
                assert b"x-demo-user" not in path.read_bytes().lower()
        print(f"SAM isolation passed: {len(files)} app modules, no local/ or X-Demo-User")
