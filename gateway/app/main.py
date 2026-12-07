# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""JWT-validated API edge for the headless DX-OS services."""

import os
import re
import json
from urllib.error import URLError

import httpx
import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import Response
from jwt import PyJWKClient


ISSUER = os.getenv("KEYCLOAK_ISSUER", "http://localhost:8081/realms/dxos")
JWKS_URL = os.getenv(
    "KEYCLOAK_JWKS_URL",
    "http://localhost:8081/realms/dxos/protocol/openid-connect/certs",
)
ALLOWED_CLIENT_IDS = set(os.getenv("ALLOWED_CLIENT_IDS", "dxos-cli").split(","))
CORS_ORIGINS = [origin for origin in os.getenv("CORS_ORIGINS", "").split(",") if origin]
API_AUDIENCE = os.getenv("API_AUDIENCE", "dxos-api")
UPSTREAMS = {
    "data": os.getenv("DATA_URL", "http://localhost:8001"),
    "workflow": os.getenv("WORKFLOW_URL", "http://localhost:8002"),
    "apps": os.getenv("WORKFLOW_URL", "http://localhost:8002") + "/apps",
}
EXTRA_UPSTREAMS = json.loads(os.getenv("EXTRA_UPSTREAMS", "{}"))
if not isinstance(EXTRA_UPSTREAMS, dict):
    raise ValueError("EXTRA_UPSTREAMS must be a JSON object")
for name, url in EXTRA_UPSTREAMS.items():
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", name)
        or name in UPSTREAMS
        or not isinstance(url, str)
        or not url.startswith("http://")
    ):
        raise ValueError("Invalid extra upstream definition")
    UPSTREAMS[name] = url
PUBLIC_GET_ROUTES = json.loads(os.getenv("PUBLIC_GET_ROUTES", "{}"))
if not isinstance(PUBLIC_GET_ROUTES, dict):
    raise ValueError("PUBLIC_GET_ROUTES must be a JSON object")
for service, definition in PUBLIC_GET_ROUTES.items():
    if (
        service not in EXTRA_UPSTREAMS
        or not isinstance(definition, dict)
        or not isinstance(definition.get("tenant"), str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", definition["tenant"])
        or not isinstance(definition.get("paths"), list)
        or not definition["paths"]
        or any(
            not isinstance(path, str)
            or not re.fullmatch(r"[a-z0-9.-]+(?:/(?:[a-z0-9.-]+|\{id\}))*", path)
            for path in definition["paths"]
        )
    ):
        raise ValueError("Invalid public route definition")
INTERNAL_SECRET = os.getenv("INTERNAL_GATEWAY_SECRET", "")
JWK_CLIENT = PyJWKClient(JWKS_URL, cache_keys=True, timeout=5)

app = FastAPI(
    title="DX-OS Core API",
    description="Tài liệu OpenAPI tổng hợp cho DX-OS Core (Gateway, Data, Object Store, Workflow & Plug-and-Play Packages).",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    openapi_url="/openapi.json",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["*"],
)


def claims_from_authorization(authorization: str | None) -> dict:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Bearer token required")
    token = authorization[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Bearer token required")
    try:
        key = JWK_CLIENT.get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            key,
            algorithms=["RS256"],
            issuer=ISSUER,
            audience=API_AUDIENCE,
            options={"require": ["exp", "iss", "sub", "aud"]},
        )
    except (jwt.PyJWTError, URLError, TimeoutError) as exc:
        raise HTTPException(status_code=401, detail="Invalid access token") from exc
    if claims.get("azp") not in ALLOWED_CLIENT_IDS:
        raise HTTPException(status_code=403, detail="Client is not allowed")
    tenant = claims.get("tenant_id")
    if not isinstance(tenant, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tenant):
        tenant = "demo"
        claims["tenant_id"] = tenant
    unit = claims.get("unit_id")
    if unit is not None and (not isinstance(unit, str) or not re.fullmatch(r"[a-z0-9_-]{1,64}", unit)):
        raise HTTPException(status_code=403, detail="Invalid unit claim")
    return claims


def public_tenant_for(service: str, path: str) -> str | None:
    definition = PUBLIC_GET_ROUTES.get(service)
    if definition is None:
        return None
    parts = path.split("/")
    for template in definition["paths"]:
        pattern = template.split("/")
        if len(parts) == len(pattern) and all(
            part == value or (
                part == "{id}"
                and value not in {".", ".."}  # dot segments would let URL normalization escape the allowlist
                and bool(re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value))
            )
            for part, value in zip(pattern, parts)
        ):
            return definition["tenant"]
    return None


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "gateway"}


