"""Local development host for the query API and fixture-backed workers."""
import argparse
import json
import logging
import os
from http.cookies import SimpleCookie
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import boto3
from moto import mock_aws

import bedrock_wizard
import cloud_exports
import query_api
from accounts import create_local_table
from web_app import ASSETS, dispatch, wizard_provider
from cloud_ingest import Ingestion
from pipeline import matches, normalize
import notifications

BACKEND = Path(__file__).resolve().parent

def log_email(publish):
    def wrapper(run, state, event):
        publish(run, state, event)
        subject, body = notifications.message(run, state, event)
        print(f"\n--- email to {state['owner']['subject']}@example.test (if subscribed): {subject}\n{body}\n---", flush=True)
    return wrapper


class FixtureIngestion(Ingestion):
    def fetch_page(self, run, source, progress, query):
        pages = json.loads((BACKEND / "fixtures" / f"{source}.json").read_text())
        index = int(progress["cursor"] or 0)
        rows = []
        for record in pages[index]:
            seq = normalize(record["sequence"])
            if record["organism"] == query["organism"] and matches(query, seq, record.get("names", [])):
                rows.append(dict(record, source=source, sequence=seq))
        cursor = str(index + 1) if index + 1 < len(pages) else None
        return rows, cursor, "fixture"


class LocalServer(ThreadingHTTPServer):
    def setup_workers(self, provider):
        self.provider = provider
        self.lock = threading.Lock()
        sqs = boto3.client("sqs")
        bucket = "pdbi-local-results"
        queue = sqs.create_queue(QueueName="ingest")["QueueUrl"]
        csv = sqs.create_queue(QueueName="exports")["QueueUrl"]
        os.environ.update(RESULT_BUCKET=bucket, INGEST_QUEUE_URL=queue, CSV_QUEUE_URL=csv,
                          CSV_DLQ_ARN="local-csv-dlq", ACCOUNT_TABLE="pdbi-local-accounts")
        create_local_table()
        topic = boto3.client("sns").create_topic(Name="pdbi-local-runs")["TopicArn"]
        os.environ[notifications.TOPIC] = topic
        query_api.email_lookup = lambda claims: f"{claims['sub']}@example.test"
        query_api.remove_login = lambda claims: None
        notifications.publish = log_email(notifications.publish)
        self.worker = FixtureIngestion(bucket, queue)
        self.worker.s3.create_bucket(Bucket=bucket)
        self.queues = [(queue, "local-ingest-dlq"), (csv, "local-csv-dlq")]

    def service_actions(self):
        with self.lock:
            for queue, dead in self.queues:
                messages = self.worker.sqs.receive_message(QueueUrl=queue, VisibilityTimeout=1,
                    AttributeNames=["ApproximateReceiveCount"]).get("Messages", [])
                for msg in messages:
                    payload = json.loads(msg["Body"])
                    try:
                        if queue == self.worker.queue:
                            self.worker.step(payload)
                        else:
                            cloud_exports.materialize_csv(self.worker.s3, self.worker.bucket, payload["run_id"])
                    except Exception:
                        logging.exception("Local worker failed")
                        if int(msg["Attributes"]["ApproximateReceiveCount"]) < 5:
                            continue
                        query_api.record_dead_letter(self.worker, dict(body=msg["Body"], eventSourceARN=dead))
                    self.worker.sqs.delete_message(QueueUrl=queue, ReceiptHandle=msg["ReceiptHandle"])


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, data, kind="application/json", filename=None, headers=None):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.dispatch()

    def do_DELETE(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def dispatch(self):
        port = self.server.server_port
        hosts = {f"localhost:{port}", f"127.0.0.1:{port}"}
        if self.headers.get("Host") not in hosts or self.headers.get("Origin") not in (
                None, *(f"http://{host}" for host in hosts)):
            return self.reply(403, {"error": "Use the local server origin"})
        url = urlsplit(self.path)
        if self.command == "GET" and url.path in ASSETS:
            name, kind = ASSETS[url.path]
            return self.reply(200, (BACKEND.parent / "frontend" / name).read_bytes(), kind + "; charset=utf-8")
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 <= size <= 65536:
                return self.reply(413, {"error": "Request body is too large"})
            body = self.rfile.read(size).decode()
            if self.command == "GET" and url.path == "/session-config":
                return self.reply(200, {"mode": "local"})
            if self.command == "POST" and url.path == "/local/session":
                user = json.loads(body).get("user")
                if user not in ("alice", "bob", ""):
                    return self.reply(400, {"error": "Choose a local test account"})
                cookie = f"pdbi_local={user}; Path=/; SameSite=Strict; HttpOnly"
                return self.reply(200, {"signed_in": bool(user)}, headers={"Set-Cookie": cookie})
            with self.server.lock:
                self.query(url, body)
        except (ValueError, UnicodeError):
            self.reply(400, {"error": "Invalid request"})
        except Exception:
            logging.exception("Local request failed")
            self.reply(500, {"error": "Local request failed. See the server log."})

    def query(self, url, body):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        user = cookie["pdbi_local"].value if "pdbi_local" in cookie else ""
        claims = {"iss": "local", "sub": user} if user in ("alice", "bob") else {}
        stream = self.command == "GET" and url.path.endswith("/file")
        path = url.path[:-5] + "/download" if stream else url.path
        params = dict(parse_qsl(url.query))
        response = dispatch(self.command, path, body, params, dict(self.headers), claims, self.server.provider)
        result = json.loads(response["body"])
        if result.get("status") == "ready":
            run = path.split("/")[3]
            fmt = params["format"]
            snapshot = result.get("snapshot")
            if stream:
                worker = self.server.worker
                name = f"partial/{snapshot}.parquet" if snapshot else f"result.{fmt}"
                filename = f"{run}-partial-{snapshot}.parquet" if snapshot else f"{run}.{fmt}"
                obj = worker.s3.get_object(**worker.object(run, name))
                return self.reply(200, obj["Body"].read(), obj["ContentType"], filename)
            result["url"] = f"/api/query/{run}/file?format={fmt}"
            if snapshot:
                result["url"] += f"&snapshot={snapshot}"
            result.pop("expires_in_seconds", None)
        self.reply(response["statusCode"], result, headers={k:v for k,v in response["headers"].items() if k.lower() == "retry-after"})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--open", action="store_true")
    parser.add_argument("--bedrock", action="store_true", help="Use the real model with local fixture searches")
    args = parser.parse_args()
    provider = wizard_provider(os.environ.get("PDBI_WIZARD_PROVIDER", "wizard_provider:draft_query"))
    if args.bedrock:
        provider = bedrock_wizard.draft
    live_model = provider is bedrock_wizard.draft
    if live_model:
        bedrock_wizard.client()  # Bind the real login before Moto installs fixture credentials.
    os.environ.update(AWS_DEFAULT_REGION="us-east-1", AWS_ACCESS_KEY_ID="testing",
                      AWS_SECRET_ACCESS_KEY="testing", AWS_EC2_METADATA_DISABLED="true")
    passthrough = {"services": ["bedrockruntime"] if live_model else []}
    with mock_aws(config={"core": {"passthrough": passthrough}}), LocalServer(("127.0.0.1", args.port), Handler) as server:
        server.setup_workers(provider)
        url = f"http://127.0.0.1:{server.server_port}"
        os.environ["APP_URL"] = url
        print(f"pdbi local workspace: {url}", flush=True)
        if args.open:
            webbrowser.open(url)
        try:
            server.serve_forever(poll_interval=0.25)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
