# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Tenant-scoped connections to independently deployed business applications."""

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import Depends, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import Boolean, DateTime, JSON, String, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from dxos_runtime import audit

IDENTIFIER = r"[a-z][a-z0-9-]{0,47}"
RESOURCE = r"[A-Za-z0-9_-]{1,128}"
PUBLIC_PATH = r"[a-z0-9.-]+(?:/(?:[a-z0-9.-]+|\{id\}))*"
RESERVED = {"data", "workflow", "apps", "connections", "connector", "identity", "gateway", "audit", "analytics", "intelligence"}
SCOPES = {
    "records.read", "records.write", "objects.read", "objects.write", "objects.scan",
    "workflow.read", "workflow.start", "workflow.act", "identity.delegate",
    "packages.read", "cases.read", "cases.create", "intelligence.classify",
}
ROUTES = (
    ("data", "GET", r"records(?:/[^/]+(?:/history)?)?", "records.read"),
    ("data", "POST", r"records", "records.write"),
    ("data", "PATCH", r"records/[^/]+", "records.write"),
    ("data", "GET", r"objects/[^/]+", "objects.read"),
    ("data", "POST", r"objects", "objects.write"),
    ("data", "POST", r"objects/scan", "objects.scan"),
    ("workflow", "GET", r"definitions|instances(?:/[^/]+)?", "workflow.read"),
    ("workflow", "POST", r"instances", "workflow.start"),
    ("workflow", "POST", r"instances/[^/]+/actions/[a-z][a-z0-9_-]*", "workflow.act"),
    ("workflow", "GET", r"apps/packages(?:/[^/]+/models/[^/]+/form)?", "packages.read"),
    ("workflow", "GET", r"apps/cases(?:/[^/]+)?", "cases.read"),
    ("workflow", "POST", r"apps/packages/[^/]+/models/[^/]+/cases", "cases.create"),
    ("intelligence", "POST", r"classify", "intelligence.classify"),
)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ConnectionManifest(StrictModel):
    format: str = Field(pattern=r"^dxos\.connection\.v1$")
    id: str = Field(pattern=f"^{IDENTIFIER}$")
    name: str = Field(min_length=1, max_length=120)
    version: str = Field(pattern=r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")
    backend_port: int = Field(default=8000, ge=1, le=65535)
    entrypoint: str = Field(default="/", pattern=r"^/[A-Za-z0-9/_-]*$")
    scopes: list[str] = Field(max_length=20)
    record_kinds: list[str] = Field(default_factory=list, max_length=50)
    workflow_keys: list[str] = Field(default_factory=list, max_length=50)
    package_ids: list[str] = Field(default_factory=list, max_length=50)
    delegation_roles: list[str] = Field(default_factory=list, max_length=20)
    public_get: list[str] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def valid_permissions(self):
        if self.id in RESERVED:
            raise ValueError("Reserved application id")
        if set(self.scopes) - SCOPES or len(set(self.scopes)) != len(self.scopes):
            raise ValueError("Unknown or duplicate connection scope")
        for values in (self.record_kinds, self.workflow_keys, self.package_ids, self.delegation_roles):
            if len(set(values)) != len(values) or any(not re.fullmatch(RESOURCE, x) for x in values):
                raise ValueError("Invalid or duplicate resource/role identifier")
        if "admin" in self.delegation_roles or "public" in self.delegation_roles:
            raise ValueError("Administrative and public roles cannot be delegated")
        if self.delegation_roles and "identity.delegate" not in self.scopes:
            raise ValueError("Delegation roles require identity.delegate")
        if any(not re.fullmatch(PUBLIC_PATH, x) or any(p in {".", ".."} for p in x.split("/"))
               for x in self.public_get):
            raise ValueError("Invalid public GET route")
        if any(x.startswith(("records.", "objects.")) for x in self.scopes) and not self.record_kinds:
            raise ValueError("Data scopes require record_kinds")
        if any(x.startswith("workflow.") for x in self.scopes) and not self.workflow_keys:
            raise ValueError("Workflow scopes require workflow_keys")
        if any(x.startswith(("packages.", "cases.")) for x in self.scopes) and not self.package_ids:
            raise ValueError("Case scopes require package_ids")
        return self


class CredentialRequest(StrictModel):
    scopes: list[str] = Field(min_length=1, max_length=20)


class AuthorizationRequest(StrictModel):
    token: str = Field(max_length=256)
    service: str = Field(pattern="^(data|workflow|intelligence)$")
    method: str = Field(pattern="^(GET|POST|PATCH)$")
    path: str = Field(min_length=1, max_length=512)
    user: str | None = Field(default=None, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_:@.\-]+$")
    roles: list[str] = Field(default_factory=list, max_length=100)


class Base(DeclarativeBase):
    pass


class Installation(Base):
    __tablename__ = "connected_applications"
    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    application: Mapped[str] = mapped_column(String(64), primary_key=True)
    manifest: Mapped[dict] = mapped_column(JSON)
    enabled: Mapped[bool] = mapped_column(Boolean)
    # Only the internal gateway resolver and the installing administrator receive this key.
    upstream_secret: Mapped[str] = mapped_column(String(128))


class Binding(Base):
    __tablename__ = "connection_resource_bindings"
    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    resource_type: Mapped[str] = mapped_column(String(32), primary_key=True)
    resource_key: Mapped[str] = mapped_column(String(128), primary_key=True)
    application: Mapped[str] = mapped_column(String(64))


class Credential(Base):
    __tablename__ = "connection_credentials"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(128), index=True)
    application: Mapped[str] = mapped_column(String(64), index=True)
    digest: Mapped[str] = mapped_column(String(64))
    scopes: Mapped[list] = mapped_column(JSON)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class LifecycleEvent(Base):
    __tablename__ = "connection_lifecycle_events"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    tenant: Mapped[str] = mapped_column(String(128), index=True)
    application: Mapped[str] = mapped_column(String(64), index=True)
    actor: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(32))
    details: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


