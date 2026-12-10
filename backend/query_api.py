"""API Gateway v2 handler for reviewing, running and downloading a structured query."""
import base64
import json
import logging
import os
import re
from uuid import UUID, NAMESPACE_URL, uuid4, uuid5

from botocore.exceptions import ClientError

from accounts import Accounts, KeyConflict, Limited, delete_login
from cloud_ingest import Ingestion, snapshot_id, status
from pipeline import InvalidQuery, structured_query
import metrics
import notifications

email_lookup = notifications.verified_email
remove_login = delete_login

class ApiError(Exception):
    def __init__(self, code, message, fields=None):
        self.code = code
        self.body = {"error": message}
        if fields:
            self.body["fields"] = fields


def validate(event):
    raw = event.get("body") or ""
    try:
        if event.get("isBase64Encoded"):
            raw = base64.b64decode(raw, validate=True)
        data = json.loads(raw)
    except (ValueError, TypeError):
        raise ApiError(400, "Expected a JSON object")
    if not isinstance(data, dict):
        raise ApiError(400, "Expected a JSON object")
    try:
        return structured_query(data)
    except InvalidQuery as exc:
        raise ApiError(400, "Invalid query", exc.fields) from exc


def summary(run, state):
    sources = {s: {"pages_completed": p["page"], "complete": p["complete"], "paused": p["paused"]}
               for s, p in state["sources"].items()}
    paused = bool(state.get("dispatch_pending") or state.get("finalize_paused") or any(p["paused"] for p in sources.values()))
    label = "running"
    if state["complete"]:
        label = "complete"
    elif state.get("stopped"):
        label = "stopped"
    elif paused:
        label = "needs_resume"
    can_resume = label in ("needs_resume", "stopped")
    return dict(run_id=run, query=state["query"], status=label, sources=sources,
                can_resume=can_resume, can_download=state["complete"],
                can_download_partial=can_resume and any(p["page"] for p in state["sources"].values()))


def csv_request(worker, run, enqueue):
    obj = worker.object(run, "csv-request.json")
    try:
        job, etag = worker.read_json(run, "csv-request.json")
    except ClientError as exc:
        if status(exc) != 404:
            raise
        job, etag = {}, None
    if not enqueue:
        return job.get("state", "not_requested")
    if job.get("state") == "queued":
        return "preparing"
    if job.get("state") != "sending":
        job = dict(state="sending", request_id=str(uuid4()))
        condition = {"IfMatch": etag} if etag else {"IfNoneMatch": "*"}
        etag = worker.s3.put_object(**obj, Body=json.dumps(job), **condition)["ETag"]
    worker.sqs.send_message(QueueUrl=os.environ["CSV_QUEUE_URL"],
                            MessageBody=json.dumps(dict(run_id=run, request_id=job["request_id"])))
    worker.s3.put_object(**obj, Body=json.dumps(dict(job, state="queued")), IfMatch=etag)
    return "preparing"




def partial_download(worker, accounts, run, state, enqueue, snapshot):
    if snapshot is None:
        if not summary(run, state)["can_download_partial"]:
            raise ApiError(409, "Pause the run after at least one page is saved")
        sources = {name: {key: progress[key] for key in ("attempt", "page")}
                   for name, progress in state["sources"].items()}
        snapshot = snapshot_id(sources)
    elif enqueue or not re.fullmatch(r"[0-9]{1,12}(?:-[0-9]{1,12}){3}", snapshot):
        raise ApiError(400, "Invalid partial export snapshot")
    obj = worker.object(run, f"partial/{snapshot}.parquet")
    try:
        worker.s3.head_object(**obj)
    except ClientError as exc:
        if status(exc) != 404:
            raise
    else:
        filename = f"{run}-partial-{snapshot}.parquet"
        url = worker.s3.generate_presigned_url("get_object", Params={
            **obj, "ResponseContentDisposition": f'attachment; filename="{filename}"'}, ExpiresIn=300)
        return 200, {"status": "ready", "url": url, "snapshot": snapshot, "expires_in_seconds": 300}

    marker = f"partial/{snapshot}.json"
    try:
        failed = worker.read_json(run, marker)[0]["failed"]
    except ClientError as exc:
        if status(exc) != 404:
            raise
        failed = False
    if enqueue:
        accounts.reserve("writes")
        worker.sqs.send_message(QueueUrl=worker.queue, MessageBody=json.dumps(
            {"run_id": run, "source": "partial", "sources": sources}))
        if failed:
            worker.s3.put_object(**worker.object(run, marker), Body=json.dumps({"failed": False}))
    elif failed:
        return 200, {"status": "needs_retry"}
    poll_url = f"/api/query/{run}/download?format=parquet&snapshot={snapshot}"
    return 202, {"status": "preparing", "poll_url": poll_url}


