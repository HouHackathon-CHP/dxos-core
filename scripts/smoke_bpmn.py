# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Exercise real BPMN on the isolated localhost:18000 test stack."""

import base64
import copy
import json
import time

import smoke
import smoke_packages
from packages import load_bundle


def main():
    smoke_packages.main()
    values = dict(line.strip().split("=", 1) for line in (smoke.ROOT / ".env.example").read_text().splitlines()
                  if line.strip() and not line.lstrip().startswith("#"))
    password = values["DEMO_CITIZEN_PASSWORD"]
    master = smoke.admin_token(values["KEYCLOAK_ADMIN_PASSWORD"])
    code, result = smoke.request("POST", f"{smoke.IDENTITY}/admin/realms/dxos/roles", token=master,
                                 data={"name": "repairs_supervisor"})
    if code not in (201, 409):
        smoke.require(code, 201, result)
    accounts = {"admin": ("pnp-admin", "admin"), "citizen": ("pnp-citizen", "citizen"),
                "repair": ("pnp-repair", "repairs_operator"), "delegate": ("pnp-delegate", "repairs_operator"),
                "supervisor": ("pnp-supervisor", "repairs_supervisor"),
                "approver": ("pnp-approver", "leave_approver")}
    tokens = {}
    for name, (username, role) in accounts.items():
        smoke.ensure_user(smoke.admin_token(values["KEYCLOAK_ADMIN_PASSWORD"]), username, password, role, "pnp")
        tokens[name] = smoke.token(username, password, "dxos-cli")

    def call(method, path, who="citizen", data=None, expected=200):
        code, result = smoke.request(method, f"{smoke.GATEWAY}/api/apps{path}", token=tokens[who], data=data)
        return smoke.require(code, expected, result)

    repair_bundle = load_bundle(smoke.ROOT / "packages/equipment-repair-bpmn")
    leave_bundle = load_bundle(smoke.ROOT / "packages/leave-request-bpmn")
    for content in (repair_bundle, leave_bundle):
        for attempt in range(40):
            code, result = smoke.request("POST", f"{smoke.GATEWAY}/api/apps/packages", token=tokens["admin"], data=content)
            if code != 503:
                smoke.require(code, 201, result)
                break
            time.sleep(1)
        else:
            raise RuntimeError("Flowable did not become ready")
    # Register delegate's tenant and current model roles before assignment.
    call("GET", "/packages", "delegate")
    delegate_claims = json.loads(base64.urlsafe_b64decode(tokens["delegate"].split(".")[1] + "=="))
    payload = {"payload": {"equipment": "Laptop", "description": "BPMN parallel/delegation test"}}
    case = call("POST", "/packages/equipment-repair-bpmn/models/request/cases", data=payload, expected=201)["id"]
    call("POST", f"/cases/{case}/actions/assign", expected=403)
    result = call("POST", f"/cases/{case}/actions/assign", "repair")
    if len(result["bpmn"]["tasks"]) != 2:
        raise RuntimeError("Parallel split did not create two active tasks")
    technical = next(t for t in result["bpmn"]["tasks"] if t["key"] == "technical")["id"]
    call("POST", f"/cases/{case}/tasks/{technical}/delegate", "repair", {"user": delegate_claims["sub"]})
    call("POST", f"/cases/{case}/actions/technical", "repair", expected=403)
    call("POST", f"/cases/{case}/tasks/{technical}/resolve", "delegate")
    call("POST", f"/cases/{case}/actions/technical", "repair")
    call("POST", f"/cases/{case}/actions/resolve", "repair", expected=409)
    call("POST", f"/cases/{case}/actions/safety", "supervisor")
    result = call("POST", f"/cases/{case}/actions/resolve", "repair")
    if not result["bpmn"]["completed"] or result["state"] != "resolved":
        raise RuntimeError("Parallel join did not complete correctly")
    for decision in ("approve", "reject"):
        leave = call("POST", "/packages/leave-request-bpmn/models/request/cases", data={
            "payload": {"reason": "Annual leave", "days": 2}}, expected=201)["id"]
        result = call("POST", f"/cases/{leave}/actions/{decision}", "approver")
        if not result["bpmn"]["completed"]:
            raise RuntimeError("Exclusive decision failed")
    old_case = call("POST", "/packages/leave-request-bpmn/models/request/cases", data={
        "payload": {"reason": "Pin this version", "days": 1}}, expected=201)["id"]
    upgraded = copy.deepcopy(leave_bundle)
    upgraded["manifest"]["version"] = "1.1.0"
    upgraded["workflows"]["leave"]["tasks"]["approval"]["state"] = "awaiting_review"
    call("POST", "/packages", "admin", upgraded, 201)
    new_case = call("POST", "/packages/leave-request-bpmn/models/request/cases", data={
        "payload": {"reason": "Use the new version", "days": 1}}, expected=201)["id"]
    old_detail = call("GET", f"/cases/{old_case}")
    new_detail = call("GET", f"/cases/{new_case}")
    if old_detail["state"] != "submitted" or new_detail["state"] != "awaiting_review":
        raise RuntimeError("BPMN package version pinning failed")
    call("POST", f"/cases/{old_case}/actions/approve", "approver")
    call("POST", f"/cases/{new_case}/actions/approve", "approver")
    call("POST", "/packages", "admin", leave_bundle, 201)
    own_leave = call("POST", "/packages/leave-request-bpmn/models/request/cases", "approver", {
        "payload": {"reason": "Self-approval must be blocked", "days": 1}}, 201)["id"]
    call("POST", f"/cases/{own_leave}/actions/approve", "approver", expected=403)
    # Same BPMN, short SLA only for the dedicated integration test package.
    sla = copy.deepcopy(repair_bundle)
    sla["manifest"]["id"] = "repair-sla-test"
    sla["workflows"]["repair"]["xml"] = sla["workflows"]["repair"]["xml"].replace("PT30S", "PT2S")
    call("POST", "/packages", "admin", sla, 201)
    overdue = call("POST", "/packages/repair-sla-test/models/request/cases", data=payload, expected=201)["id"]
    for action, who in (("assign", "repair"), ("technical", "repair"), ("safety", "supervisor")):
        call("POST", f"/cases/{overdue}/actions/{action}", who)
    for _ in range(60):
        result = call("GET", f"/cases/{overdue}")
        if result["state"] == "escalated":
            break
        time.sleep(1)
    else:
        raise RuntimeError("BPMN timer did not escalate within 60 seconds")
    call("POST", f"/cases/{overdue}/actions/resolve", "repair", expected=409)
    call("POST", f"/cases/{overdue}/actions/resolve_overdue", "supervisor")
    print("PASS: real Flowable BPMN parallel split/join, exclusive decisions, delegation, no self-approval and timer escalation")


if __name__ == "__main__":
    main()