def register_connection_api(app, engine, caller, internal_secret):
    def session():
        with Session(engine) as db:
            try:
                yield db
            except IntegrityError as exc:
                db.rollback()
                raise HTTPException(409, detail="Concurrent registry update; retry") from exc

    def manager(identity=Depends(caller)):
        if "admin" not in identity[2]:
            raise HTTPException(403, detail="Tenant administrator required")
        return identity

    def gateway(x_internal_secret: str | None = Header(default=None)):
        if not internal_secret or not x_internal_secret or not hmac.compare_digest(x_internal_secret, internal_secret):
            raise HTTPException(403, detail="Internal gateway access required")

    def find(db, tenant, application):
        row = db.get(Installation, (tenant, application))
        if row is None:
            raise HTTPException(404, detail="Connected application not found")
        return row

    def event(db, identity, application, action, details=None):
        event_id = str(uuid4())
        db.add(LifecycleEvent(id=event_id, tenant=identity[1], application=application,
                             actor=identity[0], action=action, details=details or {},
                             created_at=datetime.now(timezone.utc)))
        audit.append(db, tenant=identity[1], stream="data", event_id=event_id,
                     resource_type="connection", resource_id=application, actor=identity[0],
                     action=action, details=details or {})

    def describe(row):
        return {"id": row.application, "enabled": row.enabled, "manifest": row.manifest}

    app.state.prepare_connection_tables = lambda: Base.metadata.create_all(engine)

    @app.get("/connections/applications")
    def list_applications(identity=Depends(manager), db=Depends(session)):
        return [describe(row) for row in db.scalars(select(Installation).where(
            Installation.tenant == identity[1]).order_by(Installation.application))]

    @app.post("/connections/applications/validate")
    def validate(manifest: ConnectionManifest, identity=Depends(manager)):
        return {"valid": True, "id": manifest.id, "scopes": manifest.scopes}

    @app.post("/connections/applications", status_code=201)
    def install(manifest: ConnectionManifest, identity=Depends(manager), db=Depends(session)):
        tenant = identity[1]
        row = db.get(Installation, (tenant, manifest.id), with_for_update=True)
        body = manifest.model_dump()
        if row:
            if row.manifest == body:
                return describe(row)
            version = lambda value: tuple(int(x) for x in value.split("."))
            if version(manifest.version) <= version(row.manifest["version"]):
                raise HTTPException(409, detail="Upgrade requires a higher manifest version")
        for kind, names in (("record", manifest.record_kinds), ("workflow", manifest.workflow_keys), ("package", manifest.package_ids)):
            for name in names:
                binding = db.get(Binding, (tenant, kind, name))
                if binding and binding.application != manifest.id:
                    raise HTTPException(409, detail="Resource already belongs to another connected application")
                if not binding:
                    db.add(Binding(tenant=tenant, resource_type=kind, resource_key=name, application=manifest.id))
        created = row is None
        if created:
            row = Installation(tenant=tenant, application=manifest.id, manifest=body,
                               enabled=True, upstream_secret=secrets.token_urlsafe(48))
            db.add(row)
        else:
            row.manifest = body
        event(db, identity, manifest.id, "install" if created else "upgrade", {"manifest": body})
        try:
            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise HTTPException(409, detail="Concurrent application installation; retry after refreshing") from exc
        result = describe(row)
        if created:
            result["upstream_secret"] = row.upstream_secret
        return result

    @app.post("/connections/applications/{application}/disable")
    @app.post("/connections/applications/{application}/enable")
    def change_status(application: str, request: Request,
                      identity=Depends(manager), db=Depends(session)):
        row = find(db, identity[1], application)
        row.enabled = request.url.path.endswith("/enable")
        event(db, identity, application, "enable" if row.enabled else "disable")
        db.commit()
        return describe(row)

    @app.get("/connections/applications/{application}/history")
    def history(application: str, identity=Depends(manager), db=Depends(session)):
        find(db, identity[1], application)
        return [{"action": x.action, "actor": x.actor, "details": x.details, "created_at": x.created_at}
                for x in db.scalars(select(LifecycleEvent).where(
                    LifecycleEvent.tenant == identity[1], LifecycleEvent.application == application
                ).order_by(LifecycleEvent.created_at, LifecycleEvent.id))]

    @app.post("/connections/applications/{application}/credentials", status_code=201)
    def issue(application: str, body: CredentialRequest, identity=Depends(manager), db=Depends(session)):
        row = find(db, identity[1], application)
        if not row.enabled or set(body.scopes) - set(row.manifest["scopes"]):
            raise HTTPException(403, detail="Credential scopes exceed the enabled installation")
        credential_id = str(uuid4())
        token = "dxapp." + credential_id + "." + secrets.token_urlsafe(48)
        now = datetime.now(timezone.utc)
        db.add(Credential(id=credential_id, tenant=identity[1], application=application,
                          digest=hashlib.sha256(token.encode()).hexdigest(), scopes=body.scopes,
                          revoked=False, created_at=now))
        event(db, identity, application, "issue_credential", {"credential_id": credential_id, "scopes": body.scopes})
        db.commit()
        return {"id": credential_id, "token": token, "scopes": body.scopes, "created_at": now}

    @app.get("/connections/applications/{application}/credentials")
    def credentials(application: str, identity=Depends(manager), db=Depends(session)):
        find(db, identity[1], application)
        return [{"id": item.id, "scopes": item.scopes, "revoked": item.revoked, "created_at": item.created_at}
                for item in db.scalars(select(Credential).where(Credential.tenant == identity[1],
                    Credential.application == application).order_by(Credential.created_at.desc()))]

    @app.post("/connections/applications/{application}/credentials/{credential_id}/revoke")
    def revoke(application: str, credential_id: str, identity=Depends(manager), db=Depends(session)):
        item = db.get(Credential, credential_id)
        if not item or item.tenant != identity[1] or item.application != application:
            raise HTTPException(404, detail="Credential not found")
        item.revoked = True
        event(db, identity, application, "revoke_credential", {"credential_id": credential_id})
        db.commit()
        return {"revoked": True}

    @app.get("/connections/resolve/{application}", dependencies=[Depends(gateway)], include_in_schema=False)
    def resolve(application: str, identity=Depends(caller), db=Depends(session)):
        row = find(db, identity[1], application)
        if not row.enabled:
            raise HTTPException(410, detail="Connected application is disabled")
        return {**describe(row), "upstream": f"http://{application}-backend:{row.manifest['backend_port']}",
                "upstream_secret": row.upstream_secret}

    @app.post("/connections/authorize", dependencies=[Depends(gateway)], include_in_schema=False)
    def authorize(body: AuthorizationRequest, db=Depends(session)):
        parts = body.token.split(".")
        item = db.get(Credential, parts[1]) if len(parts) == 3 and parts[0] == "dxapp" else None
        if (not item or item.revoked or not hmac.compare_digest(
                item.digest, hashlib.sha256(body.token.encode()).hexdigest())):
            raise HTTPException(401, detail="Invalid application credential")
        row = find(db, item.tenant, item.application)
        if not row.enabled:
            raise HTTPException(403, detail="Connected application is disabled")
        scopes = set(item.scopes) & set(row.manifest["scopes"])
        required = next((scope for service, method, pattern, scope in ROUTES
                         if service == body.service and method == body.method and re.fullmatch(pattern, body.path)), None)
        if not required or required not in scopes or any(x in body.path for x in ("%", "\\", "..")):
            raise HTTPException(403, detail="Application scope does not allow this operation")
        if body.user and "identity.delegate" not in scopes:
            raise HTTPException(403, detail="Identity delegation is not granted")
        roles = sorted(set(body.roles) & set(row.manifest["delegation_roles"])) if body.user else ["citizen"]
        return {"application": item.application, "tenant": item.tenant,
                "user": body.user or "application:" + item.application, "roles": roles,
                "record_kinds": row.manifest["record_kinds"], "workflow_keys": row.manifest["workflow_keys"],
                "package_ids": row.manifest.get("package_ids", [])}
