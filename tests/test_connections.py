# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Exercise installed application boundaries through the real gateway and APIs."""

from contextlib import ExitStack
import copy
import json

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from helpers import ROOT, load_module
from test_packages import bundle


@pytest.fixture()
def stack(tmp_path, monkeypatch, request):
    monkeypatch.setenv("INTERNAL_GATEWAY_SECRET", "connection-test-secret")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "data.sqlite3").as_posix())
    data = load_module("connections_data_" + request.node.name, ROOT / "data/app/main.py")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "workflow.sqlite3").as_posix())
    monkeypatch.setenv("DEFINITIONS_DIR", str(ROOT / "workflow/definitions"))
    monkeypatch.setenv("WORKFLOW_REPORT_ENGINE", "json")
    workflow = load_module("connections_workflow_" + request.node.name, ROOT / "workflow/app/main.py")
    monkeypatch.setenv("DATA_URL", "http://data:8000")
    monkeypatch.setenv("WORKFLOW_URL", "http://workflow:8000")
    monkeypatch.setenv("CONNECTION_REGISTRY_ENABLED", "true")
    monkeypatch.setenv("EXTRA_UPSTREAMS", '{}')
    monkeypatch.setenv("PUBLIC_GET_ROUTES", '{}')
    gateway = load_module("connections_gateway_" + request.node.name, ROOT / "gateway/app/main.py")
    def claims(header):
        token = (header or "").removeprefix("Bearer ")
        if token not in {"admin-a", "admin-b", "citizen-a"}:
            raise HTTPException(401, detail="Invalid access token")
        return {"sub": token, "tenant_id": "tenant-b" if token == "admin-b" else "demo",
                "realm_access": {"roles": ["admin" if token.startswith("admin") else "citizen"]},
                "azp": "dxos-cli"}
    monkeypatch.setattr(gateway, "claims_from_authorization", claims)
    received = []
    with ExitStack() as resources:
        clients = {"data": resources.enter_context(TestClient(data.app)),
                   "workflow": resources.enter_context(TestClient(workflow.app))}
        def transport(req):
            if req.url.host in clients:
                response = clients[req.url.host].request(req.method, req.url.raw_path.decode(),
                    headers=dict(req.headers), content=req.content)
                return httpx.Response(response.status_code, headers=response.headers, content=response.content)
            if req.url.host == "opencity-backend":
                received.append(req)
                return httpx.Response(200, json={"application": "opencity"})
            raise AssertionError("Unexpected outbound host: " + str(req.url.host))
        original = httpx.AsyncClient
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(transport), **kwargs))
        client = resources.enter_context(TestClient(gateway.app))
        yield client, received


ADMIN = {"Authorization": "Bearer admin-a"}
MANIFEST = {
    "format": "dxos.connection.v1", "id": "opencity", "name": "OpenCity", "version": "1.0.0",
    "scopes": ["records.read", "records.write", "workflow.read", "workflow.start", "workflow.act", "identity.delegate"],
    "record_kinds": ["field-report"], "workflow_keys": ["report-handling"],
    "delegation_roles": ["citizen", "operator"], "public_get": ["bulletins", "bulletins/{id}"],
}
BASE = "/api/connections/applications"


