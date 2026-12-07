# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Workflow engine: state machine rules, tenant scoping and definition validation."""

import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from helpers import ROOT, SECRET, headers, load_module

DEFINITIONS = ROOT / "workflow/definitions"
OPERATOR = dict(roles="operator")


@pytest.fixture()
def workflow(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'workflow.db'}")
    monkeypatch.setenv("INTERNAL_GATEWAY_SECRET", SECRET)
    monkeypatch.setenv("DEFINITIONS_DIR", str(DEFINITIONS))
    module = load_module(f"dxos_workflow_{tmp_path.name}", ROOT / "workflow/app/main.py")
    event.listen(module.engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
    return module


def start(client, user="alice", tenant="tenant-a", reference="record-1"):
    response = client.post(
        "/instances", json={"definition_key": "report-handling", "reference_id": reference},
        headers=headers(user, tenant),
    )
    assert response.status_code == 201
    return response.json()


def test_full_report_lifecycle(workflow):
    with TestClient(workflow.app) as client:
        instance = start(client)
        assert instance["state"] == "submitted"
        for action, state in (("triage", "triaged"), ("assign", "assigned"), ("resolve", "resolved")):
            response = client.post(f"/instances/{instance['id']}/actions/{action}", headers=headers("op", **OPERATOR))
            assert response.status_code == 200
            assert response.json()["state"] == state
        history = client.get(f"/instances/{instance['id']}", headers=headers("alice")).json()["history"]
        assert [(e["action"], e["from_state"], e["to_state"]) for e in history] == [
            ("start", None, "submitted"),
            ("triage", "submitted", "triaged"),
            ("assign", "triaged", "assigned"),
            ("resolve", "assigned", "resolved"),
        ]
        assert [e["actor"] for e in history] == ["alice", "op", "op", "op"]


def test_actions_out_of_order_are_rejected(workflow):
    with TestClient(workflow.app) as client:
        instance = start(client)
        route = f"/instances/{instance['id']}/actions"
        assert client.post(f"{route}/resolve", headers=headers("op", **OPERATOR)).status_code == 409
        assert client.post(f"{route}/unknown", headers=headers("op", **OPERATOR)).status_code == 409
        assert client.post(f"{route}/triage", headers=headers("op", **OPERATOR)).status_code == 200
        assert client.post(f"{route}/triage", headers=headers("op", **OPERATOR)).status_code == 409


def test_admin_can_act_but_citizen_cannot(workflow):
    with TestClient(workflow.app) as client:
        instance = start(client)
        route = f"/instances/{instance['id']}/actions/triage"
        assert client.post(route, headers=headers("alice", roles="citizen")).status_code == 403
        assert client.post(route, headers=headers("root", roles="citizen,admin")).status_code == 200


def test_listing_is_scoped_to_owner_and_tenant(workflow):
    with TestClient(workflow.app) as client:
        start(client, "alice", reference="a")
        start(client, "bob", reference="b")
        start(client, "carol", tenant="tenant-b", reference="c")
        mine = client.get("/instances", headers=headers("alice")).json()
        assert [row["reference_id"] for row in mine] == ["a"]
        tenant_a = client.get("/instances", headers=headers("op", **OPERATOR)).json()
        assert sorted(row["reference_id"] for row in tenant_a) == ["a", "b"]
        tenant_b = client.get("/instances", headers=headers("op", "tenant-b", "operator")).json()
        assert [row["reference_id"] for row in tenant_b] == ["c"]


def test_other_users_cannot_read_an_instance(workflow):
    with TestClient(workflow.app) as client:
        instance = start(client)
        assert client.get(f"/instances/{instance['id']}", headers=headers("bob")).status_code == 404
        assert client.get(f"/instances/{instance['id']}", headers=headers("op", "tenant-b", "operator")).status_code == 404
        assert client.get("/instances/does-not-exist", headers=headers("alice")).status_code == 404


def test_requires_gateway_secret_and_identity(workflow):
    with TestClient(workflow.app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "workflow"}
        assert client.get("/definitions").status_code == 403
        assert client.get("/definitions", headers={**headers("alice"), "X-Internal-Secret": "wrong"}).status_code == 403
        no_tenant = {key: value for key, value in headers("alice").items() if key != "X-DXOS-Tenant"}
        assert client.get("/definitions", headers=no_tenant).status_code == 403
        keys = [d["key"] for d in client.get("/definitions", headers=headers("alice")).json()]
        assert keys == ["report-handling"]


def test_unknown_definition_and_invalid_reference(workflow):
    with TestClient(workflow.app) as client:
        missing = client.post("/instances", json={"definition_key": "nope", "reference_id": "r"}, headers=headers("alice"))
        assert missing.status_code == 404
        empty = client.post("/instances", json={"definition_key": "report-handling", "reference_id": ""}, headers=headers("alice"))
        assert empty.status_code == 422


@pytest.mark.parametrize(("change", "message"), [
    ({"initial_state": "missing"}, "Invalid workflow states"),
    ({"states": ["a", "a"], "initial_state": "a", "transitions": []}, "Invalid workflow states"),
    ({"transitions": [{"action": "x", "from_state": "submitted", "to_state": "nowhere", "roles": ["admin"]}]},
     "unknown state"),
    ({"transitions": [{"action": "x", "from_state": "submitted", "to_state": "triaged", "roles": []}]},
     "at least 1 item"),
])
def test_definition_validation_rejects_broken_graphs(workflow, change, message):
    base = json.loads((DEFINITIONS / "report-handling.json").read_text(encoding="utf-8"))
    with pytest.raises(ValueError, match=message):
        workflow.Definition.model_validate({**base, **change})


def test_load_definitions_rejects_duplicates_and_empty_directories(workflow, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(ValueError, match="At least one"):
        workflow.load_definitions(empty)
    dup = tmp_path / "dup"
    dup.mkdir()
    source = (DEFINITIONS / "report-handling.json").read_text(encoding="utf-8")
    (dup / "a.json").write_text(source, encoding="utf-8")
    (dup / "b.json").write_text(source, encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate workflow key"):
        workflow.load_definitions(dup)
