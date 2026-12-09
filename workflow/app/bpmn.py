# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Restricted BPMN package grammar and authenticated Flowable REST adapter."""

import base64
import hashlib
import json
import os
import re
import xml.etree.ElementTree as ET
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen
from uuid import uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

BPMN = "http://www.omg.org/spec/BPMN/20100524/MODEL"
IDENTIFIER = r"[a-z][a-z0-9_-]{0,63}"


class TaskPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    state: str = Field(pattern=f"^{IDENTIFIER}$")
    roles: list[str] = Field(min_length=1)
    actions: dict[str, str] = Field(min_length=1)
    different_from_starter: bool = False


class BpmnSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    engine: str = Field(pattern="^flowable$")
    xml: str = Field(min_length=1, max_length=200000)
    tasks: dict[str, TaskPolicy] = Field(min_length=1, max_length=100)

    @field_validator("xml")
    @classmethod
    def normalize_newlines(cls, value):
        return value.replace("\r\n", "\n").replace("\r", "\n")


def parse_spec(raw):
    spec = BpmnSpec.model_validate(raw)
    if re.search(r"<!DOCTYPE|<!ENTITY", spec.xml, re.I):
        raise ValueError("DTD and entities are not allowed")
    try:
        root = ET.fromstring(spec.xml)
    except ET.ParseError as exc:
        raise ValueError("Invalid BPMN XML") from exc
    allowed = {"definitions", "process", "startEvent", "endEvent", "userTask", "sequenceFlow",
               "parallelGateway", "exclusiveGateway", "boundaryEvent", "intermediateCatchEvent",
               "timerEventDefinition", "timeDuration", "timeDate", "conditionExpression", "incoming", "outgoing", "documentation"}
    attributes = {"id", "name", "targetNamespace", "isExecutable", "sourceRef", "targetRef", "default",
                  "attachedToRef", "cancelActivity", "gatewayDirection", "type"}
    nodes = {}
    for item in root.iter():
        if not item.tag.startswith("{" + BPMN + "}") or item.tag.split("}")[-1] not in allowed:
            raise ValueError("Unsupported BPMN element; scripts, services and extensions are disabled")
        tag = item.tag.split("}")[-1]
        for key, value in item.attrib.items():
            if key.startswith("{") and key != "{http://www.w3.org/2001/XMLSchema-instance}type":
                raise ValueError("BPMN extension attributes are disabled")
            if key.split("}")[-1] not in attributes or "${" in value or "#{" in value:
                raise ValueError("Unsupported BPMN attribute")
        if item.get("id"):
            key = item.get("id")
            if key in nodes or not re.fullmatch(IDENTIFIER, key):
                raise ValueError("BPMN IDs must be unique valid identifiers")
            nodes[key] = item
        text = (item.text or "").strip()
        if tag == "conditionExpression":
            if not re.fullmatch(r"\$\{decision == '[a-z][a-z0-9_-]{0,63}'\}", text):
                raise ValueError("Only decision equality conditions are allowed")
        elif tag == "timeDate" and text == "${dxos_due}":
            pass
        elif "${" in text or "#{" in text:
            raise ValueError("Expressions are only allowed in sequence-flow conditions")
        if tag == "timeDuration" and not re.fullmatch(r"P(?:[1-9][0-9]*D)?(?:T(?:[1-9][0-9]*H)?(?:[1-9][0-9]*M)?(?:[1-9][0-9]*S)?)?", text):
            raise ValueError("Use a positive constant ISO-8601 timer duration")
        if tag == "timeDuration" and text in {"P", "PT"}:
            raise ValueError("Timer duration cannot be empty")
    processes = root.findall(f"{{{BPMN}}}process")
    if root.tag != f"{{{BPMN}}}definitions" or len(processes) != 1:
        raise ValueError("Package must contain exactly one BPMN process")
    process = processes[0]
    if len(process.findall(f"{{{BPMN}}}startEvent")) != 1 or not process.findall(f"{{{BPMN}}}endEvent"):
        raise ValueError("A process needs one start event and at least one end event")
    tasks = {t.get("id") for t in process.findall(f"{{{BPMN}}}userTask")}
    if tasks != set(spec.tasks):
        raise ValueError("Every BPMN user task needs exactly one task policy")
    for key, policy in spec.tasks.items():
        for value in [key, *policy.actions, *policy.actions.values()]:
            if not re.fullmatch(IDENTIFIER, value):
                raise ValueError("Invalid task/action/outcome identifier")
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", role) for role in policy.roles):
            raise ValueError("Invalid task role")
    actions = {action for policy in spec.tasks.values() for action in policy.actions}
    for condition in process.iter(f"{{{BPMN}}}conditionExpression"):
        match = re.fullmatch(r"\$\{decision == '([a-z][a-z0-9_-]{0,63})'\}", (condition.text or "").strip())
        if not match or match[1] not in actions:
            raise ValueError("A decision condition must reference a declared task action, not its outcome state")
    for flow in process.findall(f"{{{BPMN}}}sequenceFlow"):
        if flow.get("sourceRef") not in nodes or flow.get("targetRef") not in nodes:
            raise ValueError("Sequence flow references an unknown node")
    for boundary in process.findall(f"{{{BPMN}}}boundaryEvent"):
        if boundary.get("attachedToRef") not in tasks:
            raise ValueError("Boundary timer must attach to a user task")
    return spec, root, process


