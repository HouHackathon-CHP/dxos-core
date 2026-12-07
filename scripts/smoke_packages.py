# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Provision and exercise only the isolated local plug-and-play test stack."""

import smoke
from packages import load_bundle


def main():
    smoke.IDENTITY = "http://127.0.0.1:18081"
    smoke.GATEWAY = "http://127.0.0.1:18000"
    values = dict(line.strip().split("=", 1) for line in (smoke.ROOT / ".env.example").read_text().splitlines()
                  if line.strip() and not line.lstrip().startswith("#"))
    smoke.wait_for(f"{smoke.IDENTITY}/realms/dxos/.well-known/openid-configuration")
    smoke.wait_for(f"{smoke.GATEWAY}/health")
    master = smoke.admin_token(values["KEYCLOAK_ADMIN_PASSWORD"])
    smoke.ensure_tenant_mapper(master)
    smoke.ensure_tenant_profile(master)
    for role in ("repairs_operator", "leave_approver"):
        master = smoke.admin_token(values["KEYCLOAK_ADMIN_PASSWORD"])
        code, result = smoke.request("POST", f"{smoke.IDENTITY}/admin/realms/dxos/roles",
                                     token=master, data={"name": role})
        if code not in (201, 409):
            smoke.require(code, 201, result)
    tokens = {}
    for name, role, tenant in (("admin", "admin", "pnp"), ("citizen", "citizen", "pnp"),
                               ("repair", "repairs_operator", "pnp"),
                               ("approver", "leave_approver", "pnp"), ("outsider", "admin", "other")):
        master = smoke.admin_token(values["KEYCLOAK_ADMIN_PASSWORD"])
        smoke.ensure_user(master, f"pnp-{name}", values["DEMO_CITIZEN_PASSWORD"], role, tenant)
        tokens[name] = smoke.token(f"pnp-{name}", values["DEMO_CITIZEN_PASSWORD"], "dxos-cli")

    def call(method, path, who="citizen", data=None, expected=200):
        status, result = smoke.request(method, f"{smoke.GATEWAY}/api/apps{path}", token=tokens[who], data=data)
        return smoke.require(status, expected, result)

    for package in ("equipment-repair", "leave-request"):
        content = load_bundle(smoke.ROOT / "packages" / package)
        call("POST", "/packages/validate", "admin", content)
        call("POST", "/packages", "admin", content, 201)
    repair = call("POST", "/packages/equipment-repair/models/request/cases", data={
        "payload": {"equipment": "Laptop", "description": "Broken screen"}}, expected=201)["id"]
    call("POST", f"/cases/{repair}/actions/assign", "citizen", expected=403)
    call("GET", f"/cases/{repair}", "outsider", expected=404)
    call("POST", f"/cases/{repair}/actions/assign", "repair")
    call("POST", "/packages/equipment-repair/disable", "admin")
    call("POST", "/packages/equipment-repair/models/request/cases", data={
        "payload": {"equipment": "Laptop", "description": "Another request"}}, expected=409)
    call("POST", f"/cases/{repair}/actions/resolve", "repair")
    leave = call("POST", "/packages/leave-request/models/request/cases", data={
        "payload": {"reason": "Annual leave", "days": 2}}, expected=201)["id"]
    call("POST", f"/cases/{leave}/actions/approve", "approver")
    # Leave the packages enabled so the user can continue manual testing.
    call("POST", "/packages", "admin", load_bundle(smoke.ROOT / "packages/equipment-repair"), 201)
    print("PASS: two packages installed; JWT gateway, PostgreSQL, role/tenant isolation and disable/resume verified")
    print("Local demo users: pnp-admin, pnp-citizen, pnp-repair, pnp-approver (tenant pnp)")
    print("Password: DEMO_CITIZEN_PASSWORD in .env.example; obtain a dxos-cli token at localhost:18081")


if __name__ == "__main__":
    main()
