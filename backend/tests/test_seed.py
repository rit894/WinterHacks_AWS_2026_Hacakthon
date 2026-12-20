import subprocess
import sys

import pytest

from backend.app import database as db
from backend.app.inventory import revised
from scripts.seed_demo import seed
from scripts.setup_local_db import local_store, setup


def test_local_commands(endpoint):
    for module, expected in [("scripts.setup_local_db", "Local demo table ready"),
                             ("scripts.seed_demo", "created"), ("scripts.seed_demo", "preserved")]:
        result = subprocess.run([sys.executable, "-B", "-m", module, "--environment", "local",
                                 "--endpoint", endpoint], check=True, capture_output=True, text=True)
        assert result.stdout.strip() == expected
        print(module, result.stdout.strip())


def test_seed_preserves_progress(store):
    setup(store)
    assert seed(store) == "created"
    assert seed(store) == "preserved"
    bundle = store.get("BUNDLE#B1")
    changed = revised(bundle, 1, status="reserved", activeAssignmentId="existing")
    store.transact([db.put(changed, bundle)])
    assert seed(store) == "preserved"
    assert store.get(bundle["pk"]) == changed
    assert store.client.scan(TableName=store.table, Select="COUNT")["Count"] == 12


@pytest.mark.parametrize("url,table", [
    ("https://example.org", "warmroute-demo-local"),
    ("http://localhost:8000", "production"),
    ("http://127.0.0.1@example.org:8000", "warmroute-demo-local"),
])
def test_reject_unsafe_targets(url, table):
    with pytest.raises(ValueError):
        local_store(url, table)
