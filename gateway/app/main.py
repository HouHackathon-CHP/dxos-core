# Copyright 2026 HouHackathon-CHP
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""JWT-validated API edge for the headless DX-OS services."""

import os
import re
import json
from urllib.error import URLError

import httpx
import jwt
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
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

app = FastAPI(title="DX-OS API Gateway", docs_url=None, redoc_url=None)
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
            part == value or (part == "{id}" and bool(re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", value)))
            for part, value in zip(pattern, parts)
        ):
            return definition["tenant"]
    return None


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "gateway"}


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
