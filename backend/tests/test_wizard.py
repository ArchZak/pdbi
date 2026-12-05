import json
import os
import unittest
from unittest.mock import Mock, patch

from moto import mock_aws

import bedrock_wizard
from accounts import Accounts, create_local_table
from web_app import dispatch


@mock_aws
class Wizard(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, ACCOUNT_TABLE="accounts", AWS_DEFAULT_REGION="us-east-1")
        env.start()
        self.addCleanup(env.stop)
        create_local_table()
        self.provider = Mock(return_value={"organism": 9606, "protein_name": "Hemoglobin"})

    def send(self, data, user="alice"):
        return dispatch("POST", "/api/wizard/draft", json.dumps(data), {}, {},
                        {"iss": "test", "sub": user}, self.provider)

    def test_owner_quota_and_validation(self):
        self.assertEqual(self.send({"text": "hello"}, "")["statusCode"], 401)
        self.assertEqual(self.send({"text": "x", "history": [{}]})["statusCode"], 400)
        self.provider.assert_not_called()
        for _ in range(6):
            self.assertEqual(json.loads(self.send({"text": "hello"})["body"])["protein_name"], "hemoglobin")
        limited = self.send({"text": "hello"})
        self.assertEqual(limited["statusCode"], 429)
        self.assertGreater(int(limited["headers"]["Retry-After"]), 0)
        self.assertEqual(self.provider.call_count, 6)
        owner = Accounts({"issuer": "test", "subject": "alice"})
        self.assertFalse(owner.get("quota#queries"))
        self.assertEqual(owner.history(None)[0], [])
        self.assertEqual(self.send({"text": "hello"}, "bob")["statusCode"], 200)
        self.provider.return_value = {"organism": 9606}
        self.assertEqual(self.send({"text": "hello"}, "bob")["statusCode"], 502)

    def test_clarification_context(self):
        history = [{"text": "Find hemoglobin", "clarification": "Which organism?"}]
        with patch("bedrock_wizard.client") as client:
            client.return_value.converse.return_value = {
                "stopReason": "tool_use", "output": {"message": {"content": [{"toolUse": {
                    "name": "draft", "input": {"organism": 9606, "protein_name": "hemoglobin"}
                }}]}}}
            self.provider = bedrock_wizard.draft
            self.assertEqual(self.send({"text": "Human", "history": history})["statusCode"], 200)
            args = client.return_value.converse.call_args.kwargs
            self.assertEqual([m["content"][0]["text"] for m in args["messages"]],
                             ["Find hemoglobin", "Which organism?", "Human"])
            self.assertEqual(args["inferenceConfig"]["maxTokens"], 384)