def notification_route(route, accounts, claims):
    subscriptions = notifications.Subscriptions(accounts, lookup=email_lookup)
    if route == "GET /api/notifications":
        accounts.reserve("reads")
        return 200, subscriptions.status()
    accounts.reserve("writes")
    if route == "DELETE /api/notifications":
        return 200, subscriptions.disable()
    if not notifications.available():
        raise ApiError(409, "Email notifications are not configured for this deployment")
    result = subscriptions.enable(claims)
    if result is None:
        raise ApiError(409, "Verify your account email before turning on notifications")
    return 200, result


def handle(event):
    claims = (event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims") or {})
    if not claims.get("iss") or not claims.get("sub"):
        raise ApiError(401, "Sign in to run queries")
    owner = dict(issuer=claims["iss"], subject=claims["sub"])
    route = event["routeKey"]
    if route == "POST /api/query/validate":
        return 200, {"query": validate(event)}
    worker = Ingestion(os.environ["RESULT_BUCKET"], os.environ["INGEST_QUEUE_URL"])
    accounts = Accounts(owner)
    if route in ("GET /api/account", "GET /api/history"):
        accounts.reserve("reads")
        if route == "GET /api/account":
            return 200, {"subject": owner["subject"], "username": claims.get("username", owner["subject"])}
        cursor = (event.get("queryStringParameters") or {}).get("cursor")
        if cursor and (not cursor.startswith("history#") or len(cursor) > 100):
            raise ApiError(400, "Invalid history cursor")
        items, following = accounts.history(cursor)
        for item in items:
            try:
                state, _ = worker.read_json(item["run_id"], "query.json")
            except ClientError as exc:
                if status(exc) != 404:
                    raise
                item["status"] = "needs_resume"
            else:
                item["status"] = summary(item["run_id"], state)["status"]
        return 200, {"items": items, "next_cursor": following}
    if route == "DELETE /api/account":
        accounts.reserve("writes")
        notifications.Subscriptions(accounts, lookup=email_lookup).disable()
        removed = accounts.erase()
        remove_login(claims)
        metrics.put("AccountsDeleted", 1)
        return 200, {"deleted": True, "items_removed": removed}
    if route in ("GET /api/notifications", "POST /api/notifications", "DELETE /api/notifications"):
        return notification_route(route, accounts, claims)
    if route == "POST /api/query":
        query = validate(event)
        headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
        try:
            key = str(UUID(headers.get("idempotency-key", "")))
        except ValueError:
            raise ApiError(400, "Supply a UUID Idempotency-Key header")
        run = str(uuid5(NAMESPACE_URL, json.dumps([owner["issuer"], owner["subject"], key])))
        try:
            accounts.reserve("queries", run, query)
            worker.submit(run, **query, owner=owner)
        except (ValueError, KeyConflict):
            raise ApiError(409, "This key already identifies a different query")
        except PermissionError:
            raise ApiError(404, "Unknown run")
        return 202, dict(run_id=run, status_url=f"/api/query/{run}")

    try:
        run = str(UUID((event.get("pathParameters") or {}).get("run_id", "")))
        if route == "DELETE /api/history/{run_id}":
            accounts.reserve("writes")
            if not accounts.hide(run):
                raise ApiError(404, "Unknown run")
            return 200, {"removed": True}
        if route == "GET /api/query/{run_id}":
            accounts.reserve("polls")
        state, _ = worker.read_json(run, "query.json")
    except ValueError:
        raise ApiError(404, "Unknown run")
    except ClientError as exc:
        if status(exc) == 404:
            receipt = accounts.get("run#" + run)
            if receipt and route == "POST /api/query/{run_id}/resume":
                worker.submit(run, **json.loads(receipt["query"]["S"]), owner=owner)
                return 202, summary(run, worker.read_json(run, "query.json")[0])
            if receipt and route == "GET /api/query/{run_id}":
                return 200, dict(run_id=run, query=json.loads(receipt["query"]["S"]), status="needs_resume",
                                 sources={}, can_resume=True, can_download=False)
            raise ApiError(404, "Unknown run")
        raise
    if state.get("owner") != owner:
        raise ApiError(404, "Unknown run")
    if route == "POST /api/query/{run_id}/stop":
        accounts.reserve("writes")
        if state.get("dispatch_pending"):
            raise ApiError(409, "Run is still starting. Try again in a moment")
        if not worker.stop(run):
            raise ApiError(409, "Run is already complete")
        return 202, summary(run, worker.read_json(run, "query.json")[0])
    if route == "GET /api/query/{run_id}":
        return 200, summary(run, state)
    if route == "POST /api/query/{run_id}/resume":
        if state.get("dispatch_pending"):
            worker.submit(run, **state["query"], owner=owner)
        else:
            worker.resume(run)
        return 202, summary(run, worker.read_json(run, "query.json")[0])
    if route not in ("POST /api/query/{run_id}/download", "GET /api/query/{run_id}/download"):
        raise ApiError(404, "Unknown route")
    params = event.get("queryStringParameters") or {}
    fmt = params.get("format")
    if fmt not in ("csv", "parquet"):
        raise ApiError(400, "Choose csv or parquet")
    if fmt == "parquet" and (not state["complete"] or "snapshot" in params):
        return partial_download(worker, accounts, run, state, route.startswith("POST"), params.get("snapshot"))
    if not state["complete"]:
        raise ApiError(409, "Run is incomplete")
    obj = worker.object(run, f"result.{fmt}")
    if fmt == "csv":
        try:
            worker.s3.head_object(**obj)
        except ClientError as exc:
            if status(exc) != 404:
                raise
            phase = csv_request(worker, run, route.startswith("POST"))
            if phase in ("needs_retry", "not_requested"):
                return 200, {"status": phase}
            return 202, {"status": "preparing"}
    url = worker.s3.generate_presigned_url("get_object", Params=obj, ExpiresIn=300)
    return 200, {"status": "ready", "url": url, "expires_in_seconds": 300}


def handler(event, context):
    headers = {"content-type": "application/json", "cache-control": "no-store"}
    for retry in range(4):
        try:
            code, body = handle(event)
            break
        except Limited as exc:
            headers["Retry-After"] = str(exc.seconds)
            code, body = 429, {"error": "Rate limit reached", "retry_after": exc.seconds}
            break
        except ApiError as exc:
            code, body = exc.code, exc.body
            break
        except ClientError as exc:
            if status(exc) in (409, 412) and retry < 3:
                continue
            logging.exception("AWS request failed")
            code, body = 503, {"error": "Temporarily unavailable. Retry the request."}
            break
    return {"statusCode": code, "headers": headers,
            "body": json.dumps(body)}


def record_dead_letter(worker, record):
    msg = json.loads(record["body"])
    run = msg["run_id"]
    if msg.get("source") == "partial":
        name = f"partial/{snapshot_id(msg['sources'])}.json"
        worker.s3.put_object(**worker.object(run, name), Body=json.dumps({"failed": True}))
        return
    if record["eventSourceARN"] == os.environ["CSV_DLQ_ARN"]:
        if "request_id" not in msg:  # Older trusted CLI export request.
            return
        name = "csv-request.json"
        state, etag = worker.read_json(run, name)
        if state["request_id"] != msg["request_id"]:
            return
        state["state"] = "needs_retry"
    else:
        name = "query.json"
        if notifications.pending(worker.read_json(run, name)[0]):
            worker.announce(run)
        state, etag = worker.read_json(run, name)
        if state["complete"]:
            return
        source = msg["source"]
        if source == "finalize":
            if msg.get("generation", 0) != state.get("finalize_generation", 0):
                return
            state["finalize_paused"] = True
        else:
            p = state["sources"][source]
            if msg.get("generation", 0) != p.get("generation", 0):
                return
            if p["complete"]:
                if not all(s["complete"] for s in state["sources"].values()):
                    return
                state["finalize_paused"] = True
            elif (msg["attempt"] == p["attempt"] and msg["page"] in (p["page"], p["page"] - 1)
                  or msg["attempt"] + 1 == p["attempt"] and p["page"] == 0):
                p["paused"] = True
            else:
                return
    worker.s3.put_object(**worker.object(run, name), Body=json.dumps(state), IfMatch=etag)
    if name == "query.json":
        worker.announce(run)


def entrypoint(event, context):
    if "Records" not in event:
        return handler(event, context)
    worker = Ingestion(os.environ["RESULT_BUCKET"], os.environ["INGEST_QUEUE_URL"])
    failures = []
    for record in event["Records"]:
        try:
            record_dead_letter(worker, record)
        except Exception:
            logging.exception("Failed to record dead letter %s", record["messageId"])
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
