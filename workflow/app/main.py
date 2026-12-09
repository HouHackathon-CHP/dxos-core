# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Reusable, file-defined workflow engine with tenant and role checks."""

import hmac
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4, uuid5, NAMESPACE_URL

from fastapi import Depends, FastAPI, Header, HTTPException, Body
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import DateTime, ForeignKey, String, create_engine, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from .business import register_business_api
from . import report_bpmn
from .access import Identity
from dxos_runtime import audit


DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./workflow.db")
INTERNAL_SECRET = os.getenv("INTERNAL_GATEWAY_SECRET", "")
DEFINITIONS_DIR = Path(os.getenv("DEFINITIONS_DIR", "/service/definitions"))


class Transition(BaseModel):
    action: str = Field(min_length=1)
    from_state: str
    to_state: str
    roles: list[str] = Field(min_length=1)
    different_from_starter: bool = False


class Definition(BaseModel):
    key: str = Field(min_length=1)
    name: str
    initial_state: str
    states: list[str] = Field(min_length=1)
    transitions: list[Transition]

    @model_validator(mode="after")
    def valid_graph(self):
        states = set(self.states)
        if len(states) != len(self.states) or self.initial_state not in states:
            raise ValueError("Invalid workflow states")
        edges = set()
        for transition in self.transitions:
            if transition.from_state not in states or transition.to_state not in states:
                raise ValueError("Transition uses an unknown state")
            edge = transition.from_state, transition.action
            if edge in edges:
                raise ValueError("Duplicate action from the same state")
            edges.add(edge)
        return self


def load_definitions(directory: Path) -> dict[str, Definition]:
    definitions = {}
    for path in directory.glob("*.json"):
        definition = Definition.model_validate(json.loads(path.read_text(encoding="utf-8")))
        if definition.key in definitions:
            raise ValueError(f"Duplicate workflow key: {definition.key}")
        definitions[definition.key] = definition
    if not definitions:
        raise ValueError("At least one workflow definition is required")
    return definitions


def permitted_transition(
    definition: Definition, state: str, action: str, roles: set[str],
    *, user: str | None = None, started_by: str | None = None,
) -> Transition:
    for transition in definition.transitions:
        if transition.from_state == state and transition.action == action:
            if roles.isdisjoint(transition.roles):
                raise HTTPException(status_code=403, detail="Role cannot perform this action")
            if transition.different_from_starter and (not user or user == started_by):
                raise HTTPException(status_code=403, detail="Starter cannot perform this action")
            return transition
    raise HTTPException(status_code=409, detail="Action is not valid in the current state")


engine = create_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine)


class Base(DeclarativeBase):
    pass


class Instance(Base):
    __tablename__ = "workflow_instances"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant_id: Mapped[str] = mapped_column(String(128), index=True)
    definition_key: Mapped[str] = mapped_column(String(128))
    reference_id: Mapped[str] = mapped_column(String(128), index=True)
    state: Mapped[str] = mapped_column(String(128))
    started_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Event(Base):
    __tablename__ = "workflow_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    instance_id: Mapped[str] = mapped_column(String(36), ForeignKey("workflow_instances.id"), index=True)
    action: Mapped[str] = mapped_column(String(128))
    from_state: Mapped[str | None] = mapped_column(String(128))
    to_state: Mapped[str] = mapped_column(String(128))
    actor: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class InstanceCreate(BaseModel):
    definition_key: str
    reference_id: str = Field(min_length=1, max_length=128)


class ActionInput(BaseModel):
    due_at: datetime | None = None


def workflow_event(db, instance, user, action, old_state):
    event_id = str(uuid4())
    db.add(Event(id=event_id, instance_id=instance.id, action=action,
                 from_state=old_state, to_state=instance.state, actor=user,
                 created_at=datetime.now(timezone.utc)))
    audit.append(db, tenant=instance.tenant_id, stream="workflow", event_id=event_id,
                 resource_type="workflow-instance", resource_id=instance.id, actor=user, action=action,
                 details={"definition_key": instance.definition_key, "reference_id": instance.reference_id,
                          "from_state": old_state, "to_state": instance.state})


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.definitions = load_definitions(DEFINITIONS_DIR)
    Base.metadata.create_all(engine)
    audit.Base.metadata.create_all(engine)
    app.state.prepare_business_tables()
    yield


