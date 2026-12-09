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
from .connections import registry_request, public_path_allowed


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
    "connections": os.getenv("DATA_URL", "http://localhost:8001") + "/connections",
    "audit": os.getenv("DATA_URL", "http://localhost:8001") + "/audit",
    "analytics": os.getenv("DATA_URL", "http://localhost:8001") + "/analytics",
    "intelligence": os.getenv("DATA_URL", "http://localhost:8001") + "/intelligence",
    "identity": os.getenv("DATA_URL", "http://localhost:8001") + "/identity",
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
CONNECTION_REGISTRY_ENABLED = os.getenv("CONNECTION_REGISTRY_ENABLED", "false").lower() == "true"
PUBLIC_TENANT = os.getenv("PUBLIC_TENANT", "demo")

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
        if "tenant_admin" in claims.get("realm_access", {}).get("roles", []):
            raise HTTPException(403, detail="Tenant administrator requires an explicit tenant claim")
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
        if raw_path.startswith(("/audit/", "/analytics/", "/intelligence/")) and path_prefix == "/api/data":
            full_path = f"/api{raw_path}"
            tag = "Audit & Cold Analytics"
        elif path_prefix == "/api/data" and raw_path.startswith("/identity/"):
            full_path = f"/api{raw_path}"
            tag = "Tenant Identity"
        elif raw_path.startswith("/connections/"):
            full_path = f"/api{raw_path}"
            tag = "Connected Applications"
        elif path_prefix == "/api/workflow" and raw_path.startswith("/apps"):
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
    # Prevent URL normalization from escaping a service's allowed route boundary.
    if (
        any(segment in {".", ".."} for segment in path.split("/"))
        or "\\" in path or "%" in path
    ):
        raise HTTPException(status_code=400, detail="Invalid application path")
    authorization = request.headers.get("authorization")
    if "_tenants" in path.split("/"):
        raise HTTPException(404, detail="Internal audit route")
    if (service == "connections" and path.split("/")[0] != "applications") or (
            service == "data" and path.split("/")[0] == "connections"):
        raise HTTPException(404, detail="Internal connection route")
    connected = None
    scoped = None
    upstream_url = UPSTREAMS.get(service)
    if authorization and authorization.startswith("Bearer dxapp."):
        if not CONNECTION_REGISTRY_ENABLED or service not in {"data", "workflow", "intelligence"}:
            raise HTTPException(403, detail="Application credentials cannot access this service")
        scoped = await registry_request(UPSTREAMS["data"], INTERNAL_SECRET, "POST", "authorize", body={
            "token": authorization[7:], "service": service, "path": path, "method": request.method,
            "user": request.headers.get("x-dxos-user"),
            "roles": [x for x in request.headers.get("x-dxos-roles", "").split(",") if x],
        })
        claims = {"sub": scoped["user"], "tenant_id": scoped["tenant"],
                  "realm_access": {"roles": scoped["roles"]}, "azp": "connected-app"}
    else:
        claims = claims_from_authorization(authorization) if authorization else None
        if CONNECTION_REGISTRY_ENABLED and service not in {"data", "workflow", "apps", "connections", "audit", "analytics", "intelligence", "identity"}:
            connected = await registry_request(UPSTREAMS["data"], INTERNAL_SECRET, "GET", "resolve/" + service,
                                               tenant=claims["tenant_id"] if claims else PUBLIC_TENANT,
                                               missing=True)
            if connected:
                upstream_url = connected["upstream"]
        public_tenant = None
        if request.method == "GET" and claims is None:
            if connected:
                if public_path_allowed(connected["manifest"]["public_get"], path):
                    public_tenant = PUBLIC_TENANT
            else:
                public_tenant = public_tenant_for(service, path)
        if claims is None:
            if public_tenant is None:
                if upstream_url is None:
                    raise HTTPException(404, detail="Unknown service")
                raise HTTPException(401, detail="Bearer token required")
            claims = {"sub": "anonymous", "tenant_id": public_tenant,
                      "realm_access": {"roles": ["public"]}, "azp": "public"}
        if service in {"data", "workflow"} and claims.get("azp") != "dxos-cli":
            raise HTTPException(status_code=403, detail="Use an application API for this client")
    if not upstream_url:
        raise HTTPException(404, detail="Unknown service")
    roles = claims.get("realm_access", {}).get("roles", [])
    # Never trust identity headers from the caller. Only the gateway can set them.
    headers = {
        "X-DXOS-User": str(claims["sub"]),
        "X-DXOS-Tenant": claims["tenant_id"],
        "X-DXOS-Unit": claims.get("unit_id", ""),
        "X-DXOS-Roles": ",".join(role for role in roles if isinstance(role, str)),
        "X-Internal-Secret": connected["upstream_secret"] if connected else INTERNAL_SECRET,
    }
    if scoped:
        headers.update({"X-DXOS-Application": scoped["application"],
                        "X-DXOS-Record-Kinds": ",".join(scoped["record_kinds"]),
                        "X-DXOS-Workflow-Keys": ",".join(scoped["workflow_keys"]),
                        "X-DXOS-Package-Ids": ",".join(scoped.get("package_ids", []))})
    if request.headers.get("idempotency-key"):
        headers["Idempotency-Key"] = request.headers["idempotency-key"]
    if request.headers.get("content-type"):
        headers["Content-Type"] = request.headers["content-type"]
    url = f"{upstream_url.rstrip('/')}/{path}"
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
