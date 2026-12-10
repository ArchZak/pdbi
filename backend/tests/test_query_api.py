import io
import json
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

import boto3
from moto import mock_aws
import pyarrow.parquet as pq

from accounts import create_local_table
import cloud_exports
from cloud_ingest import Ingestion
from query_api import entrypoint


@mock_aws
class QueryApiTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, AWS_DEFAULT_REGION="us-east-1")
        env.start()
        self.addCleanup(env.stop)
        sqs = boto3.client("sqs")
        ingest = sqs.create_queue(QueueName="ingest")["QueueUrl"]
        csv = sqs.create_queue(QueueName="csv")["QueueUrl"]
        env = patch.dict(os.environ, ACCOUNT_TABLE="accounts", RESULT_BUCKET="result-bucket", INGEST_QUEUE_URL=ingest,
                         CSV_QUEUE_URL=csv, CSV_DLQ_ARN="csv-dlq")
        env.start()
        self.addCleanup(env.stop)
        create_local_table()
        self.worker = Ingestion("result-bucket", ingest)
        self.worker.s3.create_bucket(Bucket=self.worker.bucket)
        self.criteria = {"organism": 9606, "motif": "a cd"}
        self.key = str(uuid4())

    def call(self, route, *, criteria=None, user="alice", run=None, fmt=None, snapshot=None):
        claims = {"sub": user, "iss": "cognito-issuer"} if user else {}
        event = dict(routeKey=route, requestContext={"authorizer": {"jwt": {"claims": claims}}},
                     headers={"Idempotency-Key": self.key}, body=json.dumps(criteria),
                     pathParameters={"run_id": run}, queryStringParameters={"format": fmt, **({"snapshot": snapshot} if snapshot else {})})
        response = entrypoint(event, None)
        return response["statusCode"], json.loads(response["body"])

    def test_end_to_end(self):
        submit = "POST /api/query"
        status = "GET /api/query/{run_id}"
        resume = "POST /api/query/{run_id}/resume"
        request = "POST /api/query/{run_id}/download"
        poll = "GET /api/query/{run_id}/download"
        self.assertEqual(self.call(submit + "/validate", criteria=self.criteria),
                         (200, {"query": {"organism": 9606, "motif": "ACD"}}))
        self.assertEqual(self.worker.s3.list_objects_v2(Bucket=self.worker.bucket)["KeyCount"], 0)
        code, first = self.call(submit, criteria=self.criteria)
        self.assertEqual(code, 202)
        run = first["run_id"]
        self.assertEqual(self.call(submit, criteria=self.criteria), (202, first))
        self.assertEqual(self.call(submit, criteria=dict(self.criteria, organism=1))[0], 409)
        for route in (status, resume, request, poll):
            self.assertEqual(self.call(route, user="bob", run=run, fmt="csv"), (404, {"error": "Unknown run"}))
        record = {"messageId": "dead", "eventSourceARN": "ingest-dlq",
                  "body": json.dumps(dict(run_id=run, source="uniprot", attempt=1, page=0))}
        self.assertEqual(entrypoint({"Records": [record]}, None)["batchItemFailures"], [])
        self.call(submit, criteria=self.criteria)
        self.assertEqual(self.call(status, run=run)[1]["status"], "needs_resume")
        self.assertEqual(self.call(resume, run=run)[1]["status"], "running")
        entrypoint({"Records": [record]}, None)  # Late delivery from before resume.
        self.assertFalse(self.call(status, run=run)[1]["can_resume"])
        rows = [dict(source="uniprot", id="A", sequence="MACD", organism=9606)]
        with patch("live_sources.uniprot_page", return_value=(rows, None, "v1")), \
             patch("live_sources.pdb_ids", return_value=[]):
            for _ in range(20):
                msgs = self.worker.sqs.receive_message(QueueUrl=self.worker.queue).get("Messages", [])
                if not msgs:
                    break
                msg = msgs[0]
                self.worker.step(json.loads(msg["Body"]))
                self.worker.sqs.delete_message(QueueUrl=self.worker.queue, ReceiptHandle=msg["ReceiptHandle"])
        self.assertTrue(self.call(status, run=run)[1]["can_download"])
        self.assertIn("X-Amz-Signature=", self.call(request, run=run, fmt="parquet")[1]["url"])
        self.assertEqual(self.call(request, run=run, fmt="csv"), (202, {"status": "preparing"}))
        self.assertEqual(self.call(poll, run=run, fmt="csv"), (202, {"status": "preparing"}))
        queue = os.environ["CSV_QUEUE_URL"]
        msg = self.worker.sqs.receive_message(QueueUrl=queue)["Messages"][0]
        record = {"messageId": "csv-dead", "eventSourceARN": "csv-dlq", "body": msg["Body"]}
        entrypoint({"Records": [record]}, None)
        self.assertEqual(self.call(poll, run=run, fmt="csv")[1]["status"], "needs_retry")
        self.call(request, run=run, fmt="csv")
        msg = self.worker.sqs.receive_message(QueueUrl=queue)["Messages"][0]
        cloud_exports.handler({"Records": [{"messageId": msg["MessageId"], "body": msg["Body"]}]}, None)
        self.assertEqual(self.call(poll, run=run, fmt="csv")[1]["status"], "ready")
        self.assertEqual(self.call(poll, user="bob", run=run, fmt="csv")[0], 404)
        self.assertNotEqual(run, self.call(submit, user="bob", criteria=self.criteria)[1]["run_id"])

    def test_partial_parquet_uses_only_checkpointed_pages_and_allows_resume(self):
        _, accepted = self.call("POST /api/query", criteria=self.criteria)
        run = accepted["run_id"]
        submit = "POST /api/query/{run_id}/download"
        poll = "GET /api/query/{run_id}/download"
        self.assertEqual(self.call(submit, run=run, fmt="parquet")[0], 409)
        rows = [dict(source="uniprot", id="A", sequence="MACD", organism=9606)]
        next_rows = [dict(source="uniprot", id="B", sequence="ACDE", organism=9606)]
        with patch.object(Ingestion, "fetch_page", side_effect=[(rows, "next", "v1"), (next_rows, None, "v1")]):
            self.worker.step(dict(run_id=run, source="uniprot", attempt=1, page=0))
            state, _ = self.worker.read_json(run, "query.json")
            self.worker.part(run, "uniprot", state["sources"]["uniprot"], state["query"])
        _, stopped = self.call("POST /api/query/{run_id}/stop", run=run)
        self.assertTrue(stopped["can_download_partial"])
        self.assertFalse(stopped["can_download"])
        self.assertEqual(self.call(submit, run=run, fmt="csv")[0], 409)
        self.assertEqual(self.call(submit, run=run, fmt="parquet", user="bob")[0], 404)
        code, queued = self.call(submit, run=run, fmt="parquet")
        self.assertEqual(code, 202)
        self.assertIn("snapshot=1-1-1-0", queued["poll_url"])
        messages = self.worker.sqs.receive_message(QueueUrl=self.worker.queue, MaxNumberOfMessages=10)["Messages"]
        partial = next(m for m in messages if json.loads(m["Body"])["source"] == "partial")
        record = dict(messageId="partial", body=partial["Body"], eventSourceARN="ingest-dlq")
        self.assertEqual(entrypoint({"Records": [record]}, None)["batchItemFailures"], [])
        self.assertEqual(self.call(poll, run=run, fmt="parquet", snapshot="1-1-1-0")[1]["status"], "needs_retry")
        self.assertEqual(self.call(submit, run=run, fmt="parquet")[0], 202)

        _, resumed = self.call("POST /api/query/{run_id}/resume", run=run)
        self.assertEqual(resumed["status"], "running")
        self.worker.step(json.loads(partial["Body"]))
        self.worker.step(json.loads(partial["Body"]))  # Replay reuses the same object.
        code, ready = self.call(poll, run=run, fmt="parquet", snapshot="1-1-1-0")
        self.assertEqual(code, 200)
        self.assertIn("partial", ready["url"])
        self.assertEqual(self.call(poll, run=run, fmt="parquet", snapshot="1-1-1-0", user="bob")[0], 404)
        obj = self.worker.s3.get_object(**self.worker.object(run, "partial/1-1-1-0.parquet"))
        self.assertEqual(pq.ParquetFile(io.BytesIO(obj["Body"].read())).read()["sequence"].to_pylist(), ["MACD"])
        with patch.object(Ingestion, "fetch_page", return_value=([], None, None)):
            self.worker.step(dict(run_id=run, source="uniprot", attempt=1, page=1, generation=1))
            self.worker.step(dict(run_id=run, source="pdb", attempt=1, page=0, generation=1))
            self.worker.step(dict(run_id=run, source="finalize"))
        obj = self.worker.s3.get_object(**self.worker.object(run, "result.parquet"))
        self.assertCountEqual(pq.ParquetFile(io.BytesIO(obj["Body"].read())).read()["sequence"].to_pylist(),
                              ["MACD", "ACDE"])

    def test_invalid_inputs(self):
        route = "POST /api/query/validate"
        self.assertEqual(self.call(route, user=None)[0], 401)
        code, body = self.call(route, criteria={"organism": True, "motif": "*", "owner": "bob"})
        self.assertEqual(code, 400)
        self.assertEqual(set(body["fields"]), {"organism", "motif", "owner"})
        self.key = ""
        self.assertEqual(self.call("POST /api/query", criteria=self.criteria)[0], 400)

    def test_retry_after_partial_submit(self):
        actual_send = Ingestion.send
        def partial_send(worker, run, source, progress):
            if source == "pdb":
                from botocore.exceptions import ClientError
                raise ClientError({"Error": {"Code": "ServiceUnavailable"},
                                   "ResponseMetadata": {"HTTPStatusCode": 503}}, "SendMessage")
            actual_send(worker, run, source, progress)
        with patch.object(Ingestion, "send", partial_send), self.assertLogs(level="ERROR"):
            self.assertEqual(self.call("POST /api/query", criteria=self.criteria)[0], 503)
        code, result = self.call("POST /api/query", criteria=self.criteria)
        self.assertEqual(code, 202)
        state, _ = self.worker.read_json(result["run_id"], "query.json")
        self.assertFalse(state["dispatch_pending"])
        self.assertEqual(self.worker.s3.list_objects_v2(Bucket=self.worker.bucket)["KeyCount"], 1)

    def test_history_is_private_and_quota_replies_are_actionable(self):
        submit = "POST /api/query"
        for _ in range(3):
            self.key = str(uuid4())
            code, accepted = self.call(submit, criteria=self.criteria)
            self.assertEqual(code, 202)
        run = accepted["run_id"]
        self.key = str(uuid4())
        code, body = self.call(submit, criteria=self.criteria)
        self.assertEqual(code, 429)
        self.assertGreater(body["retry_after"], 0)
        self.assertEqual(len(self.call("GET /api/history")[1]["items"]), 3)
        self.assertEqual(self.call("GET /api/history", user="bob")[1]["items"], [])
        self.assertEqual(self.call("DELETE /api/history/{run_id}", user="bob", run=run)[0], 404)
        self.assertEqual(self.call("DELETE /api/history/{run_id}", run=run)[0], 200)
        self.assertEqual(len(self.call("GET /api/history")[1]["items"]), 2)
        self.assertEqual(self.call("GET /api/query/{run_id}", run=run)[0], 200)

    def test_delete_account_removes_only_the_callers_records(self):
        submit = "POST /api/query"
        code, accepted = self.call(submit, criteria=self.criteria)
        self.assertEqual(code, 202)
        self.key = str(uuid4())
        self.assertEqual(self.call(submit, criteria=self.criteria, user="bob")[0], 202)
        with patch("query_api.remove_login") as remove:
            self.assertEqual(self.call("DELETE /api/account"), (200, {"deleted": True, "items_removed": 4}))
            self.assertEqual(remove.call_args.args[0]["sub"], "alice")
            self.assertEqual(self.call("GET /api/history")[1]["items"], [])
            self.assertEqual(len(self.call("GET /api/history", user="bob")[1]["items"]), 1)
            self.assertEqual(self.call("DELETE /api/account")[1]["items_removed"], 2)
        self.assertEqual(self.call("DELETE /api/account", user=None)[0], 401)
