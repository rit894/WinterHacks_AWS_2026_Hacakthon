"""Strong reads and conditional writes for WarmRoute's single table."""

import hashlib
import json
import os
import random
import time
from datetime import datetime, timezone
from decimal import Decimal
from functools import cache
from uuid import uuid4

import boto3
from boto3.dynamodb.types import TypeDeserializer, TypeSerializer
from botocore.exceptions import BotoCoreError, ClientError


RETENTION = 7 * 86400
MAX_RECORD = 32 * 1024
DIRECTORY = "BOARD#DEMO"
EVENT_OWNER = {
    "donate": "BUNDLE", "create_request": "REQUEST", "change_need": "REQUEST",
    "claim": "ASSIGNMENT", "pickup": "ASSIGNMENT", "cancel": "ASSIGNMENT",
    "reallocate": "ASSIGNMENT", "receive": "ASSIGNMENT",
}


class Missing(Exception):
    pass


class Capacity(ValueError):
    pass


class Conflict(Exception):
    status = 409
    message = "State changed. Refresh and review the current version."


class Shortage(Conflict):
    def __init__(self, amount):
        self.amount = amount


class Unavailable(Exception):
    status = 503
    message = "Storage temporarily unavailable. Retry with the same key."


def utc(epoch=None):
    return datetime.fromtimestamp(time.time() if epoch is None else epoch, timezone.utc).isoformat()


def key(pk, sk="META"):
    return {"pk": pk, "sk": sk}


def record(pk, kind, sk="META", **fields):
    now = utc()
    return {**key(pk, sk), "entityType": kind, "version": 1,
            "createdAt": now, "updatedAt": now, **fields}


def commitment(request_id, assignment_id, quantity):
    return record(f"REQUEST#{request_id}", "ACTIVE", f"ACTIVE#{assignment_id}",
                  assignmentId=assignment_id, requestId=request_id, quantity=quantity)


def receipt(assignment_id, request_id, bundle_id, shelter_id, actor, item, quantity):
    receipt_id = str(uuid4())
    return record(f"ASSIGNMENT#{assignment_id}", "RECEIPT", f"RECEIPT#{receipt_id}",
                  id=receipt_id, assignmentId=assignment_id, requestId=request_id,
                  bundleId=bundle_id, shelterId=shelter_id, receivedBy=actor,
                  item=item, quantity=quantity, receivedAt=utc())


def event(actor, action, ids, quantities, before, after):
    owner = EVENT_OWNER[action]
    entity_id = ids[owner.lower() + "Id"]
    event_id, timestamp = str(uuid4()), utc()
    return record(f"EVENT#{owner}#{entity_id}", "EVENT", f"{timestamp}#{event_id}",
                  eventId=event_id, actorSub=actor, action=action, entityIds=ids,
                  quantities=quantities, beforeVersions=before, afterVersions=after,
                  occurredAt=timestamp)


