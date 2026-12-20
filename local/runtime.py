"""Foreground Windows launcher. One named stop event per interactive session."""
import ctypes
from ctypes import wintypes
from contextlib import contextmanager, nullcontext
import sys
import os
from pathlib import Path
import socket
import subprocess
import time

from botocore.exceptions import BotoCoreError

from local.planner_preview import preview
from local.local_api import ENDPOINT, HOST, TABLE, announce, server
from scripts.seed_demo import seed
from scripts.setup_local_db import local_store, setup


kernel = ctypes.WinDLL("kernel32", use_last_error=True)
kernel.CreateEventW.restype = kernel.CreateJobObjectW.restype = wintypes.HANDLE
STOP = r"Local\WarmRouteLocalStop"


def checked(value):
    if not value:
        raise ctypes.WinError(ctypes.get_last_error())
    return value


def contain_children():
    """Let Windows terminate child processes even if the terminal is closed."""
    class Limits(ctypes.Structure):
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD),
                    ("working_set", ctypes.c_size_t * 2), ("process_limit", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD),
                    ("scheduling", wintypes.DWORD)]

    class Extended(ctypes.Structure):
        _fields_ = [("basic", Limits), ("io", ctypes.c_uint64 * 6),
                    ("memory", ctypes.c_size_t * 4)]

    limits = Extended()
    limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    job = wintypes.HANDLE(checked(kernel.CreateJobObjectW(None, None)))
    checked(kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)))
    # Keep the non-inheritable handle open until this dedicated launcher process exits.
    checked(kernel.AssignProcessToJobObject(job, wintypes.HANDLE(-1)))


@contextmanager
def dynamo(jar, stop):
    if not jar.is_file():
        raise ValueError("Check WARMROUTE_DDB_LOCAL_JAR")
    port = int(ENDPOINT.rsplit(":", 1)[1])
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        probe.bind((HOST, port))
    store = local_store(ENDPOINT, TABLE)
    process = subprocess.Popen([
        "java", f"-Djava.library.path={jar.parent / 'DynamoDBLocal_lib'}",
        "-jar", str(jar), "-inMemory", "-sharedDb", "-disableTelemetry", "-port", str(port),
    ], cwd=jar.parent, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)
    try:
        deadline = time.monotonic() + 60
        while process.poll() is None and time.monotonic() < deadline:
            if kernel.WaitForSingleObject(stop, 200) == 0:
                raise KeyboardInterrupt
            try:
                store.client.list_tables()
                break
            except BotoCoreError:
                continue
        else:
            raise RuntimeError("DynamoDB Local did not become ready")
        setup(store)
        print(f"DynamoDB Local {ENDPOINT} | {TABLE} | seed {seed(store)}", flush=True)
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=10)
        store.client.close()
        print("DynamoDB Local stopped.", flush=True)


@contextmanager
def frontend():
    folder = Path(__file__).resolve().parents[1] / "frontend"
    vite = folder / "node_modules" / "vite" / "bin" / "vite.js"
    if not vite.is_file():
        raise ValueError("Run npm ci in frontend first")
    env = dict(os.environ, VITE_APP_MODE="local", VITE_API_BASE_URL="http://127.0.0.1:3000",
               VITE_PLANNER_BASE_URL="http://127.0.0.1:3001")
    with preview():
        process = subprocess.Popen(["node", str(vite), "--host", "localhost", "--port", "5173",
                                    "--strictPort"], cwd=folder, env=env)
        try:
            print("Planner preview on 127.0.0.1:3001. Open http://localhost:5173/app when Vite is ready.", flush=True)
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=10)


def main():
    handle = kernel.CreateEventW(None, True, False, STOP)
    exists = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    stop = wintypes.HANDLE(checked(handle))
    try:
        if exists:
            print("WarmRoute already starting or running. Existing data preserved.")
            return
        contain_children()
        ui = frontend() if "--frontend" in sys.argv else nullcontext()
        with (server(ENDPOINT) as api,
              dynamo(Path(os.environ["WARMROUTE_DDB_LOCAL_JAR"]), stop) as java,
              ui as node):
            announce(api)
            api.timeout = 0.25
            while kernel.WaitForSingleObject(stop, 0) == 258:  # WAIT_TIMEOUT
                if java.poll() is not None:
                    raise RuntimeError("DynamoDB Local exited unexpectedly")
                if node and node.poll() is not None:
                    raise RuntimeError("Frontend exited. Check Node and port 5173.")
                api.handle_request()
    finally:
        kernel.CloseHandle(stop)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (ValueError, RuntimeError, OSError) as exc:
        raise SystemExit(f"WarmRoute startup or runtime error: {exc}") from None
