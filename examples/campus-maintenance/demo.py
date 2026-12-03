# SPDX-License-Identifier: Apache-2.0
"""Run two workflow instances against the local DX-OS Gateway. Emit JSON evidence."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import smoke


def call(method, path, token, expected_status, data=None):
    status, result = smoke.request(method, f"{smoke.GATEWAY}/api/{path}", token=token, data=data)
    if status != expected_status:
        raise RuntimeError(f"{method} {path} returned HTTP {status}, expected {expected_status}")
    return status, result


def run_case(key, kind, payload, initial, steps, citizen, operator, outsider):
    _, record = call("POST", "data/records", citizen, 201, {"kind": kind, "payload": payload})
    record_path = f"data/records/{record['id']}"
    _, instance = call("POST", "workflow/instances", citizen, 201, {
        "definition_key": key, "reference_id": record["id"],
    })
    path = f"workflow/instances/{instance['id']}"
    if instance["state"] != initial:
        raise RuntimeError(f"{key} started in an unexpected state")

    first_action = f"{path}/actions/{steps[0][0]}"
    checks = {}
    checks["other_tenant_read_record"], _ = call("GET", record_path, outsider, 404)
    checks["other_tenant_read_workflow"], _ = call("GET", path, outsider, 404)
    checks["other_tenant_act"], _ = call("POST", first_action, outsider, 404)
    checks["same_tenant_citizen_act"], _ = call("POST", first_action, citizen, 403)

    expected_history = [("start", None, initial)]
    previous = initial
    for action, next_state in steps:
        _, updated = call("POST", f"{path}/actions/{action}", operator, 200)
        if updated["state"] != next_state:
            raise RuntimeError(f"{key} reached an unexpected state after {action}")
        expected_history.append((action, previous, next_state))
        previous = next_state

    _, detail = call("GET", path, citizen, 200)
    if (detail["definition_key"], detail["reference_id"], detail["state"]) != (key, record["id"], previous):
        raise RuntimeError(f"{key} final instance does not match the submitted record and state")
    history = detail["history"]
    if [(e["action"], e["from_state"], e["to_state"]) for e in history] != expected_history:
        raise RuntimeError(f"{key} server history differs from the demonstrated path")
    return {
        "workflow": key,
        "access_checks_http": checks,
        "timeline": [
            {field: event[field] for field in ("action", "from_state", "to_state", "created_at")}
            for event in history
        ],
    }


def run(citizen, operator, outsider):
    _, definitions = call("GET", "workflow/definitions", citizen, 200)
    keys = {definition["key"] for definition in definitions}
    if not {"report-handling", "campus-maintenance"}.issubset(keys):
        raise RuntimeError("Start the local stack with the campus-maintenance Compose overlay")
    return {"cases": [
        run_case("report-handling", "environment-report", {"title": "Blocked drain near the park"},
                 "submitted", [("triage", "triaged"), ("assign", "assigned"), ("resolve", "resolved")],
                 citizen, operator, outsider),
        run_case("campus-maintenance", "equipment-fault", {"title": "Projector loses signal", "asset": "DEMO-P01"},
                 "reported", [("accept", "repairing"), ("bench_test", "testing"), ("test_failed", "repairing"),
                              ("bench_test", "testing"), ("test_passed", "back_in_service")],
                 citizen, operator, outsider),
    ]}


def main():
    values = smoke.read_env()
    tokens = []
    for role in ("citizen", "operator", "outsider"):
        prefix = f"DEMO_{role.upper()}"
        username = values.get(f"{prefix}_USERNAME", f"dxos-{role}")
        tokens.append(smoke.token(username, values[f"{prefix}_PASSWORD"], "dxos-cli"))
    print(json.dumps(run(*tokens), indent=2))


if __name__ == "__main__":
    main()