def digest(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


def encode(item):
    serializer = TypeSerializer()
    return {name: serializer.serialize(value) for name, value in item.items()}


class Decoder(TypeDeserializer):
    def _deserialize_n(self, value):
        number = Decimal(value)
        return int(number) if number == number.to_integral_value() else number


def decode(item):
    decoder = Decoder()
    return {name: decoder.deserialize(value) for name, value in item.items()}


def board_keys(directory):
    keys = [f"{kind}#{identifier}" for kind, field in
            (("PLACE", "placeIds"), ("BUNDLE", "bundleIds"), ("REQUEST", "requestIds"))
            for identifier in directory[field]]
    # Reserve space for one active assignment per bundle without a shared write.
    if len(keys) + len(directory["bundleIds"]) > 80 or len(set(keys)) != len(keys):
        raise Capacity("Board capacity or uniqueness violation")
    return keys


def put(item, previous=None):
    """Full-item replacement makes the post-write size check deterministic."""
    if item["pk"] == DIRECTORY:
        board_keys(item)
    if item["entityType"] == "ASSIGNMENT" and len(item["stops"]) > 30:
        raise ValueError("Too many destinations")
    if item["entityType"] in {"BUNDLE", "ASSIGNMENT", "ACTIVE", "RECEIPT"}:
        if type(item["quantity"]) is not int or item["quantity"] <= 0:
            raise ValueError("Invalid integer quantity")
    if previous is None:
        if item["version"] != 1:
            raise ValueError("New records start at version one")
        condition = {"ConditionExpression": "attribute_not_exists(pk)"}
    else:
        if previous["entityType"] in {"RECEIPT", "EVENT", "IDEMP"}:
            raise ValueError("Immutable record")
        if any(previous[field] != item[field] for field in ("pk", "sk", "entityType", "createdAt")):
            raise ValueError("Record identity changed")
        if item["version"] != previous["version"] + 1:
            raise ValueError("Expected one version increment")
        condition = version_condition(previous)
    return {"Put": {"Item": encode(item), **condition}}


def version_condition(item):
    return {"ConditionExpression": "#v = :v", "ExpressionAttributeNames": {"#v": "version"},
            "ExpressionAttributeValues": encode({":v": item["version"]})}


def guard(item):
    return {"ConditionCheck": {"Key": encode(key(item["pk"], item["sk"])),
                               **version_condition(item)}}


def remove_link(link):
    if link["entityType"] != "ACTIVE" or not link["sk"].startswith("ACTIVE#"):
        raise ValueError("Only active commitments may be removed")
    return {"Delete": guard(link)["ConditionCheck"]}


def checked_actions(table, actions):
    if not 1 <= len(actions) <= 100:
        raise ValueError("Transaction action limit")
    seen = set()
    affected = {"REQUEST": set(), "ASSIGNMENT": set()}
    result = []
    for action in actions:
        (operation, args), = action.items()
        if operation not in {"Put", "Delete", "ConditionCheck"}:
            raise ValueError("Unsupported transaction operation")
        data = args["Item"] if operation == "Put" else args["Key"]
        pk, sk = data["pk"]["S"], data["sk"]["S"]
        if (pk, sk) in seen:
            raise ValueError("Duplicate transaction key")
        seen.add((pk, sk))
        kind = pk.partition("#")[0]
        if kind in affected:
            affected[kind].add(pk)
        if len(json.dumps(data, separators=(",", ":")).encode()) > MAX_RECORD:
            raise ValueError("Record exceeds 32 KiB")
        result.append({operation: {"TableName": table, **args}})
    if any(len(keys) > 30 for keys in affected.values()):
        raise ValueError("Too many affected records")
    if len(json.dumps(result).encode()) > 4 * 1024 * 1024:
        raise ValueError("Transaction exceeds 4 MiB")
    return result


def classify(error):
    code = error.response["Error"]["Code"]
    if code == "TransactionConflictException":
        return "retry"
    reasons = {r.get("Code") for r in error.response.get("CancellationReasons", [])}
    reasons -= {None, "None"}
    if code == "TransactionCanceledException":
        if reasons == {"TransactionConflict"}:
            return "retry"
        if "ConditionalCheckFailed" in reasons and reasons <= {"ConditionalCheckFailed", "TransactionConflict"}:
            return "conflict"
    return "failure"


class Store:
    def __init__(self, client, table):
        self.client = client
        self.table = table

    def get(self, pk, sk="META"):
        try:
            response = self.client.get_item(TableName=self.table, Key=encode(key(pk, sk)),
                                            ConsistentRead=True)
        except (ClientError, BotoCoreError):
            raise Unavailable(Unavailable.message) from None
        return decode(response["Item"]) if "Item" in response else None

    def required(self, pk, sk="META"):
        row = self.get(pk, sk)
        if row is None:
            raise Missing
        return row

    def query(self, pk, prefix=""):
        args = dict(TableName=self.table, ConsistentRead=True,
                    KeyConditionExpression="pk = :pk",
                    ExpressionAttributeValues=encode({":pk": pk}))
        if prefix:
            args["KeyConditionExpression"] += " AND begins_with(sk, :prefix)"
            args["ExpressionAttributeValues"].update(encode({":prefix": prefix}))
        while True:
            try:
                page = self.client.query(**args)
            except (ClientError, BotoCoreError):
                raise Unavailable(Unavailable.message) from None
            yield from map(decode, page["Items"])
            if "LastEvaluatedKey" not in page:
                return
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]

    def read_many(self, keys):
        """One serializable read. Preserve missing keys for conditional inserts."""
        if not keys:
            return {}
        if len(keys) > 100 or len(set(keys)) != len(keys):
            raise Capacity
        reads = [{"Get": {"TableName": self.table, "Key": encode(key(pk, sk))}}
                 for pk, sk in keys]
        for attempt in range(4):
            try:
                rows = self.client.transact_get_items(TransactItems=reads)["Responses"]
                return {k: decode(row["Item"]) if "Item" in row else None
                        for k, row in zip(keys, rows, strict=True)}
            except ClientError as error:
                if classify(error) != "retry" or attempt == 3:
                    raise Unavailable(Unavailable.message) from None
                time.sleep(random.uniform(0.01, 0.03) * 2**attempt)
            except BotoCoreError:
                raise Unavailable(Unavailable.message) from None

    def board_snapshot(self, subject):
        for _ in range(4):
            directory = self.get(DIRECTORY)
            if not directory:
                raise Unavailable(Unavailable.message)
            keys = board_keys(directory)
            bundles = list(self.read_many([("BUNDLE#" + bid, "META")
                                           for bid in directory["bundleIds"]]).values())
            if not all(bundles):
                raise Unavailable(Unavailable.message)
            keys += [f"ASSIGNMENT#{b['activeAssignmentId']}" for b in bundles
                     if b.get("activeAssignmentId")]
            keys += [DIRECTORY, f"USER#{subject}"]
            reads = [{"Get": {"TableName": self.table, "Key": encode(key(pk))}} for pk in keys]
            try:
                rows = self.client.transact_get_items(TransactItems=reads)["Responses"]
            except ClientError as error:
                if classify(error) == "retry":
                    time.sleep(random.uniform(0.01, 0.05))
                    continue
                raise Unavailable(Unavailable.message) from None
            except BotoCoreError:
                raise Unavailable(Unavailable.message) from None
            snapshot = {pk: decode(row["Item"]) for pk, row in zip(keys, rows) if "Item" in row}
            if len(snapshot) == len(keys) and snapshot[DIRECTORY]["version"] == directory["version"]:
                if all(snapshot[b["pk"]].get("activeAssignmentId") == b.get("activeAssignmentId")
                       for b in bundles):
                    return snapshot
        raise Unavailable(Unavailable.message)

    def transact(self, actions):
        items = checked_actions(self.table, actions)
        token = str(uuid4())
        for attempt in range(4):
            try:
                self.client.transact_write_items(TransactItems=items, ClientRequestToken=token)
                return
            except ClientError as error:
                reason = classify(error)
                if reason == "conflict":
                    raise Conflict(Conflict.message) from None
                if reason != "retry" or attempt == 3:
                    raise Unavailable(Unavailable.message) from None
                time.sleep(random.uniform(0.01, 0.03) * 2**attempt)
            except BotoCoreError:
                raise Unavailable(Unavailable.message) from None

    def execute_once(self, context, action, resource, retry_key, payload, prepare, clock=time.time):
        """Verify identity before replay. Defer transition guards to prepare."""
        if __package__:
            from .auth import Forbidden, verified_user
        else:
            from auth import Forbidden, verified_user
        user = verified_user(context, action, self.get)
        actor = user["sub"]
        if user["pk"] != f"USER#{actor}" or not retry_key:
            raise ValueError("Invalid operation scope")
        pk = f"IDEMP#{actor}#{action}"
        sk = digest([resource, retry_key])
        payload_hash = digest(payload)

        def replay():
            stored = self.get(pk, sk)
            if stored and stored["expiresAt"] > int(clock()):
                if stored["payloadHash"] != payload_hash:
                    raise Conflict("Idempotency key reused with different input")
                if action == "receive" and not set(stored["shelterScope"]) <= set(user["shelterIds"]):
                    raise Forbidden
                return stored["responseStatus"], stored["responseBody"]

        saved = replay()
        if saved:
            return saved
        try:
            actions, body = prepare(user)
            now = int(clock())
            entry = record(pk, "IDEMP", sk, actorSub=actor, action=action,
                           resourceId=resource, keyHash=digest(retry_key), payloadHash=payload_hash,
                           responseStatus=200, responseBody=body, createdAt=utc(now),
                           expiresAt=now + RETENTION)
            if action == "receive":
                entry["shelterScope"] = user["shelterIds"]
            write = put(entry)
            write["Put"].update(ConditionExpression="attribute_not_exists(pk) OR expiresAt <= :now",
                                ExpressionAttributeValues=encode({":now": now}))
            self.transact([guard(user), *actions, write])
            return 200, body
        except (Conflict, Unavailable):
            saved = replay()
            if saved:
                return saved
            raise


@cache
def default_store():
    return Store(boto3.client("dynamodb"), os.environ["WARMROUTE_TABLE_NAME"])


def read_record(pk):
    return default_store().get(pk)
