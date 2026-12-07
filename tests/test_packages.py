# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Exercise package lifecycle, pinned policies and legacy gateway boundaries."""

import copy
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from test_core import ROOT, headers, load_module


def bundle(name="equipment-repair"):
    directory = ROOT / "packages" / name
    return {key: json.loads((directory / f"{key}.json").read_text())
            for key in ("manifest", "forms", "workflows")}


ADMIN = headers("admin-user", roles="admin")
ALICE = headers("alice")
REPAIR = headers("repair-user", roles="repairs_operator")
APPROVER = headers("approver", roles="leave_approver")
CREATE = "/apps/packages/equipment-repair/models/request/cases"
DATA = {"payload": {"equipment": "Laptop", "description": "Broken screen"}}


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'packages.db'}")
    monkeypatch.setenv("INTERNAL_GATEWAY_SECRET", "test-secret")
    monkeypatch.setenv("DEFINITIONS_DIR", str(ROOT / "workflow/definitions"))
    module = load_module("dxos_packages_test", ROOT / "workflow/app/main.py")
    with TestClient(module.app) as client:
        assert client.post("/apps/packages", json=bundle(), headers=ADMIN).status_code == 201
        yield client, module


def test_two_packages_without_changing_core(api):
    client, _ = api
    assert client.post("/apps/packages", json=bundle("leave-request"), headers=ADMIN).status_code == 201
    assert len(client.get("/apps/packages", headers=ALICE).json()) == 2
    form = client.get("/apps/packages/leave-request/models/request/form", headers=ALICE).json()
    assert form["fields"]["days"]["type"] == "integer"
    repair = client.post(CREATE, json=DATA, headers=ALICE)
    assert repair.status_code == 201
    case = repair.json()["id"]
    assert client.get(f"/apps/cases/{case}", headers=REPAIR).json()["workflow"]["tasks"][0]["allowed_actions"] == ["assign"]
    assert client.post(f"/apps/cases/{case}/actions/assign", headers=REPAIR).json()["state"] == "assigned"
    leave = client.post("/apps/packages/leave-request/models/request/cases",
                        json={"payload": {"reason": "Holiday", "days": 2}}, headers=ALICE)
    assert leave.status_code == 201
    case = leave.json()["id"]
    assert client.post(f"/apps/cases/{case}/actions/approve", headers=APPROVER).json()["state"] == "approved"
    assert len(client.get(f"/apps/cases/{case}", headers=ALICE).json()["history"]) == 2


@pytest.mark.parametrize("payload", [{}, {"equipment": 1, "description": "x"},
                                     {"equipment": "x", "description": " "},
                                     {"equipment": "x", "description": "x", "extra": True}])
def test_payload_validation(api, payload):
    client, _ = api
    assert client.post(CREATE, json={"payload": payload}, headers=ALICE).status_code == 422
    assert client.get("/apps/cases", headers=ADMIN).json() == []


def test_tenant_owner_and_model_role_boundaries(api):
    client, _ = api
    assert client.get("/apps/packages").status_code == 403
    assert client.post("/apps/packages", json=bundle(), headers=ALICE).status_code == 403
    case = client.post(CREATE, json=DATA, headers=ALICE).json()["id"]
    for stranger in (headers("bob"), headers("admin", "tenant-b", "admin"), APPROVER):
        assert client.get(f"/apps/cases/{case}", headers=stranger).status_code == 404
        assert client.get("/apps/cases", headers=stranger).json() == []
        assert client.post(f"/apps/cases/{case}/actions/assign", headers=stranger).status_code == 404
    assert client.get(f"/apps/cases/{case}", headers=REPAIR).status_code == 200
    assert client.post(CREATE, json=DATA, headers=REPAIR).status_code == 403
    assert client.post(f"/apps/cases/{case}/actions/assign", headers=ALICE).status_code == 403
    assert client.patch(f"/apps/cases/{case}", json=DATA, headers=ALICE).status_code == 403
    assert client.patch(f"/apps/cases/{case}", json=DATA, headers=REPAIR).status_code == 200
    assert client.get("/apps/packages/equipment-repair/models/request/form", headers=APPROVER).status_code == 403


