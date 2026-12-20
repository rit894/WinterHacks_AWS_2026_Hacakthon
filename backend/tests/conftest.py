import os
import socket
import subprocess
import time
from pathlib import Path
from uuid import uuid4

import pytest
from botocore.exceptions import BotoCoreError

from scripts.setup_local_db import local_store, setup


@pytest.fixture(scope="session")
def endpoint():
    root = Path(os.getenv("DYNAMODB_LOCAL_DIR", "D:/tools_for_aws/dynamodb-local-2026-07-31"))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    # Launch the JVM directly. Windows javapath can leave a child server running.
    settings = subprocess.check_output(["java", "-XshowSettings:properties", "-version"],
                                       stderr=subprocess.STDOUT, text=True)
    java_home = next(line.split("=", 1)[1].strip() for line in settings.splitlines()
                     if line.strip().startswith("java.home ="))
    java = Path(java_home) / "bin" / ("java.exe" if os.name == "nt" else "java")
    process = subprocess.Popen([
        str(java), f"-Djava.library.path={root / 'DynamoDBLocal_lib'}", "-jar",
        str(root / "DynamoDBLocal.jar"), "-inMemory", "-sharedDb", "-disableTelemetry",
        "-port", str(port),
    ], cwd=root)
    try:
        probe = local_store(url, "warmroute-demo-probe")
        for _ in range(30):
            try:
                probe.client.list_tables()
                break
            except BotoCoreError:
                if process.poll() is not None:
                    raise
                time.sleep(0.2)
        else:
            pytest.fail("DynamoDB Local readiness timeout")
        yield url
    finally:
        process.terminate()
        process.wait(timeout=10)


@pytest.fixture
def store(endpoint):
    database = local_store(endpoint, "warmroute-demo-" + uuid4().hex)
    setup(database)
    return database