class Flowable:
    def __init__(self):
        self.url = os.getenv("FLOWABLE_URL", "").rstrip("/")
        credentials = f"{os.getenv('FLOWABLE_USERNAME', 'dxos-engine')}:{os.getenv('FLOWABLE_PASSWORD', '')}"
        self.authorization = "Basic " + base64.b64encode(credentials.encode()).decode()

    def request(self, method, path, *, data=None, raw=None, content_type=None):
        if not self.url:
            raise HTTPException(503, detail="Flowable is not configured")
        body = json.dumps(data).encode() if data is not None else raw
        headers = {"Authorization": self.authorization}
        if body is not None:
            headers["Content-Type"] = content_type or "application/json"
        try:
            with urlopen(Request(self.url + "/" + path, data=body, headers=headers, method=method), timeout=8) as response:
                content = response.read()
                return json.loads(content) if content else None
        except HTTPError as exc:
            code = 409 if exc.code in {404, 409} else (422 if exc.code == 400 else 503)
            raise HTTPException(code, detail="Flowable rejected the operation" if code != 503 else "Flowable unavailable") from exc
        except (URLError, OSError, ValueError) as exc:
            raise HTTPException(503, detail="Flowable unavailable; operation may require reconciliation") from exc

    def query(self, path, **params):
        return self.request("GET", path + "?" + urlencode({**params, "size": 1000}))["data"]

    def deploy(self, tenant, package, version, key, raw):
        spec, root, process = parse_spec(raw)
        digest = hashlib.sha256(json.dumps([tenant, package, version, key, spec.model_dump()], sort_keys=True).encode()).hexdigest()
        process_key = "dxos_" + digest
        existing = self.query("repository/process-definitions", key=process_key, tenantId=tenant)
        if existing:
            return existing[0]["id"]
        process.set("id", process_key)
        boundary = "dxos" + uuid4().hex
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="tenantId"\r\n\r\n{tenant}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="{process_key}"; filename="process.bpmn20.xml"\r\n'
                'Content-Type: application/xml\r\n\r\n').encode() + ET.tostring(root, encoding="utf-8") + f"\r\n--{boundary}--\r\n".encode()
        deployed = self.request("POST", "repository/deployments", raw=body, content_type=f"multipart/form-data; boundary={boundary}")
        definitions = self.query("repository/process-definitions", deploymentId=deployed["id"], tenantId=tenant)
        return definitions[0]["id"]

    def find_process(self, tenant, case_id):
        result = self.query("history/historic-process-instances", businessKey="dxos:" + case_id, tenantId=tenant)
        if not result:
            result = self.query("history/historic-process-instances", businessKey=case_id, tenantId=tenant)
        if len(result) > 1:
            raise HTTPException(409, detail="Multiple engine instances require administrator reconciliation")
        return result[0]["id"] if result else None

    def start(self, definition_id, tenant, case_id, owner):
        return self.request("POST", "runtime/process-instances", data={
            "processDefinitionId": definition_id, "businessKey": "dxos:" + case_id,
            "variables": [{"name": "dxos_owner", "type": "string", "value": owner},
                          {"name": "dxos_state", "type": "string", "value": "submitted"}],
        })["id"]

    def snapshot(self, process_id, spec):
        tasks = self.query("runtime/tasks", processInstanceId=process_id)
        variables = self.query("history/historic-variable-instances", processInstanceId=process_id)
        values = {item["variable"]["name"]: item["variable"].get("value") for item in variables}
        history = self.request("GET", "history/historic-process-instances/" + quote(process_id, safe=""))
        active = [{"id": t["id"], "key": t["taskDefinitionKey"], "name": t.get("name"),
                   "assignee": t.get("assignee"), "owner": t.get("owner"),
                   "delegation": t.get("delegationState"), "due_date": t.get("dueDate"),
                   "actions": list(spec.tasks[t["taskDefinitionKey"]].actions),
                   "state": spec.tasks[t["taskDefinitionKey"]].state} for t in tasks]
        state = (values.get("dxos_state", "completed") if history.get("endTime") else
                 (active[0]["state"] if len(active) == 1 else ("parallel" if active else "waiting")))
        return {"process_id": process_id, "state": state, "completed": bool(history.get("endTime")), "tasks": active}

    def complete(self, task_id, action, outcome, user, extra_variables=None):
        return self.request("POST", "runtime/tasks/" + quote(task_id, safe=""), data={
            "action": "complete", "variables": [
                {"name": "decision", "type": "string", "value": action},
                {"name": "dxos_state", "type": "string", "value": outcome},
                {"name": "dxos_actor", "type": "string", "value": user}, *(extra_variables or [])],
        })

    def task_action(self, task_id, action, assignee=None):
        body = {"action": action}
        if assignee is not None:
            body["assignee"] = assignee
        return self.request("POST", "runtime/tasks/" + quote(task_id, safe=""), data=body)

    def history(self, process_id):
        tasks = self.query("history/historic-task-instances", processInstanceId=process_id)
        return [{"id": t["id"], "key": t["taskDefinitionKey"], "assignee": t.get("assignee"),
                 "started_at": t.get("startTime"), "ended_at": t.get("endTime"),
                 "delete_reason": t.get("deleteReason")} for t in tasks]