def test_disable_and_version_pinning_survive_restart(api):
    client, module = api
    old = client.post(CREATE, json=DATA, headers=ALICE).json()["id"]
    changed = bundle()
    changed["workflows"]["repair"]["transitions"][0]["to_state"] = "resolved"
    assert client.post("/apps/packages", json=changed, headers=ADMIN).status_code == 409
    changed["manifest"]["version"] = "1.1.0"
    assert client.post("/apps/packages", json=changed, headers=ADMIN).status_code == 201
    new = client.post(CREATE, json=DATA, headers=ALICE).json()["id"]
    assert client.post(f"/apps/cases/{old}/actions/assign", headers=REPAIR).json()["state"] == "assigned"
    assert client.post(f"/apps/cases/{new}/actions/assign", headers=REPAIR).json()["state"] == "resolved"
    assert client.post("/apps/packages/equipment-repair/disable", headers=ALICE).status_code == 403
    assert client.post("/apps/packages/equipment-repair/disable", headers=ADMIN).status_code == 200
    assert client.post(CREATE, json=DATA, headers=ALICE).status_code == 409
    # Re-enter lifespan against the same persistent database.
    with TestClient(module.app) as restarted:
        assert restarted.get("/apps/packages", headers=ADMIN).json()[0]["enabled"] is False
        assert restarted.get(f"/apps/cases/{old}", headers=ALICE).json()["version"] == "1.0.0"
        assert restarted.post(f"/apps/cases/{old}/actions/resolve", headers=REPAIR).status_code == 200


def test_no_self_approval_and_no_duplicate_transition(api):
    client, _ = api
    creator = headers("alice", roles="citizen,repairs_operator")
    case = client.post(CREATE, json=DATA, headers=creator).json()["id"]
    route = f"/apps/cases/{case}/actions/assign"
    assert client.post(route, headers=REPAIR).status_code == 200
    assert client.post(route, headers=REPAIR).status_code == 409
    assert client.post(f"/apps/cases/{case}/actions/resolve", headers=creator).status_code == 403
    assert len(client.get(f"/apps/cases/{case}", headers=creator).json()["history"]) == 2


def test_invalid_bundle_is_not_installed(api):
    client, _ = api
    for mutate in (lambda b: b["forms"].clear(),
                   lambda b: b["workflows"]["repair"].update(initial_state="unknown"),
                   lambda b: b["workflows"]["repair"].update(script="arbitrary code"),
                   lambda b: b["manifest"].update(id="../other")):
        bad = copy.deepcopy(bundle())
        mutate(bad)
        assert client.post("/apps/packages/validate", json=bad, headers=ADMIN).status_code == 422
    assert client.post("/apps/packages/validate", json=bundle(), headers=ADMIN).status_code == 200


def test_gateway_apps_uses_trusted_identity_and_keeps_legacy_boundary(monkeypatch):
    gateway = load_module("dxos_business_gateway", ROOT / "gateway/app/main.py")
    monkeypatch.setattr(gateway, "claims_from_authorization", lambda _: {
        "sub": "alice", "tenant_id": "tenant-a", "azp": "dxos-web",
        "realm_access": {"roles": ["citizen"]}})
    captured = {}

    class FakeClient:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def request(self, method, url, **kwargs):
            captured.update(url=url, **kwargs["headers"])
            return httpx.Response(200, json=[])

    monkeypatch.setattr(gateway.httpx, "AsyncClient", FakeClient)
    with TestClient(gateway.app) as client:
        response = client.get("/api/apps/packages", headers={"Authorization": "Bearer test", "X-DXOS-Tenant": "forged"})
        assert response.status_code == 200
        assert captured["url"].endswith("/apps/packages")
        assert captured["X-DXOS-Tenant"] == "tenant-a"
        assert client.get("/api/workflow/instances", headers={"Authorization": "Bearer test"}).status_code == 403
        for path in ("%2e%2e/instances", "%252e%252e/instances", "%5c..%5cinstances"):
            assert client.get(f"/api/apps/{path}", headers={"Authorization": "Bearer test"}).status_code == 400
