"""Same-origin ECS web application. API Gateway also validates access on private routes."""
import importlib
import json
import logging
import os
import re
import time
from functools import lru_cache
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qsl

import jwt
from jwt import PyJWKClient

from botocore.exceptions import BotoCoreError, ClientError

import bedrock_wizard
import query_api
import metrics
from accounts import Accounts, Limited
from pipeline import structured_query

FRONTEND = Path(os.environ.get("PDBI_FRONTEND", Path(__file__).resolve().parent.parent / "frontend"))
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/account.js": ("account.js", "text/javascript"), "/app.css": ("app.css", "text/css")}
RESOURCE = re.compile(r"(/api/(?:query|history))/([0-9a-f-]{36})(/resume|/stop|/download)?$")
WIZARD_OUTCOMES = {400: "rejected", 401: "rejected", 429: "limited", 502: "invalid", 503: "unavailable"}


def api_event(method, path, body, params, headers, claims):
    route, run = path, ""
    match = RESOURCE.fullmatch(path)
    if match:
        run = match[2]
        route = match[1] + "/{run_id}" + (match[3] or "")
    return dict(routeKey=f"{method} {route}", body=body, headers=headers, pathParameters={"run_id": run},
                queryStringParameters=params, requestContext={"authorizer": {"jwt": {"claims": claims}}})


def response(code, data):
    return {"statusCode": code, "headers": {"content-type": "application/json", "cache-control": "no-store"},
            "body": json.dumps(data)}


def wizard_provider(spec):
    module, name = spec.split(":")
    function = getattr(importlib.import_module(module), name)
    if function is bedrock_wizard.draft:
        return function
    # Existing plug-ins take the current prompt as their only argument.
    return lambda text, history: function(text)


def wizard(body, claims, provider):
    if not claims.get("sub") or not claims.get("iss"):
        return response(401, {"error": "Sign in to draft a query"})
    try:
        data = json.loads(body)
    except ValueError:
        data = None
    text = data.get("text") if isinstance(data, dict) else None
    if not isinstance(text, str) or not text.strip():
        return response(400, {"error": "Enter a query description"})
    history = data.get("history", [])
    if len(text) > 2000 or not isinstance(history, list) or len(history) > 6:
        return response(400, {"error": "Use up to 2,000 characters and six previous turns."})
    for turn in history:
        if (not isinstance(turn, dict) or set(turn) != {"text", "clarification"}
                or not all(isinstance(v, str) and v.strip() and len(v) <= 2000 for v in turn.values())):
            return response(400, {"error": "Invalid wizard conversation"})
    try:
        Accounts({"issuer": claims["iss"], "subject": claims["sub"]}).reserve("wizard")
    except Limited as exc:
        result = response(429, {"error": "Wizard message limit reached"})
        result["headers"]["Retry-After"] = str(exc.seconds)
        return result
    try:
        fields = provider(text, history)
        if isinstance(fields, dict) and set(fields) == {"clarification"}:
            question = fields["clarification"]
            if isinstance(question, str) and question.strip() and len(question) <= 2000:
                return response(200, fields)
        if not isinstance(fields, dict):
            raise ValueError("Expected wizard fields")
        return response(200, structured_query(fields))
    except (ValueError, KeyError, TypeError):
        return response(502, {"error": "The wizard returned an invalid draft. Try rephrasing."})
    except (BotoCoreError, ClientError) as exc:
        code = exc.response["Error"]["Code"] if isinstance(exc, ClientError) else type(exc).__name__
        logging.warning("Wizard provider unavailable (%s)", code)
        return response(503, {"error": "Wizard unavailable. Retry or use the manual form."})


def dispatch(method, path, body, params, headers, claims, provider):
    if path == "/api/wizard/draft" and method == "POST":
        started = time.monotonic()
        result = wizard(body, claims, provider)
        code = result["statusCode"]
        if code == 200:
            outcome = "clarified" if "clarification" in json.loads(result["body"]) else "drafted"
        else:
            outcome = WIZARD_OUTCOMES.get(code, "other")
        metrics.put("WizardRequests", 1, Outcome=outcome)
        if code in (200, 502, 503):
            metrics.put("WizardLatency", (time.monotonic() - started) * 1000, unit="Milliseconds")
        return result
    return query_api.handler(api_event(method, path, body, params, headers, claims), None)


@lru_cache(maxsize=1)
def keys(issuer):
    return PyJWKClient(issuer + "/.well-known/jwks.json")


def claims_for(header):
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise jwt.InvalidTokenError("Missing access token")
    issuer = os.environ["COGNITO_ISSUER"]
    claims = jwt.decode(token, keys(issuer).get_signing_key_from_jwt(token).key, algorithms=["RS256"],
                        issuer=issuer, options={"verify_aud": False, "require": ["sub", "iss", "exp"]})
    if (claims.get("client_id") != os.environ["COGNITO_CLIENT_ID"] or claims.get("token_use") != "access"
            or "openid" not in claims.get("scope", "").split()):
        raise jwt.InvalidTokenError("Wrong token type, scope or client")
    groups = claims.get("cognito:groups")
    if invite_only() and (not isinstance(groups, list) or "pdbi-dev-testers" not in groups):
        raise jwt.InvalidTokenError("Dev access requires an invitation")
    return claims


def invite_only():
    return os.environ.get("PDBI_INVITE_ONLY") == "true"


def application(env, start_response):
    method, path = env["REQUEST_METHOD"], env["PATH_INFO"]
    try:
        if method == "GET" and path in ASSETS:
            name, kind = ASSETS[path]
            cache = "no-cache" if path == "/" else "public, max-age=300"
            result = {"statusCode": 200, "headers": {"Content-Type": kind, "Cache-Control": cache},
                      "body": (FRONTEND / name).read_bytes()}
        elif method == "GET" and path == "/health":
            result = response(200, {"ready": True})
        elif method == "GET" and path == "/session-config":
            result = response(200, {"mode": "cognito", "domain": os.environ["COGNITO_DOMAIN"],
                                    "client_id": os.environ["COGNITO_CLIENT_ID"], "invite_only": invite_only()})
        else:
            claims = claims_for(env.get("HTTP_AUTHORIZATION", ""))
            size = int(env.get("CONTENT_LENGTH") or 0)
            if not 0 <= size <= 65536:
                result = response(413, {"error": "Request body too large"})
            else:
                provider = wizard_provider(os.environ.get("PDBI_WIZARD_PROVIDER", "bedrock_wizard:draft"))
                result = dispatch(method, path, env["wsgi.input"].read(size).decode(),
                                  dict(parse_qsl(env.get("QUERY_STRING", ""))),
                                  {"Idempotency-Key": env.get("HTTP_IDEMPOTENCY_KEY", "")}, claims,
                                  provider)
    except jwt.InvalidTokenError:
        result = response(401, {"error": "Sign in again"})
    except Exception:
        logging.exception("Web request failed")
        result = response(503, {"error": "Temporarily unavailable"})
    code = result["statusCode"]
    start_response(f"{code} {HTTPStatus(code).phrase}", list(result["headers"].items()))
    body = result["body"]
    return [body if isinstance(body, bytes) else body.encode()]
