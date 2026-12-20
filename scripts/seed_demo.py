"""Fictional local fixture bootstrap. Run with python -m scripts.seed_demo."""

import json
from pathlib import Path

from backend.app import database as db
from backend.app.inventory import need, units
from scripts.setup_local_db import arguments, local_store, validate_local


def users_from_mapping(mapping, shelters):
    """R3 will supply a private mapping separately from the local fixture."""
    users = []
    for sub, config in mapping.items():
        role, ids = config["role"], config["shelterIds"]
        if (not sub or "@" in sub or role not in {"coordinator", "volunteer", "shelter_manager"}
                or not isinstance(ids, list) or not set(ids) <= shelters
                or bool(ids) != (role == "shelter_manager")):
            raise ValueError("Invalid user mapping")
        users.append(db.record(f"USER#{sub}", "USER", sub=sub, role=role, active=True, shelterIds=ids))
    return users


def initial_records(board, mapping):
    directory = db.record(db.DIRECTORY, "BOARD", placeIds=[], requestIds=[], bundleIds=[])
    rows = [directory]
    for place in board["places"]:
        directory["placeIds"].append(place["id"])
        rows.append(db.record("PLACE#" + place["id"], "PLACE", active=True,
                              id=place["id"], name=place["name"], role=place["role"]))
    for bundle in board["bundles"]:
        directory["bundleIds"].append(bundle["id"])
        rows.append(db.record("BUNDLE#" + bundle["id"], "BUNDLE", id=bundle["id"],
                              quantity=units(bundle["quantity"], 1), item=bundle["item"],
                              pointId=bundle["pointId"], status="available", deliveredQuantity=0))
    for request in board["requests"]:
        need(request["target"], 0, 0, creating=True)
        directory["requestIds"].append(request["id"])
        rows.append(db.record("REQUEST#" + request["id"], "REQUEST", id=request["id"],
                              shelterId=request["shelterId"], target=request["target"],
                              allocated=0, delivered=0, item=request["item"], urgency=request["urgency"]))
    shelters = {p["id"] for p in board["places"] if p["role"] == "shelter"}
    return rows + users_from_mapping(mapping, shelters)


def seed(store):
    validate_local(store.client.meta.endpoint_url, store.table)
    board = json.loads((Path(__file__).resolve().parents[1] / "examples/board.json").read_text(
        encoding="utf-8"))["board"]
    mapping = {
        "demo-coordinator": {"role": "coordinator", "shelterIds": []},
        "demo-v1": {"role": "volunteer", "shelterIds": []},
        "demo-v2": {"role": "volunteer", "shelterIds": []},
    }
    for place in board["places"]:
        if place["role"] == "shelter":
            mapping["demo-manager-" + place["id"]] = {
                "role": "shelter_manager", "shelterIds": [place["id"]]}
    rows = initial_records(board, mapping)
    if store.get(db.DIRECTORY) is None:
        try:
            store.transact([db.put(row) for row in rows])
            return "created"
        except db.Conflict:
            pass
    for row in rows:
        existing = store.get(row["pk"])
        if not existing or any(existing.get(k) != row[k] for k in
                               ("entityType", "sub", "id", "pointId", "shelterId", "item") if k in row):
            raise ValueError("Incomplete or conflicting demo fixture. Review manually.")
    return "preserved"


if __name__ == "__main__":
    args = arguments()
    print(seed(local_store(args.endpoint, args.table)))
