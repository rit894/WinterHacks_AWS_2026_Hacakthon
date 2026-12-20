"""Opt-in local backend for planner tests, with a fresh table on every reset."""
from contextlib import ExitStack
from threading import Thread
from uuid import uuid4

import pytest


@pytest.fixture
def isolated_api(endpoint, monkeypatch):
    from local import local_api
    from scripts.seed_demo import seed
    from scripts.setup_local_db import local_store, setup

    monkeypatch.setenv("WARMROUTE_LOCAL", "1")
    with ExitStack() as stack:
        def reset():
            stack.close()
            table = "warmroute-demo-" + uuid4().hex
            store = local_store(endpoint, table)
            stack.callback(store.client.close)
            setup(store)
            stack.callback(store.client.delete_table, TableName=table)
            seed(store)
            server = stack.enter_context(local_api.server(endpoint, table, port=0))
            worker = Thread(target=server.serve_forever, args=(0.05,))
            worker.start()
            stack.callback(worker.join, 10)
            stack.callback(server.shutdown)
            return f"http://127.0.0.1:{server.server_port}"

        yield reset


@pytest.fixture(autouse=True)
def _configure_reset(request, monkeypatch):
    if request.module.ISOLATED:
        reset_api = request.getfixturevalue("isolated_api")

        def restart():
            monkeypatch.setattr(request.module, "API_URL", reset_api())

        monkeypatch.setattr(request.module, request.module.RESET_FUNCTION, restart)
    elif request.module.API_URL:
        from urllib.parse import urlsplit
        url = urlsplit(request.module.API_URL)
        if (url.scheme != "http" or url.hostname not in ("127.0.0.1", "localhost", "::1")
                or not url.port or url.username is not None or url.path or url.query or url.fragment):
            pytest.fail("Planner integration tests require a loopback HTTP API")
