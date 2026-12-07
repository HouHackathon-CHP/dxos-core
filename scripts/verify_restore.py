# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Compare user-visible records and attachments against the isolated restore drill."""

import hashlib
import time
import smoke


def main():
    values = dict(line.strip().split("=", 1) for line in (smoke.ROOT / ".env.example").read_text().splitlines()
                  if line.strip() and not line.lstrip().startswith("#"))
    password = values["DEMO_CITIZEN_PASSWORD"]
    snapshots = []
    for port in (18000, 19000):
        smoke.IDENTITY = f"http://127.0.0.1:{18081 if port == 18000 else 19081}"
        smoke.wait_for(f"{smoke.IDENTITY}/realms/dxos/.well-known/openid-configuration")
        token = smoke.token("pnp-citizen", password, "dxos-cli")
        base = f"http://127.0.0.1:{port}"
        def get(path):
            status, value = smoke.request("GET", base + path, token=token)
            return smoke.require(status, 200, value)
        for _ in range(60):
            status, reports = smoke.request("GET", base + "/api/opencity/reports", token=token)
            if status == 200: break
            time.sleep(1)
        smoke.require(status, 200, reports)
        cases = get("/api/apps/cases?limit=200")
        snapshots.append({"reports": {r["id"]: r for r in reports}, "cases": {c["id"]: c for c in cases}, "token": token, "base": base})
    source, target = snapshots
    # The source may have accepted new requests after this point-in-time backup.
    if not set(target["reports"]) <= set(source["reports"]) or not set(target["cases"]) <= set(source["cases"]):
        raise RuntimeError("Restored IDs do not correspond to the source")
    selected = next(r for r in target["reports"].values() if r["attachment_ids"])
    file_id = selected["attachment_ids"][0]
    blobs = []
    for snapshot in snapshots:
        status, blob = smoke.request("GET", f"{snapshot['base']}/api/opencity/reports/{selected['id']}/attachments/{file_id}", token=snapshot["token"])
        smoke.require(status, 200, blob)
        blobs.append(hashlib.sha256(blob).hexdigest())
    if blobs[0] != blobs[1]: raise RuntimeError("Attachment changed during restore")
    for report_id, restored in target["reports"].items():
        original = source["reports"][report_id]
        if any(original[key] != restored[key] for key in ("assigned_unit", "accepted_at", "due_at", "attachment_ids")):
            raise RuntimeError("SQLite routing/attachment metadata changed during restore")
    for key in target["cases"]:
        source_case = source["cases"][key]
        if source_case["payload"] != target["cases"][key]["payload"] or source_case["version"] != target["cases"][key]["version"]:
            raise RuntimeError("Case data/version changed during restore")
    case_id = next(c["id"] for c in target["cases"].values() if c["package"].endswith("-bpmn"))
    process_ids = []
    for snapshot in snapshots:
        code, detail = smoke.request("GET", f"{snapshot['base']}/api/apps/cases/{case_id}", token=snapshot["token"])
        smoke.require(code, 200, detail)
        process_ids.append(detail["bpmn"]["process_id"])
    if process_ids[0] != process_ids[1]: raise RuntimeError("BPMN process ID changed during restore")
    print(f"PASS: restored {len(target['reports'])} visible reports and {len(target['cases'])} cases; attachment SHA256 matches")


if __name__ == "__main__": main()
