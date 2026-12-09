# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Declarative business packages, isolated from the legacy data/workflow APIs."""

import math
import re
from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import uuid4, uuid5, NAMESPACE_URL

from fastapi import Depends, HTTPException, Query, Header
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import JSON, Boolean, DateTime, String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column

from .bpmn import Flowable, parse_spec
from .engine_runtime import process_id
from dxos_runtime import audit


Identifier = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
Version = Annotated[str, Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$", max_length=64)]
Role = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ModelSpec(StrictModel):
    name: str = Field(min_length=1, max_length=200)
    workflow: Identifier
    create_roles: list[Role] = Field(min_length=1)
    read_roles: list[Role] = Field(default_factory=list)
    edit_roles: list[Role] = Field(default_factory=list)


class Manifest(StrictModel):
    format: Literal["dxos.bizapp.v1"]
    id: Identifier
    version: Version
    name: str = Field(min_length=1, max_length=200)
    models: dict[Identifier, ModelSpec] = Field(min_length=1, max_length=50)


class FieldSpec(StrictModel):
    type: Literal["string", "integer", "number", "boolean"]
    label: str = Field(min_length=1, max_length=200)
    required: bool = True
    choices: list[str] | None = None
    max_length: int = Field(default=2000, ge=1, le=20000)

    @model_validator(mode="after")
    def choices_match_type(self):
        if self.choices is not None and (self.type != "string" or not self.choices):
            raise ValueError("choices require a string field and at least one option")
        return self


class Form(StrictModel):
    fields: dict[Identifier, FieldSpec] = Field(min_length=1, max_length=100)


class Bundle(StrictModel):
    manifest: Manifest
    forms: dict[Identifier, Form]
    workflows: dict[Identifier, dict]


class Payload(StrictModel):
    payload: dict


def validate_bundle(bundle: Bundle, definition_model) -> dict:
    """Validate references and the supported workflow grammar before installing."""
    if set(bundle.forms) != set(bundle.manifest.models):
        raise ValueError("Each model must have exactly one form")
    used = {model.workflow for model in bundle.manifest.models.values()}
    if set(bundle.workflows) != used:
        raise ValueError("Workflow definitions must match model references")
    for key, raw in bundle.workflows.items():
        if raw.get("engine") == "flowable":
            bundle.workflows[key] = parse_spec(raw)[0].model_dump()
            continue
        if set(raw) - {"key", "name", "initial_state", "states", "transitions"}:
            raise ValueError("Unsupported workflow attributes")
        definition = definition_model.model_validate(raw, strict=True)
        if definition.key != key:
            raise ValueError("Workflow key differs from its package key")
        for name in definition.states + [t.action for t in definition.transitions]:
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name):
                raise ValueError("Workflow state/action must be a valid identifier")
        for edge in raw.get("transitions", []):
            if set(edge) - {"action", "from_state", "to_state", "roles", "different_from_starter"}:
                raise ValueError("Unsupported transition attributes")
            for role in edge.get("roles", []):
                # Reuse the manifest role validation without provisioning Keycloak roles.
                ModelSpec(name="check", workflow=key, create_roles=[role])
    return bundle.model_dump()


def validate_payload(values: dict, form: Form):
    unknown = values.keys() - form.fields.keys()
    if unknown:
        raise HTTPException(422, detail=f"Unknown fields: {', '.join(sorted(unknown))}")
    for name, field in form.fields.items():
        if name not in values:
            if field.required:
                raise HTTPException(422, detail=f"Missing field: {name}")
            continue
        value = values[name]
        valid = {
            "string": isinstance(value, str),
            "integer": type(value) is int,
            "number": type(value) is int or (type(value) is float and math.isfinite(value)),
            "boolean": type(value) is bool,
        }[field.type]
        if not valid:
            raise HTTPException(422, detail=f"Invalid type for {name}: expected {field.type}")
        if isinstance(value, str) and (len(value) > field.max_length or (field.required and not value.strip())):
            raise HTTPException(422, detail=f"Invalid length for {name}")
        if field.choices is not None and value not in field.choices:
            raise HTTPException(422, detail=f"Invalid choice for {name}")