def test_application_case_scopes_are_bound_to_package_and_cannot_execute_actions(stack):
    client, _ = stack
    manifest = {**MANIFEST, "package_ids": ["equipment-repair"],
                "scopes": [*MANIFEST["scopes"], "packages.read", "cases.read", "cases.create", "intelligence.classify"]}
    install(client, manifest)
    for name in ("equipment-repair", "leave-request"):
        assert client.post("/api/apps/packages", headers=ADMIN, json=bundle(name)).status_code == 201
    citizen = {"Authorization": "Bearer citizen-a"}
    forbidden = client.post("/api/apps/packages/leave-request/models/request/cases", headers=citizen,
        json={"payload": {"reason": "Holiday", "days": 1}}).json()["id"]
    token = credential(client, manifest["scopes"])
    auth = app_headers(token, user="citizen-a")
    path = "/api/workflow/apps/packages/equipment-repair/models/request/cases"
    data = {"payload": {"equipment": "Sensor", "description": "Calibration"}}
    first = client.post(path, headers={**auth, "Idempotency-Key": "same-reading"}, json=data)
    second = client.post(path, headers={**auth, "Idempotency-Key": "same-reading"}, json=data)
    assert first.status_code == second.status_code == 201
    assert first.json()["id"] == second.json()["id"]
    assert {p["id"] for p in client.get("/api/workflow/apps/packages", headers=auth).json()} == {"equipment-repair"}
    assert len(client.get("/api/workflow/apps/cases", headers=auth).json()) == 1
    assert client.get("/api/workflow/apps/cases/" + forbidden, headers=auth).status_code == 404
    assert client.post("/api/workflow/apps/packages/leave-request/models/request/cases", headers=auth,
                       json={"payload": {"reason": "Holiday", "days": 1}}).status_code == 404
    assert client.post("/api/workflow/apps/packages", headers=auth, json=bundle()).status_code == 403
    assert client.post("/api/workflow/apps/cases/" + first.json()["id"] + "/actions/assign", headers=auth).status_code == 403
    assert client.post("/api/intelligence/classify", headers=auth, json={}).status_code == 422
    readonly = credential(client, ["cases.read"])
    assert client.post("/api/intelligence/classify", headers=app_headers(readonly), json={}).status_code == 403


def install(client, manifest=None, headers=None):
    response = client.post(BASE, headers=headers or ADMIN, json=manifest or MANIFEST)
    assert response.status_code == 201, response.text
    return response.json()


def credential(client, scopes=None):
    response = client.post(BASE + "/opencity/credentials", headers=ADMIN,
                           json={"scopes": scopes or MANIFEST["scopes"]})
    assert response.status_code == 201, response.text
    return response.json()


def app_headers(item, user="alice", roles="citizen"):
    return {"Authorization": "Bearer " + item["token"], "X-DXOS-User": user, "X-DXOS-Roles": roles,
            "X-DXOS-Tenant": "tenant-b", "X-DXOS-Application": "forged"}


def test_install_routes_without_restart_and_disable_blocks_both_directions(stack):
    client, received = stack
    assert client.get("/api/opencity/bulletins").status_code == 404
    installed = install(client)
    token = credential(client)
    assert client.get("/api/opencity/bulletins/42").status_code == 200
    assert received[-1].headers["x-internal-secret"] == installed["upstream_secret"]
    assert received[-1].headers["x-dxos-tenant"] == "demo"
    assert client.get("/api/opencity/private").status_code == 401
    assert client.post("/api/opencity/bulletins").status_code == 401
    assert client.post(BASE + "/opencity/disable", headers=ADMIN).status_code == 200
    assert client.get("/api/opencity/bulletins").status_code == 410
    assert client.get("/api/data/records", headers=app_headers(token)).status_code == 403
    assert client.post(BASE + "/opencity/enable", headers=ADMIN).status_code == 200
    assert client.get("/api/data/records", headers=app_headers(token)).status_code == 200
    assert client.get("/api/audit/key", headers=app_headers(token)).status_code == 403
    assert client.get("/api/analytics/exports", headers=app_headers(token)).status_code == 403
    assert client.get("/api/workflow/audit/_tenants", headers=ADMIN).status_code == 404


def test_credentials_enforce_scopes_revocation_and_hide_secrets(stack):
    client, _ = stack
    install(client)
    token = credential(client, ["records.read"])
    auth = {"Authorization": "Bearer " + token["token"]}
    assert client.get("/api/data/records", headers=auth).status_code == 200
    assert client.post("/api/data/records", headers=auth, json={"kind": "field-report", "payload": {}}).status_code == 403
    assert client.get("/api/apps/packages", headers=auth).status_code == 403
    assert client.get(BASE, headers=auth).status_code == 403
    response = client.get(BASE, headers=ADMIN)
    assert "upstream_secret" not in response.text and token["token"] not in response.text
    assert "digest" not in client.get(BASE + "/opencity/history", headers=ADMIN).text
    assert client.post(BASE + "/opencity/credentials/" + token["id"] + "/revoke", headers=ADMIN).status_code == 200
    assert client.get("/api/data/records", headers=auth).status_code == 401


