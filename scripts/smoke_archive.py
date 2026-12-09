# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Exercise signed hot/cold lineage over the real gateway and Compose services."""

from uuid import uuid4
import smoke


def main():
    values = smoke.read_env()
    password = values["DEMO_CITIZEN_PASSWORD"]
    master = smoke.admin_token(values["KEYCLOAK_ADMIN_PASSWORD"])
    smoke.ensure_user(master, "dxos-archive-check", password, "admin", "archive-check")
    admin = smoke.token("dxos-archive-check", password, "dxos-cli")

    def call(method, path, data=None, expected=200):
        code, body = smoke.request(method, smoke.GATEWAY + "/api/" + path, token=admin, data=data)
        return smoke.require(code, expected, body)

    record = call("POST", "data/records", {"kind": "archive-acceptance", "payload": {"run": str(uuid4())}}, 201)
    call("POST", "workflow/instances", {"definition_key": "report-handling", "reference_id": record["id"]}, 201)
    export = call("POST", "analytics/exports", expected=201)
    prefix = "analytics/exports/" + export["id"]
    assert call("GET", prefix + "/verify")["valid"]
    report = call("GET", prefix + "/report?group_by=stream")
    assert {row["value"] for row in report["groups"]} == {"data", "workflow"}
    rows = call("GET", prefix + "/events?resource_id=" + record["id"])
    assert rows and rows[0]["resource_type"] == "archive-acceptance"
    assert call("GET", "audit/verify")["valid"]
    code, _ = smoke.request("GET", smoke.GATEWAY + "/api/workflow/audit/_tenants", token=admin)
    assert code == 404
    print("PASS: PostgreSQL event chains, signed Parquet export, DuckDB drill-down and live checkpoint verification")


if __name__ == "__main__":
    main()
