# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Verify connection installation, scoping and revocation over a real Compose network."""

from uuid import uuid4

import smoke


def main():
    values = smoke.read_env()
    password = values["DEMO_CITIZEN_PASSWORD"]
    master = smoke.admin_token(values["KEYCLOAK_ADMIN_PASSWORD"])
    smoke.ensure_user(master, "dxos-connection-check", password, "admin", "demo")
    admin = smoke.token("dxos-connection-check", password, "dxos-cli")
    base = smoke.GATEWAY + "/api/connections/applications"
    manifest = {"format": "dxos.connection.v1", "id": "connection-demo", "name": "Acceptance connection",
                "version": "1.0.0", "scopes": ["records.read", "records.write"],
                "record_kinds": ["connection-demo-report"], "public_get": ["status"]}

    def call(method, url, token=admin, data=None, expected=200):
        code, result = smoke.request(method, url, token=token, data=data)
        return smoke.require(code, expected, result)

    installed = call("POST", base, data=manifest, expected=201)
    assert installed["enabled"]
    call("GET", smoke.GATEWAY + "/api/connection-demo/status", token=None)
    full = call("POST", base + "/connection-demo/credentials", data={"scopes": manifest["scopes"]}, expected=201)
    readonly = call("POST", base + "/connection-demo/credentials", data={"scopes": ["records.read"]}, expected=201)
    record = call("POST", smoke.GATEWAY + "/api/data/records", token=full["token"],
                  data={"kind": "connection-demo-report", "payload": {"acceptance": str(uuid4())}}, expected=201)
    call("GET", smoke.GATEWAY + "/api/data/records/" + record["id"], token=readonly["token"])
    call("POST", smoke.GATEWAY + "/api/data/records", token=readonly["token"],
         data={"kind": "connection-demo-report", "payload": {}}, expected=403)
    call("POST", smoke.GATEWAY + "/api/data/records", token=full["token"],
         data={"kind": "another-app", "payload": {}}, expected=403)
    call("POST", base + "/connection-demo/disable", data={})
    call("GET", smoke.GATEWAY + "/api/connection-demo/status", token=None, expected=410)
    call("GET", smoke.GATEWAY + "/api/data/records", token=full["token"], expected=403)
    call("POST", base + "/connection-demo/enable", data={})
    call("POST", base + "/connection-demo/credentials/" + full["id"] + "/revoke", data={})
    call("GET", smoke.GATEWAY + "/api/data/records", token=full["token"], expected=401)
    call("GET", smoke.GATEWAY + "/api/data/records/" + record["id"], token=readonly["token"])
    call("POST", base + "/connection-demo/credentials/" + readonly["id"] + "/revoke", data={})
    call("POST", base + "/connection-demo/disable", data={})
    print("PASS: live install, routing, scoped records, disable/enable and credential revocation")


if __name__ == "__main__":
    main()
