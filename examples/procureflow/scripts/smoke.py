# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""End-to-end acceptance against an unmodified running Core; no OpenCity services."""

import argparse
import copy
import json
from pathlib import Path
import subprocess
import time
from uuid import uuid4

from build_bundle import ROOT, bundle
from core_http import read_env, request, require, token
from demo import ACCOUNTS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-source", type=Path, default=ROOT.parents[1])
    parser.add_argument("--compose-project")
    args = parser.parse_args()
    before_source = subprocess.check_output(["git", "status", "--porcelain"], cwd=args.core_source) if args.core_source else None
    def containers():
        ids = subprocess.check_output(["docker", "ps", "-q", "--filter", "label=com.docker.compose.project=" + args.compose_project]).decode().split()
        result = json.loads(subprocess.check_output(["docker", "inspect", *ids]))
        assert not any("opencity" in item["Name"] for item in result)
        return sorted((item["Id"], item["State"]["StartedAt"]) for item in result)
    before_containers = containers() if args.compose_project else None
    values = read_env(ACCOUNTS)
    tokens = {actor: token(values["IDENTITY_URL"], values[actor + "_USERNAME"], values[actor + "_PASSWORD"])
              for actor in ("ADMIN", "REQUESTER", "FINANCE", "APPROVER", "BUYER", "OUTSIDER")}

    def call(method, path, who="ADMIN", body=None, expected=200, headers=None):
        status, result = request(method, values["GATEWAY_URL"] + "/api/" + path, body, tokens[who], headers)
        return require(status, expected, result)
    original = bundle()
    for attempt in range(50):
        status, result = request("POST", values["GATEWAY_URL"] + "/api/apps/packages", original, tokens["ADMIN"])
        if status != 503:
            require(status, 201, result)
            break
        time.sleep(2)
    else:
        raise RuntimeError("Workflow engine did not become ready")
    payload = {"item": "Máy tính phục vụ phòng đào tạo · CI fixture", "department": "Phòng đào tạo", "quantity": "5",
               "budget_band": "20–100 triệu đồng", "reason": "Thay thiết bị hỏng cho phòng thực hành"}
    create = "apps/packages/procurement/models/request/cases"
    retry_key = {"Idempotency-Key": str(uuid4())}
    first = call("POST", create, "REQUESTER", {"payload": payload}, 201, retry_key)
    again = call("POST", create, "REQUESTER", {"payload": payload}, 201, retry_key)
    assert first["id"] == again["id"]
    case = "apps/cases/" + first["id"]
    assert first["state"] == "budget_review"
    call("GET", case, "OUTSIDER", expected=404)
    call("POST", case + "/actions/budget_approve", "REQUESTER", expected=403)
    assert call("POST", case + "/actions/budget_approve", "FINANCE")["state"] == "approval"
    call("POST", case + "/actions/approve", "BUYER", expected=403)
    assert call("POST", case + "/actions/approve", "APPROVER")["state"] == "purchasing"
    call("PATCH", case, "BUYER", {"payload": {**payload, "supplier": "Nhà cung cấp minh họa", "delivery_notes": "Đã nhận đủ 5 máy"}})
    assert call("POST", case + "/actions/purchase", "BUYER")["state"] == "acceptance"
    assert call("POST", case + "/actions/accept", "APPROVER")["state"] == "completed"
    detail = call("GET", case)
    assert detail["bpmn"]["completed"]
    assert {"create", "budget_approve", "approve", "purchase", "accept", "update"}.issubset({e["action"] for e in detail["history"]})
    rejected = call("POST", create, "REQUESTER", {"payload": payload}, 201)
    assert call("POST", "apps/cases/" + rejected["id"] + "/actions/budget_reject", "FINANCE")["state"] == "rejected"
    call("POST", "apps/packages/procurement/disable")
    call("POST", create, "REQUESTER", {"payload": payload}, 409)
    assert call("GET", case, "REQUESTER")["bpmn"]["completed"]
    call("POST", "apps/packages", body=original, expected=201)
    # Upgrade only package metadata/XML, keep old cases pinned to their revision.
    timed = copy.deepcopy(original)
    timed["manifest"]["version"] = "1.0.1"
    timed["workflows"]["purchase"]["xml"] = timed["workflows"]["purchase"]["xml"].replace("PT48H", "PT5S")
    call("POST", "apps/packages", body=timed, expected=201)
    waiting = call("POST", create, "REQUESTER", {"payload": payload}, 201)
    assert waiting["version"] == "1.0.1" and call("GET", case)["version"] == "1.0.0"
    path = "apps/cases/" + waiting["id"]
    call("POST", path + "/actions/budget_approve", "FINANCE")
    call("POST", path + "/actions/approve", "APPROVER")
    for attempt in range(40):
        if call("GET", path)["state"] == "overdue":
            break
        time.sleep(1)
    else:
        raise RuntimeError("BPMN timer did not escalate the purchase")
    call("POST", path + "/actions/close_overdue", "BUYER", expected=403)
    assert call("POST", path + "/actions/close_overdue", "APPROVER")["state"] == "completed"
    call("POST", "apps/packages", body=original, expected=201)
    archived = call("POST", "analytics/exports", expected=201)
    assert call("GET", "analytics/exports/" + archived["id"] + "/verify")["valid"]
    events = call("GET", "analytics/exports/" + archived["id"] + "/events?resource_id=" + first["id"])
    assert {"create", "budget_approve", "approve", "purchase", "accept"}.issubset({e["action"] for e in events})
    if args.core_source:
        assert subprocess.check_output(["git", "status", "--porcelain"], cwd=args.core_source) == before_source, "Core source was modified"
    if args.compose_project:
        assert containers() == before_containers, "Core containers restarted during package lifecycle"
    print("PASS: install, role/tenant isolation, idempotent start, purchase lifecycle, rejection, disable/reinstall, pinned upgrade, SLA timer and signed archive")
    print("PASS: no OpenCity service, no Core source edit and no Core container restart")


if __name__ == "__main__":
    main()
