# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""BPMN execution behind the existing /instances report API."""

import json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from .business import Base, BpmnLink
from .bpmn import parse_spec
from .engine_runtime import process_id
from dxos_runtime import audit


class ReportProcess(Base):
    __tablename__ = "biz_report_processes"
    instance_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    specification: Mapped[dict] = mapped_column(JSON)


def prepare(app, db, instance, definitions_dir):
    directory = Path(definitions_dir) / "bpmn"
    raw = json.loads((directory / "report-handling.json").read_text(encoding="utf-8"))
    raw["xml"] = (directory / raw.pop("xml_file")).read_text(encoding="utf-8")
    parse_spec(raw)
    definition_id = app.state.flowable.deploy(instance.tenant_id, "opencity-reports", "1.0.0", "report", raw)
    db.add(ReportProcess(instance_id=instance.id, specification=raw))
    db.add(BpmnLink(case_id=instance.id, definition_id=definition_id, start_status="pending"))


def sync(app, db, instance):
    saved = db.get(ReportProcess, instance.id)
    if not saved:
        return None
    spec = parse_spec(saved.specification)[0]
    link = db.get(BpmnLink, instance.id, with_for_update=True)
    pid = process_id(db, link, instance.tenant_id, instance.id, instance.started_by, app.state.flowable)
    snapshot = app.state.flowable.snapshot(pid, spec)
    if instance.state != snapshot["state"]:
        audit.append(db, tenant=instance.tenant_id, stream="workflow", event_id=str(uuid4()),
                     resource_type="workflow-instance", resource_id=instance.id, actor="workflow-engine",
                     action="engine_state_observed", details={"definition_key": instance.definition_key,
                     "reference_id": instance.reference_id, "from_state": instance.state,
                     "to_state": snapshot["state"], "process_id": pid})
    instance.state = snapshot["state"]
    snapshot["escalated"] = any(t["key"] == "escalated" for t in snapshot["tasks"])
    return snapshot


def act(app, db, instance, action, user, roles, deadline=None):
    saved = db.get(ReportProcess, instance.id)
    spec = parse_spec(saved.specification)[0]
    snapshot = sync(app, db, instance)
    tasks = [t for t in snapshot["tasks"] if action in spec.tasks[t["key"]].actions]
    if len(tasks) != 1:
        raise HTTPException(409, detail="Action is not valid in the current state")
    task = tasks[0]
    policy = spec.tasks[task["key"]]
    if roles.isdisjoint(policy.roles):
        raise HTTPException(403, detail="Role cannot perform this action")
    if action == "resolve" and policy.different_from_starter and user == instance.started_by:
        raise HTTPException(403, detail="Starter cannot approve their own report")
    extra = []
    if action in {"assign", "reschedule"}:
        due = deadline or datetime.now(timezone.utc) + timedelta(hours=48)
        if due.tzinfo is None or due <= datetime.now(timezone.utc):
            raise HTTPException(422, detail="Deadline must be timezone-aware and in the future")
        extra = [{"name": "dxos_due", "type": "string", "value": due.isoformat()}]
    app.state.flowable.complete(task["id"], action, policy.actions[action], user, extra)
    return sync(app, db, instance)