app = FastAPI(title="DX-OS Workflow API", docs_url="/docs", redoc_url="/redoc", openapi_url="/openapi.json", lifespan=lifespan)


def db_session():
    with SessionLocal() as db:
        yield db


def caller(
    x_internal_secret: str | None = Header(default=None),
    x_dxos_user: str | None = Header(default=None),
    x_dxos_tenant: str | None = Header(default=None),
    x_dxos_roles: str = Header(default=""),
    x_dxos_application: str = Header(default=""),
    x_dxos_workflow_keys: str = Header(default=""),
    x_dxos_package_ids: str = Header(default=""),
) -> tuple[str, str, set[str]]:
    if not INTERNAL_SECRET or not x_internal_secret or not hmac.compare_digest(
        x_internal_secret, INTERNAL_SECRET
    ):
        raise HTTPException(status_code=403, detail="Gateway access required")
    if not x_dxos_user or not x_dxos_tenant:
        raise HTTPException(status_code=403, detail="Identity context required")
    return Identity(x_dxos_user, x_dxos_tenant, set(x_dxos_roles.split(",")),
                    x_dxos_application, x_dxos_workflow_keys.split(","), x_dxos_package_ids.split(","))


def instance_dict(instance: Instance) -> dict:
    return {
        "id": instance.id,
        "definition_key": instance.definition_key,
        "reference_id": instance.reference_id,
        "state": instance.state,
        "started_by": instance.started_by,
        "created_at": instance.created_at,
    }


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "service": "workflow"}


@app.get("/definitions")
def list_definitions(identity: tuple[str, str, set[str]] = Depends(caller)) -> list[dict]:
    return [definition.model_dump() for definition in app.state.definitions.values() if identity.allows(definition.key)]


@app.post("/instances", status_code=201)
def start_instance(
    body: InstanceCreate,
    identity: tuple[str, str, set[str]] = Depends(caller),
    db: Session = Depends(db_session),
) -> dict:
    user, tenant, _ = identity
    if not identity.allows(body.definition_key):
        raise HTTPException(403, detail="Workflow definition is outside application scope")
    definition = app.state.definitions.get(body.definition_key)
    if not definition:
        raise HTTPException(status_code=404, detail="Workflow definition not found")
    now = datetime.now(timezone.utc)
    use_bpmn = body.definition_key == "report-handling" and os.getenv("WORKFLOW_REPORT_ENGINE", "json") == "flowable"
    if use_bpmn:
        previous = db.scalar(select(Instance).where(Instance.tenant_id == tenant,
                             Instance.definition_key == body.definition_key, Instance.reference_id == body.reference_id))
        if previous:
            if previous.started_by != user and not identity[2] & {"operator", "admin"}:
                raise HTTPException(404, detail="Workflow instance not found")
            snapshot = report_bpmn.sync(app, db, previous)
            db.commit()
            return {**instance_dict(previous), **({"engine": "flowable", "bpmn": snapshot} if snapshot else {})}
    instance = Instance(
        id=(str(uuid5(NAMESPACE_URL, repr((tenant, body.definition_key, body.reference_id)))) if use_bpmn else str(uuid4())), tenant_id=tenant, definition_key=definition.key,
        reference_id=body.reference_id, state=definition.initial_state,
        started_by=user, created_at=now,
    )
    db.add(instance)
    db.flush()  # Parent row must exist before inserting its history event.
    workflow_event(db, instance, user, "start", None)
    if use_bpmn:
        report_bpmn.prepare(app, db, instance, DEFINITIONS_DIR)
    db.commit()
    snapshot = report_bpmn.sync(app, db, instance) if use_bpmn else None
    db.commit()
    return {**instance_dict(instance), **({"engine": "flowable", "bpmn": snapshot} if snapshot else {})}


