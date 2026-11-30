"""Same-origin ECS web application. API Gateway also validates access on private routes."""
import importlib
import json
import logging
import os
import re
from functools import lru_cache
from http import HTTPStatus
from pathlib import Path
from urllib.parse import parse_qsl

import jwt
from jwt import PyJWKClient

import query_api

FRONTEND = Path(os.environ.get("PDBI_FRONTEND", Path(__file__).resolve().parent.parent / "frontend"))
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/account.js": ("account.js", "text/javascript"), "/app.css": ("app.css", "text/css")}
RESOURCE = re.compile(r"(/api/(?:query|history))/([0-9a-f-]{36})(/resume|/download)?$")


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


def dispatch(method, path, body, params, headers, claims, provider):
    if path == "/api/wizard/draft" and method == "POST":
        if not claims.get("sub"):
            return response(401, {"error": "Sign in to draft a query"})
        try:
            data = json.loads(body)
        except ValueError:
            data = None
        text = data.get("text") if isinstance(data, dict) else None
        if not isinstance(text, str) or not text.strip():
            return response(400, {"error": "Enter a query description"})
        return response(200, provider(text))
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
    return claims


def application(env, start_response):
    method, path = env["REQUEST_METHOD"], env["PATH_INFO"]
    try:
        if method == "GET" and path in ASSETS:
            name, kind = ASSETS[path]
            result = {"statusCode": 200, "headers": {"Content-Type": kind, "Cache-Control": "no-cache"},
                      "body": (FRONTEND / name).read_bytes()}
        elif method == "GET" and path == "/health":
            result = response(200, {"ready": True})
        elif method == "GET" and path == "/session-config":
            result = response(200, {"mode": "cognito", "domain": os.environ["COGNITO_DOMAIN"],
                                    "client_id": os.environ["COGNITO_CLIENT_ID"]})
        else:
            claims = claims_for(env.get("HTTP_AUTHORIZATION", ""))
            size = int(env.get("CONTENT_LENGTH") or 0)
            if not 0 <= size <= 65536:
                result = response(413, {"error": "Request body too large"})
            else:
                module, func = os.environ.get("PDBI_WIZARD_PROVIDER", "wizard_provider:draft_query").split(":")
                result = dispatch(method, path, env["wsgi.input"].read(size).decode(),
                                  dict(parse_qsl(env.get("QUERY_STRING", ""))),
                                  {"Idempotency-Key": env.get("HTTP_IDEMPOTENCY_KEY", "")}, claims,
                                  getattr(importlib.import_module(module), func))
    except jwt.InvalidTokenError:
        result = response(401, {"error": "Sign in again"})
    except Exception:
        logging.exception("Web request failed")
        result = response(503, {"error": "Temporarily unavailable"})
    code = result["statusCode"]
    start_response(f"{code} {HTTPStatus(code).phrase}", list(result["headers"].items()))
    body = result["body"]
    return [body if isinstance(body, bytes) else body.encode()]