def _merge_upstream_openapi(schema: dict, service_url: str, path_prefix: str, default_tag: str) -> None:
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(f"{service_url.rstrip('/')}/openapi.json")
            if resp.status_code != 200:
                return
            upstream = resp.json()
    except Exception:
        return

    schemas = schema.setdefault("components", {}).setdefault("schemas", {})
    schemas.update(upstream.get("components", {}).get("schemas", {}))
    paths = schema.setdefault("paths", {})
    for raw_path, methods in upstream.get("paths", {}).items():
        if raw_path == "/health":
            continue
        if path_prefix == "/api/workflow" and raw_path.startswith("/apps"):
            full_path = f"/api{raw_path}"
            tag = "Plug-and-Play Apps"
        else:
            full_path = f"{path_prefix}{raw_path}"
            tag = default_tag
        tagged_methods = {}
        for m, spec in methods.items():
            if isinstance(spec, dict):
                item = dict(spec)
                item.setdefault("tags", [tag])
                tagged_methods[m] = item
            else:
                tagged_methods[m] = spec
        paths[full_path] = tagged_methods


def custom_openapi() -> dict:
    if app.openapi_schema:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    _merge_upstream_openapi(schema, UPSTREAMS["data"], "/api/data", "Data & Object Store")
    _merge_upstream_openapi(schema, UPSTREAMS["workflow"], "/api/workflow", "Workflow")
    security_schemes = schema.setdefault("components", {}).setdefault("securitySchemes", {})
    security_schemes["BearerAuth"] = {
        "type": "http",
        "scheme": "bearer",
        "bearerFormat": "JWT",
        "description": "Dán Keycloak access_token (không cần gõ chữ Bearer).",
    }
    schema["security"] = [{"BearerAuth": []}]
    app.openapi_schema = schema
    return schema


app.openapi = custom_openapi


@app.api_route(
    "/api/{service}/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
)
async def proxy(service: str, path: str, request: Request) -> Response:
    if service not in UPSTREAMS:
        raise HTTPException(status_code=404, detail="Unknown service")
    # apps shares the workflow host: prevent normalization from escaping /apps.
    if service == "apps" and (
        any(segment in {".", ".."} for segment in path.split("/"))
        or "\\" in path or "%" in path
    ):
        raise HTTPException(status_code=400, detail="Invalid application path")
    authorization = request.headers.get("authorization")
    public_tenant = public_tenant_for(service, path) if request.method == "GET" and not authorization else None
    claims = (
        {"sub": "anonymous", "tenant_id": public_tenant, "realm_access": {"roles": ["public"]}, "azp": "public"}
        if public_tenant is not None else claims_from_authorization(authorization)
    )
    if service in {"data", "workflow"} and claims.get("azp") != "dxos-cli":
        raise HTTPException(status_code=403, detail="Use an application API for this client")
    roles = claims.get("realm_access", {}).get("roles", [])
    # Never trust identity headers from the caller. Only the gateway can set them.
    headers = {
        "X-DXOS-User": str(claims["sub"]),
        "X-DXOS-Tenant": claims["tenant_id"],
        "X-DXOS-Unit": claims.get("unit_id", ""),
        "X-DXOS-Roles": ",".join(role for role in roles if isinstance(role, str)),
        "X-Internal-Secret": INTERNAL_SECRET,
    }
    if request.headers.get("content-type"):
        headers["Content-Type"] = request.headers["content-type"]
    if service == "apps" and request.headers.get("idempotency-key"):
        headers["Idempotency-Key"] = request.headers["idempotency-key"]
    url = f"{UPSTREAMS[service].rstrip('/')}/{path}"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            upstream = await client.request(
                request.method,
                url,
                params=request.query_params,
                content=await request.body(),
                headers=headers,
            )
    except httpx.RequestError as exc:
        raise HTTPException(status_code=503, detail=f"{service} is unavailable") from exc
    response_headers = {}
    for header in ("content-type", "content-disposition"):
        if header in upstream.headers:
            response_headers[header] = upstream.headers[header]
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=response_headers,
    )
