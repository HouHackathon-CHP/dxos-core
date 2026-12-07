# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""OpenCity report compatibility + real ClamAV + BPMN on the isolated stack."""

import base64
import json
import time
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from urllib.parse import urlencode

import smoke
import smoke_bpmn

EICAR = b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jfZkAAAAASUVORK5CYII=")


def multipart(fields, photo=None):
    boundary = "dxos" + uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    if photo is not None:
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="photo.png"\r\nContent-Type: image/png\r\n\r\n'.encode() + photo + b"\r\n")
    return b"".join(parts) + f"--{boundary}--\r\n".encode(), f"multipart/form-data; boundary={boundary}"


def main():
    smoke_bpmn.main()
    values = dict(line.strip().split("=", 1) for line in (smoke.ROOT / ".env.example").read_text().splitlines()
                  if line.strip() and not line.lstrip().startswith("#"))
    master = smoke.admin_token(values["KEYCLOAK_ADMIN_PASSWORD"])
    # Enable the browser client on the isolated UI origin, preserving existing URIs.
    status, clients = smoke.request("GET", f"{smoke.IDENTITY}/admin/realms/dxos/clients?clientId=dxos-web", token=master)
    smoke.require(status, 200, clients)
    browser = clients[0]
    browser["redirectUris"] = sorted(set(browser.get("redirectUris", []) + ["http://localhost:18300/*", "http://localhost:19300/*"]))
    browser["webOrigins"] = sorted(set(browser.get("webOrigins", []) + ["http://localhost:18300", "http://localhost:19300"]))
    smoke.require(smoke.request("PUT", f"{smoke.IDENTITY}/admin/realms/dxos/clients/{browser['id']}", token=master, data=browser)[0], 204, {})
    profile_url = f"{smoke.IDENTITY}/admin/realms/dxos/users/profile"
    status, profile = smoke.request("GET", profile_url, token=master)
    smoke.require(status, 200, profile)
    if not any(a["name"] == "unit_id" for a in profile["attributes"]):
        profile["attributes"].append({"name": "unit_id", "permissions": {"view": ["admin", "user"], "edit": ["admin"]}})
        smoke.require(smoke.request("PUT", profile_url, token=master, data=profile)[0], 200, {})
    for username, role in (("pnp-dispatcher", "reports_dispatcher"), ("pnp-unit", "reports_operator")):
        smoke.ensure_user(master, username, values["DEMO_CITIZEN_PASSWORD"], role, "pnp")
    status, users = smoke.request("GET", f"{smoke.IDENTITY}/admin/realms/dxos/users?{urlencode({'username':'pnp-unit','exact':'true'})}", token=master)
    smoke.require(status, 200, users)
    unit_user = users[0]
    unit_user["attributes"] = {"tenant_id": ["pnp"], "unit_id": ["infrastructure"]}
    smoke.require(smoke.request("PUT", f"{smoke.IDENTITY}/admin/realms/dxos/users/{unit_user['id']}", token=master,
                  data=unit_user)[0], 204, {})
    tokens = {key: smoke.token(name, values["DEMO_CITIZEN_PASSWORD"], "dxos-cli")
              for key,name in (("citizen","pnp-citizen"),("dispatcher","pnp-dispatcher"),("unit","pnp-unit"))}
    def call(method, path, who="citizen", data=None, expected=200):
        status, value = smoke.request(method, f"{smoke.GATEWAY}/api/opencity{path}", token=tokens[who], data=data)
        return smoke.require(status, expected, value)
    clean_body, kind = smoke.multipart_file(PNG, "clean.png")
    for _ in range(90):
        status, response = smoke.request("POST", f"{smoke.GATEWAY}/api/data/objects/scan", token=tokens["citizen"], data=clean_body, content_type=kind)
        if status == 200: break
        time.sleep(1)
    else: raise RuntimeError("ClamAV did not become ready")
    malware_body, kind = smoke.multipart_file(EICAR, "antivirus-test.txt")
    status, response = smoke.request("POST", f"{smoke.GATEWAY}/api/data/objects", token=tokens["citizen"], data=malware_body, content_type=kind)
    smoke.require(status, 422, response)
    fields = {"title": "Đèn đường bị hỏng cần sửa chữa", "description": "Đèn đường trước ngõ không hoạt động trong nhiều ngày, cần đơn vị kiểm tra sửa chữa.", "category": "Hạ tầng", "address": "Ngõ kiểm thử OpenCity"}
    count_before = len(call("GET", "/reports"))
    body, kind = multipart(fields, EICAR)
    status, result = smoke.request("POST", f"{smoke.GATEWAY}/api/opencity/reports", token=tokens["citizen"], data=body, content_type=kind)
    smoke.require(status, 422, result)
    if len(call("GET", "/reports")) != count_before: raise RuntimeError("Malware preflight created a report")
    body, kind = multipart(fields, PNG)
    status, report = smoke.request("POST", f"{smoke.GATEWAY}/api/opencity/reports", token=tokens["citizen"], data=body, content_type=kind)
    smoke.require(status, 201, report)
    if report["workflow_engine"] != "flowable" or not report["attachment_ids"]: raise RuntimeError("Report did not use BPMN and scanned attachment")
    report_id = report["id"]
    call("POST", f"/reports/{report_id}/dispatch", "dispatcher", {"unit_id": "infrastructure", "due_at": (datetime.now(timezone.utc)+timedelta(seconds=4)).isoformat(), "note": "Kiểm thử SLA theo hạn phân công"})
    call("POST", f"/reports/{report_id}/accept", "unit")
    for _ in range(60):
        detail = call("GET", f"/reports/{report_id}")
        if detail["sla_escalated"]: break
        time.sleep(1)
    else: raise RuntimeError("OpenCity deadline was not reflected by the BPMN timer")
    result = call("POST", f"/reports/{report_id}/actions/resolve", "unit")
    if result["state"] != "resolved": raise RuntimeError("Existing report API did not complete BPMN")
    print(f"PASS: EICAR blocked at storage; invalid image blocked before report creation; OpenCity report -> BPMN -> actual deadline escalation -> resolved; report={report_id}")


if __name__ == "__main__":
    main()