@app.get("/instances")
def list_instances(
    identity: tuple[str, str, set[str]] = Depends(caller),
    db: Session = Depends(db_session),
) -> list[dict]:
    user, tenant, roles = identity
    statement = select(Instance).where(Instance.tenant_id == tenant)
    if identity.application:
        statement = statement.where(Instance.definition_key.in_(identity.resources))
    if not roles & {"operator", "admin"}:
        statement = statement.where(Instance.started_by == user)
    result = []
    for row in db.scalars(statement.order_by(Instance.created_at.desc())):
        snapshot = report_bpmn.sync(app, db, row)
        result.append({**instance_dict(row), **({"engine": "flowable", "bpmn": snapshot} if snapshot else {})})
    db.commit()
    return result


@app.get("/instances/{instance_id}")
def get_instance(
    instance_id: str,
    identity: tuple[str, str, set[str]] = Depends(caller),
    db: Session = Depends(db_session),
) -> dict:
    user, tenant, roles = identity
    instance = db.get(Instance, instance_id)
    if not instance or instance.tenant_id != tenant or not identity.allows(instance.definition_key) or (
        instance.started_by != user and not roles & {"operator", "admin"}
    ):
        raise HTTPException(status_code=404, detail="Workflow instance not found")
    snapshot = report_bpmn.sync(app, db, instance)
    db.commit()
    events = db.scalars(
        select(Event).where(Event.instance_id == instance.id).order_by(Event.created_at, Event.id)
    )
    return {
        **instance_dict(instance),
        **({"engine": "flowable", "bpmn": snapshot, "engine_history": app.state.flowable.history(snapshot["process_id"])} if snapshot else {}),
        "history": [
            {"action": event.action, "from_state": event.from_state,
             "to_state": event.to_state, "actor": event.actor,
             "created_at": event.created_at}
            for event in events
        ],
    }


@app.post("/instances/{instance_id}/actions/{action}")
def take_action(
    instance_id: str,
    action: str,
    body: ActionInput | None = Body(default=None),
    identity: tuple[str, str, set[str]] = Depends(caller),
    db: Session = Depends(db_session),
) -> dict:
    user, tenant, roles = identity
    instance = db.scalar(select(Instance).where(Instance.id == instance_id).with_for_update())
    if not instance or instance.tenant_id != tenant or not identity.allows(instance.definition_key):
        raise HTTPException(status_code=404, detail="Workflow instance not found")
    if db.get(report_bpmn.ReportProcess, instance.id):
        old_state = instance.state
        snapshot = report_bpmn.act(app, db, instance, action, user, roles, body.due_at if body else None)
        workflow_event(db, instance, user, action, old_state)
        db.commit()
        return {**instance_dict(instance), "engine": "flowable", "bpmn": snapshot}
    definition = app.state.definitions[instance.definition_key]
    transition = permitted_transition(
        definition, instance.state, action, roles, user=user, started_by=instance.started_by,
    )
    old_state = instance.state
    instance.state = transition.to_state
    workflow_event(db, instance, user, action, old_state)
    db.commit()
    return instance_dict(instance)


@app.get("/audit/snapshot")
def audit_snapshot(identity=Depends(caller), db: Session = Depends(db_session)):
    if "admin" not in identity[2]:
        raise HTTPException(403, detail="Administrator required")
    try:
        rows, checkpoint = audit.snapshot(db, identity[1], "workflow")
    except ValueError as exc:
        raise HTTPException(413, detail=str(exc)) from exc
    return {"entries": rows, "checkpoint": checkpoint, "verification": audit.verify(rows, checkpoint)}


@app.get("/audit/_tenants", include_in_schema=False)
def audit_tenants(identity=Depends(caller), db: Session = Depends(db_session)):
    if identity[0] != "archive-worker" or "admin" not in identity[2]:
        raise HTTPException(403, detail="Archive worker required")
    return list(db.scalars(select(audit.Head.tenant).where(audit.Head.stream == "workflow")))


register_business_api(app, engine, caller, Definition, permitted_transition)
