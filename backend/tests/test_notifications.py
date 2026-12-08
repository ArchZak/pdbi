import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import boto3
from moto import mock_aws

from accounts import create_local_table
from cloud_ingest import Ingestion
import live_sources
import notifications
import query_api
from query_api import entrypoint


@mock_aws
class RunNotifications(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, AWS_DEFAULT_REGION="us-east-1")
        env.start()
        self.addCleanup(env.stop)
        sqs = boto3.client("sqs")
        ingest = sqs.create_queue(QueueName="ingest")["QueueUrl"]
        csv = sqs.create_queue(QueueName="csv")["QueueUrl"]
        self.sns = boto3.client("sns")
        self.topic = self.sns.create_topic(Name="runs")["TopicArn"]
        env = patch.dict(os.environ, ACCOUNT_TABLE="accounts", RESULT_BUCKET="result-bucket", INGEST_QUEUE_URL=ingest,
                         CSV_QUEUE_URL=csv, CSV_DLQ_ARN="csv-dlq", NOTIFY_TOPIC_ARN=self.topic,
                         APP_URL="https://pdbi.example.test")
        env.start()
        self.addCleanup(env.stop)
        create_local_table()
        self.worker = Ingestion("result-bucket", ingest)
        self.worker.s3.create_bucket(Bucket=self.worker.bucket)
        lookup = patch.object(query_api, "email_lookup", lambda claims: f"{claims['sub']}@example.test")
        lookup.start()
        self.addCleanup(lookup.stop)

    def call(self, route, *, criteria=None, user="alice", run=None):
        event = dict(routeKey=route, requestContext={"authorizer": {"jwt": {"claims": {"sub": user, "iss": "issuer"}}}},
                     headers={"Idempotency-Key": str(uuid4())}, body=json.dumps(criteria),
                     pathParameters={"run_id": run}, queryStringParameters={})
        response = entrypoint(event, None)
        return response["statusCode"], json.loads(response["body"])

    def inbox(self, user):
        """Subscribe a queue with the same filter policy an email subscription would get."""
        queue = boto3.client("sqs").create_queue(QueueName=f"inbox-{user}")["QueueUrl"]
        arn = boto3.client("sqs").get_queue_attributes(QueueUrl=queue, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
        owner = notifications.owner_key({"issuer": "issuer", "subject": user})
        self.sns.subscribe(TopicArn=self.topic, Protocol="sqs", Endpoint=arn, ReturnSubscriptionArn=True,
                           Attributes={"FilterPolicy": json.dumps({"owner": [owner]}), "RawMessageDelivery": "true"})
        return queue

    def received(self, queue):
        msgs = boto3.client("sqs").receive_message(QueueUrl=queue, MaxNumberOfMessages=10).get("Messages", [])
        return [m["Body"] for m in msgs]

    def drain(self):
        for _ in range(30):
            msgs = self.worker.sqs.receive_message(QueueUrl=self.worker.queue).get("Messages", [])
            if not msgs:
                return
            self.worker.step(json.loads(msgs[0]["Body"]))
            self.worker.sqs.delete_message(QueueUrl=self.worker.queue, ReceiptHandle=msgs[0]["ReceiptHandle"])
        self.fail("Unexpected continuation loop")

    def submit(self, user="alice"):
        code, body = self.call("POST /api/query", criteria={"organism": 9606, "motif": "ACD"}, user=user)
        self.assertEqual(code, 202)
        return body["run_id"]

    def test_subscription_lifecycle(self):
        route = "/api/notifications"
        self.assertEqual(self.call("GET " + route), (200, {"available": True, "status": "off"}))
        on = {"available": True, "status": "on", "email": "alice@example.test"}
        self.assertEqual(self.call("POST " + route), (200, on))
        self.assertEqual(self.call("POST " + route), (200, on))  # Repeat clicks reuse the subscription.
        self.assertEqual(self.call("GET " + route, user="bob")[1]["status"], "off")
        subs = self.sns.list_subscriptions_by_topic(TopicArn=self.topic)["Subscriptions"]
        self.assertEqual([s["Endpoint"] for s in subs], ["alice@example.test"])
        policy = self.sns.get_subscription_attributes(SubscriptionArn=subs[0]["SubscriptionArn"])["Attributes"]["FilterPolicy"]
        self.assertEqual(json.loads(policy), {"owner": ['["issuer","alice"]']})
        self.sns.unsubscribe(SubscriptionArn=subs[0]["SubscriptionArn"])  # Email unsubscribe link.
        self.assertEqual(self.call("GET " + route)[1]["status"], "off")
        self.call("POST " + route)
        self.assertEqual(self.call("DELETE " + route), (200, {"available": True, "status": "off"}))
        self.assertEqual(self.sns.list_subscriptions_by_topic(TopicArn=self.topic)["Subscriptions"], [])

    def test_unverified_email_and_unconfigured_topic_are_rejected(self):
        with patch.object(query_api, "email_lookup", lambda claims: None):
            self.assertEqual(self.call("POST /api/notifications")[0], 409)
        with patch.dict(os.environ, NOTIFY_TOPIC_ARN=""):
            self.assertEqual(self.call("GET /api/notifications")[1], {"available": False, "status": "off"})
            self.assertEqual(self.call("POST /api/notifications")[0], 409)

    def test_completion_emails_only_the_owner_once(self):
        alice, bob = self.inbox("alice"), self.inbox("bob")
        run = self.submit()
        rows = [dict(source="uniprot", id="A", sequence="MACD", organism=9606)]
        with patch("live_sources.uniprot_page", return_value=(rows, None, "v1")), \
             patch("live_sources.pdb_ids", return_value=[]):
            self.drain()
        mail = self.received(alice)
        self.assertEqual(len(mail), 1)
        self.assertIn("finished", mail[0])
        self.assertIn(f"https://pdbi.example.test/?run={run}", mail[0])
        self.assertEqual(self.received(bob), [])
        self.worker.step(dict(run_id=run, source="finalize", attempt=1, page=0))  # Duplicate delivery.
        self.assertEqual(self.received(alice), [])

    def test_failed_publish_is_retried_by_redelivery(self):
        alice = self.inbox("alice")
        run = self.submit()
        real = notifications.publish
        with patch("live_sources.uniprot_page", return_value=([], None, "v1")), \
             patch("live_sources.pdb_ids", return_value=[]), \
             patch("notifications.publish", side_effect=RuntimeError("SNS down")):
            for _ in range(10):
                msgs = self.worker.sqs.receive_message(QueueUrl=self.worker.queue).get("Messages", [])
                body = json.loads(msgs[0]["Body"])
                try:
                    self.worker.step(body)
                except RuntimeError:
                    break  # The message stays on the queue and SQS redelivers it.
                self.worker.sqs.delete_message(QueueUrl=self.worker.queue, ReceiptHandle=msgs[0]["ReceiptHandle"])
        self.assertTrue(self.worker.read_json(run, "query.json")[0]["complete"])
        self.assertEqual(self.received(alice), [])
        with patch("notifications.publish", wraps=real):
            self.worker.step(body)
        self.assertEqual(len(self.received(alice)), 1)

    def test_each_pause_emails_once_per_resume(self):
        alice = self.inbox("alice")
        run = self.submit()
        with patch("live_sources.uniprot_page", side_effect=live_sources.ExpiredCursor), \
             patch("live_sources.pdb_ids", return_value=[]):
            self.drain()
            self.assertIn("paused", self.received(alice)[0])
            self.call("POST /api/query/{run_id}/resume", run=run)
            self.drain()
        self.assertEqual(len(self.received(alice)), 1)

    def test_dead_letter_pause_emails_owner(self):
        alice = self.inbox("alice")
        run = self.submit()
        record = {"messageId": "dead", "eventSourceARN": "ingest-dlq",
                  "body": json.dumps(dict(run_id=run, source="uniprot", attempt=1, page=0))}
        self.assertEqual(entrypoint({"Records": [record]}, None)["batchItemFailures"], [])
        self.assertEqual(len(self.received(alice)), 1)
        entrypoint({"Records": [record]}, None)  # Redelivered dead letter.
        self.assertEqual(self.received(alice), [])

    def test_runs_without_owner_or_from_before_notifications_stay_silent(self):
        alice = self.inbox("alice")
        run = str(uuid4())
        self.worker.submit(run, 9606, "ACD")  # Trusted CLI run.
        with patch("live_sources.uniprot_page", return_value=([], None, "v1")), \
             patch("live_sources.pdb_ids", return_value=[]):
            self.drain()
        state = self.worker.read_json(run, "query.json")[0]
        self.assertTrue(state["complete"])
        state.update(owner={"issuer": "issuer", "subject": "alice"})  # Owned run saved before this feature.
        self.assertIsNone(notifications.pending(state))
        self.assertEqual(self.received(alice), [])

    def test_cognito_lookup_requires_verified_email(self):
        idp = boto3.client("cognito-idp")
        pool = idp.create_user_pool(PoolName="p", UsernameAttributes=["email"])["UserPool"]["Id"]
        issuer = f"https://cognito-idp.us-east-1.amazonaws.com/{pool}"
        users = {}
        for email, verified in (("v@example.test", "true"), ("u@example.test", "false")):
            user = idp.admin_create_user(UserPoolId=pool, Username=email, UserAttributes=[
                {"Name": "email", "Value": email}, {"Name": "email_verified", "Value": verified}])["User"]
            users[email] = {"iss": issuer, "username": user["Username"],
                            "sub": {a["Name"]: a["Value"] for a in user["Attributes"]}["sub"]}
        self.assertEqual(notifications.verified_email(users["v@example.test"]), "v@example.test")
        self.assertIsNone(notifications.verified_email(users["u@example.test"]))
        self.assertIsNone(notifications.verified_email(dict(users["v@example.test"], sub="someone-else")))