def test_scoped_records_preserve_owner_and_never_cross_kind_or_tenant(stack):
    client, _ = stack
    install(client)
    token = credential(client)
    alice = app_headers(token)
    created = client.post("/api/data/records", headers=alice, json={"kind": "field-report", "payload": {"title": "Street light"}})
    assert created.status_code == 201, created.text
    record = created.json()
    assert record["created_by"] == "alice"
    assert client.get("/api/data/records/" + record["id"], headers=app_headers(token, "bob")).status_code == 404
    assert client.get("/api/data/records/" + record["id"], headers=app_headers(token, "staff", "operator")).status_code == 200
    assert client.get("/api/data/records", headers={"Authorization": "Bearer admin-b"}).json() == []
    assert client.post("/api/data/records", headers=alice, json={"kind": "payroll", "payload": {}}).status_code == 403
    other = client.post("/api/data/records", headers=ADMIN, json={"kind": "payroll", "payload": {}}).json()
    assert client.get("/api/data/records/" + other["id"], headers=app_headers(token, "staff", "operator")).status_code == 404
    assert len(client.get("/api/data/records", headers=app_headers(token, "staff", "operator")).json()) == 1


def test_workflow_access_is_limited_to_owned_definition(stack):
    client, _ = stack
    install(client)
    token = credential(client)
    auth = app_headers(token)
    response = client.post("/api/workflow/instances", headers=auth, json={"definition_key": "report-handling", "reference_id": "report-1"})
    assert response.status_code == 201, response.text
    instance = response.json()
    assert instance["started_by"] == "alice"
    assert client.post("/api/workflow/instances/" + instance["id"] + "/actions/triage", headers=auth).status_code == 403
    staff = app_headers(token, "staff", "operator,admin")
    assert client.post("/api/workflow/instances/" + instance["id"] + "/actions/triage", headers=staff).status_code == 200
    assert client.post("/api/workflow/instances", headers=staff, json={"definition_key": "payroll", "reference_id": "x"}).status_code == 403
    assert [d["key"] for d in client.get("/api/workflow/definitions", headers=staff).json()] == ["report-handling"]


def test_upgrade_removes_capabilities_from_already_issued_credentials(stack):
    client, _ = stack
    install(client)
    token = credential(client)
    changed = copy.deepcopy(MANIFEST)
    changed["name"] = "Changed without version"
    assert client.post(BASE, headers=ADMIN, json=changed).status_code == 409
    changed.update(version="1.1.0", scopes=["records.read"], delegation_roles=[])
    install(client, changed)
    assert client.get("/api/data/records", headers=app_headers(token)).status_code == 403
    assert client.get("/api/data/records", headers={"Authorization": "Bearer " + token["token"]}).status_code == 200
    assert client.post("/api/workflow/instances", headers={"Authorization": "Bearer " + token["token"]}, json={}).status_code == 403
    events = client.get(BASE + "/opencity/history", headers=ADMIN).json()
    assert [x["action"] for x in events] == ["install", "issue_credential", "upgrade"]


def test_tenant_admin_cannot_take_another_apps_resource_or_change_other_tenant(stack):
    client, _ = stack
    install(client)
    assert client.get(BASE, headers={"Authorization": "Bearer admin-b"}).json() == []
    assert client.post(BASE + "/opencity/disable", headers={"Authorization": "Bearer admin-b"}).status_code == 404
    other = {**MANIFEST, "id": "other"}
    assert client.post(BASE, headers=ADMIN, json=other).status_code == 409
    assert client.post(BASE, headers={"Authorization": "Bearer citizen-a"}, json=MANIFEST).status_code == 403


@pytest.mark.parametrize("changes", [
    {"id": "data"}, {"upstream": "http://169.254.169.254"}, {"id": "127.0.0.1"},
    {"scopes": ["admin"]}, {"delegation_roles": ["admin"]}, {"public_get": ["../connections"]},
])
def test_manifest_cannot_open_arbitrary_hosts_or_administrative_permissions(stack, changes):
    client, _ = stack
    assert client.post(BASE, headers=ADMIN, json={**MANIFEST, **changes}).status_code == 422


@pytest.mark.parametrize("url", ["/api/connections/resolve/opencity", "/api/connections/authorize",
                                 "/api/data/connections/resolve/opencity"])
def test_gateway_never_exposes_private_resolver_or_introspection(stack, url):
    client, _ = stack
    assert client.get(url, headers=ADMIN).status_code == 404
