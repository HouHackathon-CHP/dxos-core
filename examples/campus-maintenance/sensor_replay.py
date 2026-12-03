# SPDX-License-Identifier: Apache-2.0
"""Replay a synthetic projector temperature trace into the local campus demo."""

import argparse
import json

from demo import call, smoke


THRESHOLD_C = 70
READINGS = (
    ("2026-01-15T08:00:00Z", 54),
    ("2026-01-15T08:01:00Z", 63),
    ("2026-01-15T08:02:00Z", 72),
)


def replay(citizen, operator=None):
    _, definitions = call("GET", "workflow/definitions", citizen, 200)
    if not any(item["key"] == "campus-maintenance" for item in definitions):
        raise RuntimeError("Start the local stack with the campus-maintenance Compose overlay")

    trace = []
    for observed_at, value in READINGS:
        trace.append({"observed_at": observed_at, "value_c": value})
        if value >= THRESHOLD_C:
            break
    else:
        return {"mode": "synthetic_replay", "threshold_c": THRESHOLD_C, "record_created": False}

    lineage = {
        "mode": "synthetic_replay",
        "source": "fixture/projector-DEMO-P01/temperature",
        "threshold_c": THRESHOLD_C,
        "comparison": ">=",
        "readings_through_trigger": trace,
    }
    _, record = call("POST", "data/records", citizen, 201, {
        "kind": "equipment-fault",
        "payload": {"title": "Synthetic projector temperature alert", "asset": "DEMO-P01", "lineage": lineage},
    })
    _, stored = call("GET", f"data/records/{record['id']}", citizen, 200)
    if stored["payload"]["lineage"] != lineage:
        raise RuntimeError("Stored sensor lineage differs from the replay")

    _, instance = call("POST", "workflow/instances", citizen, 201, {
        "definition_key": "campus-maintenance", "reference_id": record["id"],
    })
    path = f"workflow/instances/{instance['id']}"
    action = f"{path}/actions/accept"
    denied, _ = call("POST", action, citizen, 403)
    expected = [("start", "reported")]
    if operator:
        call("POST", action, operator, 200)
        expected.append(("accept", "repairing"))
    _, detail = call("GET", path, citizen, 200)
    history = detail["history"]
    if (detail["reference_id"] != record["id"] or detail["state"] != expected[-1][1]
            or [(row["action"], row["to_state"]) for row in history] != expected):
        raise RuntimeError("Workflow history differs from the requested operator decision")
    return {
        **stored["payload"]["lineage"],
        "record_created": True,
        "workflow": detail["definition_key"],
        "state": detail["state"],
        "citizen_accept_http": denied,
        "timeline": [{k: row[k] for k in ("action", "to_state", "created_at")} for row in history],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accept", action="store_true", help="Accept this new ticket as the local demo operator")
    args = parser.parse_args()
    values = smoke.read_env()

    def login(role):
        prefix = f"DEMO_{role.upper()}"
        username = values.get(f"{prefix}_USERNAME", f"dxos-{role}")
        return smoke.token(username, values[f"{prefix}_PASSWORD"], "dxos-cli")

    citizen = login("citizen")
    operator = login("operator") if args.accept else None
    print(json.dumps(replay(citizen, operator), indent=2))


if __name__ == "__main__":
    main()
