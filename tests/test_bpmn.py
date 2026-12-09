# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""BPMN upload boundaries and recovery around a remote engine transaction."""

import pytest
from fastapi import HTTPException

from test_core import ROOT, load_module, headers
from test_packages import api, ADMIN, ALICE


cli = load_module("bpmn_package_cli", ROOT / "scripts/packages.py")
bpmn = load_module("bpmn_grammar_test", ROOT / "workflow/app/bpmn.py")


def leave_bundle():
    return cli.load_bundle(ROOT / "packages/leave-request-bpmn")


@pytest.mark.parametrize("change", [
    lambda xml: xml.replace('<userTask id="approval"', '<scriptTask id="approval"'),
    lambda xml: xml.replace('isExecutable="true"', 'isExecutable="true" bogus="yes"'),
    lambda xml: xml.replace("decision == 'approve'", "runtime.exec('id')"),
    lambda xml: xml.replace("<definitions ", '<!DOCTYPE definitions [<!ENTITY a "bad">]><definitions '),
    lambda xml: xml.replace('id="rejected"', 'id="approved"'),
    lambda xml: xml.replace('targetRef="approval"', 'targetRef="unknown"'),
])
def test_rejects_executable_extensions_and_invalid_references(change):
    raw = leave_bundle()["workflows"]["leave"]
    raw["xml"] = change(raw["xml"])
    with pytest.raises(ValueError):
        bpmn.parse_spec(raw)


def test_every_user_task_needs_policy_and_resource_stays_in_package(tmp_path):
    raw = leave_bundle()["workflows"]["leave"]
    raw["tasks"] = {"other": raw["tasks"]["approval"]}
    with pytest.raises(ValueError, match="task policy"):
        bpmn.parse_spec(raw)
    (tmp_path / "manifest.json").write_text("{}")
    (tmp_path / "forms.json").write_text("{}")
    (tmp_path / "workflows.json").write_text('{"a":{"engine":"flowable","xml_file":"../outside.bpmn"}}')
    with pytest.raises(ValueError, match="within the package"):
        cli.load_bundle(tmp_path)


class EngineStub:
    """Fault injection only; engine semantics are covered by smoke_bpmn.py."""
    def __init__(self):
        self.started = {}
        self.start_calls = 0
        self.fail_after_start = False
        self.fail_before_start = False

    def deploy(self, *args): return "pinned-definition"
    def find_process(self, tenant, case_id): return self.started.get(case_id)
    def start(self, definition_id, tenant, case_id, owner):
        self.start_calls += 1
        if self.fail_before_start:
            raise HTTPException(503, detail="injected timeout")
        self.started[case_id] = "engine-process"
        if self.fail_after_start:
            raise HTTPException(503, detail="response lost after engine commit")
        return "engine-process"
    def snapshot(self, process_id, spec):
        return {"process_id": process_id, "state": "submitted", "completed": False,
                "tasks": [{"id": "task-1", "key": "approval", "assignee": None,
                           "owner": None, "delegation": None}]}
    def history(self, process_id): return []


def test_response_lost_after_start_reconciles_without_duplicate(api):
    client, module = api
    stub = EngineStub()
    module.app.state.flowable = stub
    assert client.post("/apps/packages", json=leave_bundle(), headers=ADMIN).status_code == 201
    stub.fail_after_start = True
    payload = {"payload": {"reason": "Annual leave", "days": 1}}
    auth = {**ALICE, "Idempotency-Key": "request-retried-after-timeout"}
    url = "/apps/packages/leave-request-bpmn/models/request/cases"
    failed = client.post(url, json=payload, headers=auth)
    assert failed.status_code == 503
    case_id = failed.json()["detail"]["case_id"]
    recovered = client.post(url, json=payload, headers=auth)
    assert recovered.status_code == 201
    assert recovered.json()["id"] == case_id
    assert stub.start_calls == 1
    detail = client.get(f"/apps/cases/{case_id}", headers=ALICE)
    assert detail.json()["bpmn"]["process_id"] == "engine-process"
    assert len(detail.json()["history"]) == 1
    wrong = client.get(f"/apps/cases/{case_id}", headers=headers("other", "tenant-b", "admin"))
    assert wrong.status_code == 404
    assert client.post(url, json={"payload": {"reason": "Different", "days": 2}}, headers=auth).status_code == 409


def test_uncertain_start_is_not_blindly_retried(api):
    client, module = api
    stub = EngineStub()
    module.app.state.flowable = stub
    assert client.post("/apps/packages", json=leave_bundle(), headers=ADMIN).status_code == 201
    stub.fail_before_start = True
    response = client.post("/apps/packages/leave-request-bpmn/models/request/cases",
                           json={"payload": {"reason": "Engine timeout", "days": 1}}, headers=ALICE)
    assert response.status_code == 503
    case_id = response.json()["detail"]["case_id"]
    for _ in range(2):
        assert client.get(f"/apps/cases/{case_id}", headers=ALICE).status_code == 503
    assert stub.start_calls == 1


def test_bpmn_policies_reject_self_approval_before_engine_write(api):
    client, module = api
    stub = EngineStub()
    module.app.state.flowable = stub
    assert client.post("/apps/packages", json=leave_bundle(), headers=ADMIN).status_code == 201
    creator = headers("alice", roles="citizen,leave_approver")
    case = client.post("/apps/packages/leave-request-bpmn/models/request/cases",
                       json={"payload": {"reason": "My leave", "days": 1}}, headers=creator).json()["id"]
    # Stub deliberately has no complete method: authorization must reject first.
    assert client.post(f"/apps/cases/{case}/actions/approve", headers=creator).status_code == 403


def test_decision_conditions_use_actions_rather_than_outcome_states():
    raw = leave_bundle()["workflows"]["leave"]
    bpmn.parse_spec(raw)
    raw["xml"] = raw["xml"].replace("decision == 'approve'", "decision == 'approved'")
    with pytest.raises(ValueError, match="declared task action"):
        bpmn.parse_spec(raw)
