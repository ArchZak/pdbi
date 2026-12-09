"""Per-owner rolling quotas, durable submission receipts, and query history."""
import json
import math
import os
import random
import time

import boto3
from botocore.exceptions import ClientError
from notifications import owner_key


class Limited(Exception):
    def __init__(self, seconds):
        self.seconds = max(1, math.ceil(seconds))


class KeyConflict(Exception):
    pass


LIMITS = {"queries": 3, "reads": 60, "writes": 10, "polls": 180, "wizard": 6}


class Accounts:
    def __init__(self, owner):
        self.db = boto3.client("dynamodb")
        self.table = os.environ["ACCOUNT_TABLE"]
        self.owner = owner_key(owner)

    def key(self, sort):
        return {"owner": {"S": self.owner}, "sk": {"S": sort}}

    def get(self, sort):
        return self.db.get_item(TableName=self.table, Key=self.key(sort), ConsistentRead=True).get("Item", {})

    def reserve(self, group, run=None, query=None):
        limit = int(os.environ.get("LIMIT_" + group.upper(), LIMITS[group]))
        for retry in range(12):
            old = self.get("quota#" + group)
            now = time.time_ns() // 1_000_000
            times = [t for t in json.loads(old.get("times", {"S": "[]"})["S"]) if t > now - 60000]
            if run:
                receipt = self.get("run#" + run)
                if receipt:
                    if json.loads(receipt["query"]["S"]) != query:
                        raise KeyConflict
                    return
            if len(times) >= limit:
                raise Limited((min(times) + 60000 - now) / 1000)
            revision = int(old.get("revision", {"N": "0"})["N"])
            item = dict(self.key("quota#" + group), times={"S": json.dumps(times + [now])},
                        revision={"N": str(revision + 1)})
            put = {"TableName": self.table, "Item": item, "ConditionExpression": "attribute_not_exists(sk)"}
            if old:
                put.update(ConditionExpression="revision = :old", ExpressionAttributeValues={":old": {"N": str(revision)}})
            operations = [{"Put": put}]
            if run:
                history = f"history#{now:015d}#{run}"
                fields = {"query": {"S": json.dumps(query)}, "created": {"N": str(now)}, "run_id": {"S": run}}
                for sort in ("run#" + run, history):
                    operations.append({"Put": {"TableName": self.table, "ConditionExpression": "attribute_not_exists(sk)",
                        "Item": dict(self.key(sort), **fields, history={"S": history})}})
            try:
                self.db.transact_write_items(TransactItems=operations)
                return
            except ClientError as exc:
                if exc.response["Error"]["Code"] not in ("TransactionCanceledException", "TransactionConflictException") or retry == 11:
                    raise
                time.sleep(random.uniform(0.003, min(0.15, 0.008 * (retry + 1))))

    def history(self, cursor):
        args = {"TableName": self.table, "KeyConditionExpression": "#o = :o AND begins_with(sk, :h)",
                "ExpressionAttributeNames": {"#o": "owner"},
                "ExpressionAttributeValues": {":o": {"S": self.owner}, ":h": {"S": "history#"}},
                "ScanIndexForward": False, "ConsistentRead": True, "Limit": 15}
        if cursor:
            args["ExclusiveStartKey"] = self.key(cursor)
        page = self.db.query(**args)
        return ([{"run_id": i["run_id"]["S"], "query": json.loads(i["query"]["S"]),
                  "submitted_ms": int(i["created"]["N"])} for i in page["Items"]],
                page.get("LastEvaluatedKey", {}).get("sk", {}).get("S"))

    def hide(self, run):
        receipt = self.get("run#" + run)
        if not receipt:
            return False
        self.db.delete_item(TableName=self.table, Key=self.key(receipt["history"]["S"]))
        return True

    def erase(self):
        args = {"TableName": self.table, "KeyConditionExpression": "#o = :o",
                "ExpressionAttributeNames": {"#o": "owner"}, "ExpressionAttributeValues": {":o": {"S": self.owner}},
                "ProjectionExpression": "#o, sk", "ConsistentRead": True}
        removed = 0
        while True:
            page = self.db.query(**args)
            for start in range(0, len(page["Items"]), 25):
                requests = [{"DeleteRequest": {"Key": key}} for key in page["Items"][start:start + 25]]
                for retry in range(8):
                    left = self.db.batch_write_item(RequestItems={self.table: requests}).get("UnprocessedItems", {})
                    requests = left.get(self.table, [])
                    if not requests:
                        break
                    time.sleep(random.uniform(0.01, min(1.0, 0.05 * 2 ** retry)))
                else:
                    raise RuntimeError("DynamoDB left account items unprocessed")
            removed += len(page["Items"])
            if "LastEvaluatedKey" not in page:
                return removed
            args["ExclusiveStartKey"] = page["LastEvaluatedKey"]


def delete_login(claims):
    host, _, pool = claims["iss"].removeprefix("https://").partition("/")
    cognito = boto3.client("cognito-idp", region_name=host.split(".")[1])
    try:
        cognito.admin_delete_user(UserPoolId=pool, Username=claims.get("username") or claims["sub"])
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "UserNotFoundException":
            raise


def create_local_table():
    boto3.client("dynamodb").create_table(TableName=os.environ["ACCOUNT_TABLE"],
        AttributeDefinitions=[{"AttributeName": k, "AttributeType": "S"} for k in ("owner", "sk")],
        KeySchema=[{"AttributeName": "owner", "KeyType": "HASH"}, {"AttributeName": "sk", "KeyType": "RANGE"}],
        BillingMode="PAY_PER_REQUEST")
