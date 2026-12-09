import os
import unittest
from unittest.mock import patch

import boto3
from moto import mock_aws

from accounts import Accounts, create_local_table, delete_login


@mock_aws
class AccountDeletion(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, ACCOUNT_TABLE="accounts", AWS_DEFAULT_REGION="us-east-1")
        env.start()
        self.addCleanup(env.stop)
        create_local_table()

    def test_erase_pages_through_every_owner_item(self):
        alice = Accounts({"issuer": "test", "subject": "alice"})
        bob = Accounts({"issuer": "test", "subject": "bob"})
        for owner in (alice, bob):
            for i in range(60):
                owner.db.put_item(TableName=owner.table, Item=owner.key(f"history#{i:015d}#run"))
        original = alice.db.query
        with patch.object(alice.db, "query", side_effect=lambda **kw: original(**kw, Limit=20)) as query:
            self.assertEqual(alice.erase(), 60)  # Small pages force the LastEvaluatedKey loop.
            self.assertGreaterEqual(query.call_count, 3)
        def count(owner):
            return owner.db.query(TableName=owner.table, KeyConditionExpression="#o = :o", Select="COUNT",
                                  ExpressionAttributeNames={"#o": "owner"},
                                  ExpressionAttributeValues={":o": {"S": owner.owner}})["Count"]
        self.assertEqual((count(alice), count(bob)), (0, 60))
        self.assertEqual(alice.erase(), 0)

    def test_delete_login_removes_the_cognito_user_and_tolerates_retries(self):
        cognito = boto3.client("cognito-idp")
        pool = cognito.create_user_pool(PoolName="researchers")["UserPool"]["Id"]
        user = cognito.admin_create_user(UserPoolId=pool, Username="alice-user")["User"]
        sub = {a["Name"]: a["Value"] for a in user["Attributes"]}["sub"]
        claims = {"iss": f"https://cognito-idp.us-east-1.amazonaws.com/{pool}", "sub": sub, "username": "alice-user"}
        delete_login(claims)
        self.assertEqual(cognito.list_users(UserPoolId=pool)["Users"], [])
        delete_login(claims)