class Base(DeclarativeBase):
    pass


class Installation(Base):
    __tablename__ = "biz_installations"
    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    package: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(Boolean)


class Revision(Base):
    __tablename__ = "biz_revisions"
    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    package: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[str] = mapped_column(String(64), primary_key=True)
    bundle: Mapped[dict] = mapped_column(JSON)


class Case(Base):
    __tablename__ = "biz_cases"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(128), index=True)
    package: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(64))
    owner: Mapped[str] = mapped_column(String(128))
    payload: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CaseEvent(Base):
    __tablename__ = "biz_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(String(36), index=True)
    tenant: Mapped[str] = mapped_column(String(128), index=True)
    actor: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(128))
    details: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class BpmnLink(Base):
    __tablename__ = "biz_bpmn_links"
    case_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    definition_id: Mapped[str] = mapped_column(String(128))
    process_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    start_status: Mapped[str] = mapped_column(String(32))


class Principal(Base):
    __tablename__ = "biz_principals"
    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    user: Mapped[str] = mapped_column(String(128), primary_key=True)
    roles: Mapped[list] = mapped_column(JSON)


class Delegate(StrictModel):
    user: str = Field(min_length=1, max_length=128)


def register_business_api(app, engine, caller, definition_model, transition_check):
    app.state.flowable = Flowable()
    def session():
        with Session(engine) as db:
            yield db

    def remember(identity=Depends(caller), db=Depends(session)):
        user, tenant, roles = identity
        principal = db.get(Principal, (tenant, user))
        if principal is None:
            principal = Principal(tenant=tenant, user=user, roles=sorted(roles))
            db.add(principal)
        principal.roles = sorted(roles)
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
            principal = db.get(Principal, (tenant, user))
            if principal is None:
                raise
            principal.roles = sorted(roles)
            db.commit()
        return identity

    def prepare_tables():
        Base.metadata.create_all(engine)

    # The main app explicitly calls this from its lifespan context.
    app.state.prepare_business_tables = prepare_tables

    def manager(identity):
        if "admin" not in identity[2]:
            raise HTTPException(403, detail="Tenant admin required")

    def revision(db, tenant, package, version):
        return Bundle.model_validate(db.get(Revision, (tenant, package, version)).bundle)

    def describe(row):
        return {"id": row.id, "package": row.package, "version": row.version,
                "model": row.model, "owner": row.owner, "payload": row.payload,
                "state": row.state, "created_at": row.created_at}

    def event(db, row, user, action, details):
        event_id = str(uuid4())
        db.add(CaseEvent(id=event_id, case_id=row.id, tenant=row.tenant,
                         actor=user, action=action, details=details, created_at=datetime.now(timezone.utc)))
        audit.append(db, tenant=row.tenant, stream="workflow", event_id=event_id,
                     resource_type="business-case", resource_id=row.id, actor=user, action=action,
                     details={**details, "package": row.package, "version": row.version,
                              "model": row.model, "state": row.state})

    def accessible(row, spec, user, roles):
        return row.owner == user or "admin" in roles or not roles.isdisjoint(spec.read_roles)

    def bpmn_spec(bundle, model):
        raw = bundle.workflows[bundle.manifest.models[model].workflow]
        return parse_spec(raw)[0] if raw.get("engine") == "flowable" else None

    def sync_bpmn(db, row, spec):
        link = db.scalar(select(BpmnLink).where(BpmnLink.case_id == row.id).with_for_update())
        process_id(db, link, row.tenant, row.id, row.owner, app.state.flowable)
        snapshot = app.state.flowable.snapshot(link.process_id, spec)
        if row.state != snapshot["state"]:
            audit.append(db, tenant=row.tenant, stream="workflow", event_id=str(uuid4()),
                         resource_type="business-case", resource_id=row.id, actor="workflow-engine",
                         action="engine_state_observed", details={"package": row.package, "version": row.version,
                         "from_state": row.state, "to_state": snapshot["state"], "process_id": link.process_id})
        row.state = snapshot["state"]
        return snapshot

    def task_for(snapshot, spec, action, user, roles, owner, task_id=None):
        matches = [t for t in snapshot["tasks"] if action in spec.tasks[t["key"]].actions
                   and (task_id is None or t["id"] == task_id)]
        if len(matches) != 1:
            raise HTTPException(409, detail="Select one active task using task_id")
        task = matches[0]
        policy = spec.tasks[task["key"]]
        if roles.isdisjoint(policy.roles) or (task["assignee"] and task["assignee"] != user):
            raise HTTPException(403, detail="Task role/assignee denied")
        if policy.different_from_starter and user == owner:
            raise HTTPException(403, detail="Starter cannot perform this action")
        return task, policy

    def find_case(db, case_id, identity, lock=False):
        user, tenant, roles = identity
        query = select(Case).where(Case.id == case_id, Case.tenant == tenant)
        if lock:
            query = query.with_for_update()
        row = db.scalar(query)
        if row is None or not identity.allows_package(row.package):
            raise HTTPException(404, detail="Case not found")
        bundle = revision(db, tenant, row.package, row.version)
        spec = bundle.manifest.models[row.model]
        if not accessible(row, spec, user, roles):
            raise HTTPException(404, detail="Case not found")
        return row, bundle, spec

    @app.post("/apps/packages/validate")
    def check_package(bundle: Bundle, identity=Depends(remember)):
        manager(identity)
        try:
            validate_bundle(bundle, definition_model)
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, detail=str(exc)) from exc
        return {"valid": True, "id": bundle.manifest.id, "version": bundle.manifest.version}

    @app.post("/apps/packages", status_code=201)
    def install(bundle: Bundle, identity=Depends(remember), db=Depends(session)):
        manager(identity)
        try:
            content = validate_bundle(bundle, definition_model)
        except (ValueError, ValidationError) as exc:
            raise HTTPException(422, detail=str(exc)) from exc
        tenant, package, version = identity[1], bundle.manifest.id, bundle.manifest.version
        previous = db.get(Revision, (tenant, package, version))
        if previous and previous.bundle != content:
            raise HTTPException(409, detail="Package version is immutable; use a new version")
        for key, raw in bundle.workflows.items():
            if raw.get("engine") == "flowable":
                app.state.flowable.deploy(tenant, package, version, key, raw)
        row = db.get(Installation, (tenant, package))
        if not previous:
            db.add(Revision(tenant=tenant, package=package, version=version, bundle=content))
        if row is None:
            row = Installation(tenant=tenant, package=package, version=version, enabled=True)
            db.add(row)
        row.version, row.enabled = version, True
        audit.append(db, tenant=tenant, stream="workflow", event_id=str(uuid4()), resource_type="package",
                     resource_id=package, actor=identity[0], action="install", details={"version": version})
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, detail="Concurrent installation; retry") from exc
        return {"id": package, "version": version, "enabled": True}

    @app.get("/apps/packages")
    def packages(identity=Depends(remember), db=Depends(session)):
        user, tenant, roles = identity
        result = []
        for row in db.scalars(select(Installation).where(Installation.tenant == tenant)):
            if not identity.allows_package(row.package):
                continue
            bundle = revision(db, tenant, row.package, row.version)
            models = {key: spec for key, spec in bundle.manifest.models.items()
                      if "admin" in roles or not roles.isdisjoint(spec.create_roles + spec.read_roles + spec.edit_roles)}
            if models:
                result.append({"id": row.package, "version": row.version, "name": bundle.manifest.name,
                               "enabled": row.enabled, "models": {k: v.model_dump() for k, v in models.items()}})
        return result

    @app.post("/apps/packages/{package}/disable")
    def disable(package: str, identity=Depends(remember), db=Depends(session)):
        manager(identity)
        row = db.get(Installation, (identity[1], package))
        if row is None:
            raise HTTPException(404, detail="Package not found")
        row.enabled = False
        audit.append(db, tenant=identity[1], stream="workflow", event_id=str(uuid4()), resource_type="package",
                     resource_id=package, actor=identity[0], action="disable", details={"version": row.version})
        db.commit()
        return {"id": package, "enabled": False}

    def active_model(db, package, model, identity):
        if not identity.allows_package(package):
            raise HTTPException(404, detail="Package not found")
        row = db.get(Installation, (identity[1], package))
        if row is None:
            raise HTTPException(404, detail="Package not found")
        if not row.enabled:
            raise HTTPException(409, detail="Package disabled")
        bundle = revision(db, identity[1], package, row.version)
        spec = bundle.manifest.models.get(model)
        if spec is None:
            raise HTTPException(404, detail="Model not found")
        return row, bundle, spec

    @app.get("/apps/packages/{package}/models/{model}/form")
    def form(package: str, model: str, identity=Depends(remember), db=Depends(session)):
        row, bundle, spec = active_model(db, package, model, identity)
        roles = identity[2]
        if "admin" not in roles and roles.isdisjoint(spec.create_roles + spec.read_roles + spec.edit_roles):
            raise HTTPException(403, detail="Model access denied")
        return {"package": package, "version": row.version, "model": model,
                **bundle.forms[model].model_dump()}

    @app.post("/apps/packages/{package}/models/{model}/cases", status_code=201)
    def create_case(package: str, model: str, body: Payload, identity=Depends(remember), db=Depends(session),
                    idempotency_key: str | None = Header(default=None, max_length=128)):
        installation, bundle, spec = active_model(db, package, model, identity)
        user, tenant, roles = identity
        if "admin" not in roles and roles.isdisjoint(spec.create_roles):
            raise HTTPException(403, detail="Cannot create this model")
        validate_payload(body.payload, bundle.forms[model])
        bpmn = bpmn_spec(bundle, model)
        case_id = (str(uuid5(NAMESPACE_URL, repr((tenant, user, package, model, idempotency_key))))
                   if idempotency_key else str(uuid4()))
        existing = db.get(Case, case_id)
        if existing:
            if existing.payload != body.payload:
                raise HTTPException(409, detail="Idempotency key already used with another payload")
            old_bundle = revision(db, tenant, package, existing.version)
            old_spec = bpmn_spec(old_bundle, model)
            if old_spec:
                sync_bpmn(db, existing, old_spec)
            db.commit()
            return describe(existing)
        state = "starting" if bpmn else definition_model.model_validate(bundle.workflows[spec.workflow]).initial_state
        row = Case(id=case_id, tenant=tenant, package=package, version=installation.version,
                   model=model, owner=user, payload=body.payload, state=state,
                   created_at=datetime.now(timezone.utc))
        db.add(row)
        event(db, row, user, "create", {"to_state": row.state, "payload": body.payload})
        if bpmn:
            definition_id = app.state.flowable.deploy(tenant, package, installation.version, spec.workflow,
                                                     bundle.workflows[spec.workflow])
            db.add(BpmnLink(case_id=row.id, definition_id=definition_id, start_status="pending"))
        db.commit()
        if bpmn:
            try:
                sync_bpmn(db, row, bpmn)
                db.commit()
            except HTTPException as exc:
                raise HTTPException(exc.status_code, detail={"case_id": row.id, "message": exc.detail}) from exc
        return describe(row)

    @app.get("/apps/cases")
    def list_cases(package: str | None = None, offset: int = Query(0, ge=0),
                   limit: int = Query(50, ge=1, le=200), identity=Depends(remember), db=Depends(session)):
        user, tenant, roles = identity
        query = select(Case).where(Case.tenant == tenant).order_by(Case.created_at.desc(), Case.id.desc())
        if identity.application:
            query = query.where(Case.package.in_(identity.packages))
        if package is not None:
            query = query.where(Case.package == package)
        # Apply visibility before pagination; each revision defines its own policy.
        visible = []
        for row in db.scalars(query):
            bundle = revision(db, tenant, row.package, row.version)
            spec = bundle.manifest.models[row.model]
            if accessible(row, spec, user, roles):
                bpmn = bpmn_spec(bundle, row.model)
                engine_status = "available"
                if bpmn:
                    try:
                        sync_bpmn(db, row, bpmn)
                    except HTTPException as exc:
                        if exc.status_code != 503:
                            raise
                        engine_status = "unavailable"
                item = describe(row)
                if bpmn:
                    item["engine_status"] = engine_status
                visible.append(item)
                if len(visible) >= offset + limit:
                    break
        db.commit()
        return visible[offset:offset + limit]

    @app.get("/apps/cases/{case_id}")
    def detail(case_id: str, identity=Depends(remember), db=Depends(session)):
        row, bundle, spec = find_case(db, case_id, identity)
        bpmn = bpmn_spec(bundle, row.model)
        engine_info = {}
        if bpmn:
            snapshot = sync_bpmn(db, row, bpmn)
            for task in snapshot["tasks"]:
                policy = bpmn.tasks[task["key"]]
                user, _, roles = identity
                allowed = (not roles.isdisjoint(policy.roles)
                           and (not task["assignee"] or task["assignee"] == user)
                           and not (policy.different_from_starter and user == row.owner))
                task["allowed_actions"] = list(policy.actions) if allowed and task["delegation"] != "pending" else []
                task["can_resolve_delegation"] = allowed and task["delegation"] == "pending"
            engine_info = {"bpmn": snapshot, "engine_history": app.state.flowable.history(snapshot["process_id"])}
            db.commit()
        else:
            definition = definition_model.model_validate(bundle.workflows[spec.workflow])
            transitions = [t for t in definition.transitions if t.from_state == row.state]
            allowed = [t.action for t in transitions if not identity[2].isdisjoint(t.roles)
                       and not (t.different_from_starter and identity[0] == row.owner)]
            engine_info = {"workflow": {"engine": "json", "completed": not transitions,
                           "tasks": [{"id": row.state, "key": row.state, "name": row.state,
                                      "state": row.state, "allowed_actions": allowed}] if transitions else []}}
        history = db.scalars(select(CaseEvent).where(CaseEvent.case_id == row.id, CaseEvent.tenant == row.tenant)
                            .order_by(CaseEvent.created_at, CaseEvent.id))
        return {**describe(row), **engine_info,
                "permissions": {"edit": "admin" in identity[2] or not identity[2].isdisjoint(spec.edit_roles)},
                "form": bundle.forms[row.model].model_dump(),
                "history": [{"actor": e.actor, "action": e.action, "details": e.details,
                             "created_at": e.created_at} for e in history]}

    @app.patch("/apps/cases/{case_id}")
    def edit(case_id: str, body: Payload, identity=Depends(remember), db=Depends(session)):
        row, bundle, spec = find_case(db, case_id, identity, lock=True)
        user, _, roles = identity
        if "admin" not in roles and (roles.isdisjoint(spec.edit_roles)):
            raise HTTPException(403, detail="Cannot edit this model")
        validate_payload(body.payload, bundle.forms[row.model])
        before = row.payload
        row.payload = body.payload
        event(db, row, user, "update", {"before": before, "after": body.payload})
        db.commit()
        return describe(row)

    @app.post("/apps/cases/{case_id}/actions/{action}")
    def act(case_id: str, action: str, task_id: str | None = None, identity=Depends(remember), db=Depends(session)):
        row, bundle, spec = find_case(db, case_id, identity, lock=True)
        user, _, roles = identity
        bpmn = bpmn_spec(bundle, row.model)
        if bpmn:
            snapshot = sync_bpmn(db, row, bpmn)
            task, policy = task_for(snapshot, bpmn, action, user, roles, row.owner, task_id)
            if task["delegation"] == "pending":
                raise HTTPException(409, detail="Resolve delegated task before owner completes it")
            app.state.flowable.complete(task["id"], action, policy.actions[action], user)
            snapshot = sync_bpmn(db, row, bpmn)
            event(db, row, user, action, {"task_id": task["id"], "process_id": snapshot["process_id"], "to_state": row.state})
            db.commit()
            return {**describe(row), "bpmn": snapshot}
        definition = definition_model.model_validate(bundle.workflows[spec.workflow])
        transition = transition_check(definition, row.state, action, roles, user=user, started_by=row.owner)
        before = row.state
        row.state = transition.to_state
        event(db, row, user, action, {"from_state": before, "to_state": row.state})
        db.commit()
        return describe(row)

    @app.post("/apps/cases/{case_id}/tasks/{task_id}/delegate")
    def delegate(case_id: str, task_id: str, body: Delegate, identity=Depends(remember), db=Depends(session)):
        row, bundle, spec = find_case(db, case_id, identity, lock=True)
        bpmn = bpmn_spec(bundle, row.model)
        if bpmn is None:
            raise HTTPException(409, detail="Delegation requires BPMN")
        snapshot = sync_bpmn(db, row, bpmn)
        task = next((t for t in snapshot["tasks"] if t["id"] == task_id), None)
        if task is None:
            raise HTTPException(404, detail="Task not found")
        policy = bpmn.tasks[task["key"]]
        user, tenant, roles = identity
        task_for(snapshot, bpmn, next(iter(policy.actions)), user, roles, row.owner, task_id)
        target = db.get(Principal, (tenant, body.user))
        if not target or set(target.roles).isdisjoint(policy.roles) or not accessible(row, spec, body.user, set(target.roles)):
            raise HTTPException(403, detail="Delegate must have task and model access in this tenant; authenticate first")
        if body.user == user or (policy.different_from_starter and body.user == row.owner):
            raise HTTPException(403, detail="Invalid delegation target")
        if task["delegation"] == "pending":
            raise HTTPException(409, detail="Task already delegated")
        if not task["assignee"]:
            app.state.flowable.task_action(task_id, "claim", user)
        app.state.flowable.task_action(task_id, "delegate", body.user)
        event(db, row, user, "delegate", {"task_id": task_id, "delegate": body.user})
        db.commit()
        return sync_bpmn(db, row, bpmn)

    @app.post("/apps/reconcile")
    def reconcile(identity=Depends(remember), db=Depends(session)):
        manager(identity)
        result = []
        for row in db.scalars(select(Case).where(Case.tenant == identity[1])).all():
            bundle = revision(db, row.tenant, row.package, row.version)
            spec = bpmn_spec(bundle, row.model)
            if spec:
                try:
                    snapshot = sync_bpmn(db, row, spec)
                    db.commit()
                    result.append({"id": row.id, "state": snapshot["state"], "ok": True})
                except HTTPException as exc:
                    db.rollback()
                    result.append({"id": row.id, "ok": False, "status": exc.status_code})
        return result

    @app.post("/apps/cases/{case_id}/tasks/{task_id}/resolve")
    def resolve(case_id: str, task_id: str, identity=Depends(remember), db=Depends(session)):
        row, bundle, _ = find_case(db, case_id, identity, lock=True)
        bpmn = bpmn_spec(bundle, row.model)
        if bpmn is None:
            raise HTTPException(409, detail="Delegation requires BPMN")
        snapshot = sync_bpmn(db, row, bpmn)
        task = next((t for t in snapshot["tasks"] if t["id"] == task_id), None)
        if task is None:
            raise HTTPException(404, detail="Task not found")
        policy = bpmn.tasks[task["key"]]
        user, _, roles = identity
        task_for(snapshot, bpmn, next(iter(policy.actions)), user, roles, row.owner, task_id)
        if task["delegation"] != "pending":
            raise HTTPException(409, detail="Task is not delegated")
        app.state.flowable.task_action(task_id, "resolve")
        event(db, row, user, "resolve_delegation", {"task_id": task_id})
        db.commit()
        return sync_bpmn(db, row, bpmn)
