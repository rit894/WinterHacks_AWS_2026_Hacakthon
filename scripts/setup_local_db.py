"""Run with python -m scripts.setup_local_db against loopback only."""

import argparse
import re
from urllib.parse import urlsplit

import boto3
from botocore.config import Config

from backend.app.database import Store


def validate_local(endpoint, table):
    parsed = urlsplit(endpoint)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or not parsed.port or parsed.username is not None or parsed.path not in {"", "/"}
            or parsed.query or parsed.fragment or not re.fullmatch(r"warmroute-demo-[a-z0-9-]+", table)):
        raise ValueError("Use a loopback endpoint and a warmroute-demo- table")
    host = "[::1]" if parsed.hostname == "::1" else "127.0.0.1"
    return f"http://{host}:{parsed.port}"


def local_store(endpoint, table):
    endpoint = validate_local(endpoint, table)
    client = boto3.session.Session().client(
        "dynamodb", region_name="us-east-1", endpoint_url=endpoint,
        aws_access_key_id="local", aws_secret_access_key="local",
        config=Config(proxies={}, connect_timeout=1, read_timeout=5, retries={"total_max_attempts": 1}),
    )
    return Store(client, table)


def setup(store):
    client, table = store.client, store.table
    validate_local(client.meta.endpoint_url, table)
    schema = [{"AttributeName": "pk", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}]
    try:
        client.create_table(TableName=table, BillingMode="PAY_PER_REQUEST", KeySchema=schema,
                            AttributeDefinitions=[{"AttributeName": name, "AttributeType": "S"}
                                                  for name in ("pk", "sk")])
    except client.exceptions.ResourceInUseException:
        if client.describe_table(TableName=table)["Table"]["KeySchema"] != schema:
            raise ValueError("Local table key schema differs") from None
    ttl = client.describe_time_to_live(TableName=table)["TimeToLiveDescription"]
    if ttl["TimeToLiveStatus"] == "DISABLED":
        client.update_time_to_live(TableName=table, TimeToLiveSpecification={
            "Enabled": True, "AttributeName": "expiresAt"})
    elif ttl.get("AttributeName") != "expiresAt":
        raise ValueError("Unexpected TTL attribute")


def arguments():
    parser = argparse.ArgumentParser()
    parser.add_argument("--environment", choices=["local"], default="local")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8000")
    parser.add_argument("--table", default="warmroute-demo-local")
    return parser.parse_args()


if __name__ == "__main__":
    args = arguments()
    setup(local_store(args.endpoint, args.table))
    print("Local demo table ready")
