"""Check IAM against actual botocore parameters sent by handlers to DynamoDB Local."""
import json
import os
import subprocess
from pathlib import Path

from backend.tests.test_change_need import A, PATCH
from backend.tests.test_operations import BODY, CLAIM, VERSION, demo, invoke
from backend.tests.test_reallocate import COORD, plan, stop
from backend.tests.test_receive import receive


def policy():
    runtime = os.getenv("SAM_PYTHON", "D:/tools_for_aws/sam-cli-1.150.0/PFiles64/Amazon/AWSSAMCLI/runtime/python.exe")
    script = ("import json; from samcli.yamlhelper import yaml_parse; "
              "print(json.dumps(yaml_parse(open('template.yaml').read())['Resources']))")
    resources = json.loads(subprocess.check_output([runtime, "-B", "-c", script],
                                                  cwd=Path(__file__).resolve().parents[2]))
    role = resources["WarmRouteFunction"]["Properties"]["Role"]["Fn::GetAtt"][0]
    grants = set()
    for inline in resources[role]["Properties"]["Policies"]:
        for rule in inline["PolicyDocument"]["Statement"]:
            actions = rule["Action"]
            for action in actions if isinstance(actions, list) else [actions]:
                if action.startswith("logs:"):
                    continue
                assert rule["Effect"] == "Allow"
                assert rule["Resource"] == {"Fn::GetAtt": ["WarmRouteTable", "Arn"]}
                condition = rule["Condition"]
                assert condition["Null"] == {"dynamodb:LeadingKeys": "false"}
                for prefix in condition["ForAllValues:StringLike"]["dynamodb:LeadingKeys"]:
                    grants.add((action, prefix))
    return grants


def test_inventory_permissions(demo):
    required, calls = set(), set()

    def observe(model, params, **kw):
        # Transactions are authorized per enclosed action, including Get and ConditionCheck.
        calls.add(model.name)
        if model.name in ("TransactGetItems", "TransactWriteItems"):
            operations = [next(iter(item.items())) for item in params["TransactItems"]]
        else:
            operations = [(model.name, params)]
        for operation, args in operations:
            assert args["TableName"] == demo.table
            if operation == "Query":
                data = {"pk": args["ExpressionAttributeValues"][":pk"]}
            else:
                data = args["Item"] if operation == "Put" else args["Key"]
            pk = data["pk"]["S"]
            prefix = pk if pk.startswith("BOARD#") else pk.split("#")[0] + "#*"
            action = operation if operation in ("GetItem", "Query") else operation + "Item"
            required.add(("dynamodb:" + action, prefix))

    demo.client.meta.events.register("before-parameter-build.dynamodb.*", observe)

    def ok(*args):
        code, body = invoke(*args)
        assert code == 200, body
        return body

    ok(COORD, "/bundles", dict(pointId="C1", quantity=4, item="jacket"))
    ok(A, "/requests", dict(shelterId="A", target=4, urgency="normal", item="jacket"))
    aid = ok("demo-v1", CLAIM, BODY)["id"]
    ok("demo-v1", "/assignments/" + aid + "/cancel", VERSION)
    aid = ok("demo-v1", CLAIM, dict(BODY, expectedBundleVersion=3, expectedRequestVersion=3))["id"]
    path = "/assignments/" + aid
    ok("demo-v1", path + "/pickup", VERSION)
    ok(A, PATCH, dict(target=60, expectedVersion=4))
    ok(COORD, path + "/reallocate", plan(2, stop("A", 50, 5)))
    ok(A, path + "/receive", receive(3, 3))
    ok(COORD, "/board")
    assert calls == {"TransactWriteItems", "TransactGetItems", "GetItem", "Query"}
    granted = policy()
    for prefix in sorted({p for _, p in required | granted}):
        print(prefix, *[",".join(sorted(a.split(":")[1] for a, p in group if p == prefix))
                        for group in (required, granted)])
    assert required == granted
