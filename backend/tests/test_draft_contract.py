import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTICE = "RECONSTRUCTED DRAFT - not the original team kit - needs MNSS and RVVK review"
NOTICE_LINE, SPEC_BODY = (ROOT / "openapi.yaml").read_text(encoding="utf-8").split("\n", 1)
SPEC = json.loads(SPEC_BODY)
SCHEMAS = SPEC["components"]["schemas"]


def load_example(name):
    payload = json.loads((ROOT / "examples" / name).read_text(encoding="utf-8"))
    assert next(iter(payload)) == "_notice"
    assert payload["_notice"] == NOTICE
    return payload


def test_nine_routes_and_write_idempotency():
    assert NOTICE_LINE == f"# {NOTICE}"
    operations = [
        (method, operation)
        for path in SPEC["paths"].values()
        for method, operation in path.items()
    ]
    assert len(operations) == 9
    assert SPEC["components"]["parameters"]["IdempotencyKey"]["required"]
    for method, operation in operations:
        if method != "get":
            assert {"$ref": "#/components/parameters/IdempotencyKey"} in operation["parameters"]


def test_zero_target_contract_and_fixture():
    create, change, returned = (
        SCHEMAS[name]["properties"]["target"]
        for name in ("CreateRequest", "ChangeNeed", "Request")
    )
    assert (create["minimum"], change["minimum"], returned["minimum"]) == (1, 0, 0)
    assert "quantity already delivered" in change["description"]

    allow_zero, reject_below_delivered, reject_create = load_example("zero_target.json")["cases"]
    assert allow_zero["status"] == 200
    assert allow_zero["body"]["target"] == allow_zero["requestBefore"]["delivered"] == 0
    assert allow_zero["requestAfter"]["target"] == 0
    assert reject_below_delivered["status"] == 400
    assert reject_below_delivered["body"]["target"] < reject_below_delivered["requestBefore"]["delivered"]
    assert reject_create["status"] == 400
    assert reject_create["body"]["target"] < create["minimum"]


def test_demo_inventory_ledger():
    initial = load_example("board.json")["board"]["inventory"][0]
    demo = load_example("demo_sequence.json")
    race, *steps = demo["steps"]
    assert race["expectStatusesUnordered"] == [200, 409]
    inventories = [
        {key: value for key, value in initial.items() if key != "item"},
        race["parallel"][0]["expect"]["inventory"],
        *(step["expect"]["inventory"] for step in steps),
    ]
    assert inventories[2] == inventories[3] == inventories[4]
    total = sum(inventories[0].values())
    assert all(sum(counts.values()) == total for counts in inventories)
    assert inventories[-1]["delivered"] == total
