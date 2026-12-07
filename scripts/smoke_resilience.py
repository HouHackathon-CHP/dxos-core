# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Stop/restart only named services of the isolated dxos-pnp-test project."""
import json
import subprocess
import time
from urllib.request import Request, urlopen

import smoke


def main():
    smoke.IDENTITY = "http://127.0.0.1:18081"
    smoke.GATEWAY = "http://127.0.0.1:18000"
    values = dict(line.strip().split("=", 1) for line in (smoke.ROOT / ".env.example").read_text().splitlines()
                  if line.strip() and not line.lstrip().startswith("#"))
    token = smoke.token("pnp-citizen", values["DEMO_CITIZEN_PASSWORD"], "dxos-cli")
    status, case = smoke.request("POST", f"{smoke.GATEWAY}/api/apps/packages/leave-request-bpmn/models/request/cases",
                                 token=token, data={"payload": {"reason": "Engine recovery drill", "days": 1}})
    smoke.require(status, 201, case)
    url = f"{smoke.GATEWAY}/api/apps/cases/{case['id']}"
    status, before = smoke.request("GET", url, token=token)
    smoke.require(status, 200, before)
    engine = "dxos-pnp-test-flowable-1"
    try:
        subprocess.run(["docker", "stop", engine], check=True, capture_output=True)
        status, result = smoke.request("GET", url, token=token)
        smoke.require(status, 503, result)
    finally:
        subprocess.run(["docker", "start", engine], check=True, capture_output=True)
    for _ in range(60):
        status, result = smoke.request("GET", url, token=token)
        if status == 200: break
        time.sleep(1)
    smoke.require(status, 200, result)
    if result["bpmn"]["process_id"] != before["bpmn"]["process_id"]:
        raise RuntimeError("Process changed after engine restart")
    scanner = "dxos-pnp-test-clamav-1"
    data, kind = smoke.multipart_file(b"Clean recovery test")
    try:
        subprocess.run(["docker", "stop", scanner], check=True, capture_output=True)
        status, result = smoke.request("POST", f"{smoke.GATEWAY}/api/data/objects", token=token, data=data, content_type=kind)
        smoke.require(status, 503, result)
    finally:
        subprocess.run(["docker", "start", scanner], check=True, capture_output=True)
    for _ in range(60):
        status, result = smoke.request("POST", f"{smoke.GATEWAY}/api/data/objects/scan", token=token, data=data, content_type=kind)
        if status == 200: break
        time.sleep(1)
    smoke.require(status, 200, result)
    print("PASS: engine restarted with same process ID; scanner outage rejected upload and recovered")


if __name__ == "__main__": main()
