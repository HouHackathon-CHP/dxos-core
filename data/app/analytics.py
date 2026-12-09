# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Tenant administration for the archive; analytical reads do not query OLTP."""

import json
import logging
import os
import threading
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from fastapi import Depends, HTTPException, Query
from sqlalchemy import String, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column
from dxos_runtime import audit

from .archive import ArchiveError, ArchiveStore

log = logging.getLogger(__name__)


class Base(DeclarativeBase):
    pass


class ArchiveLock(Base):
    __tablename__ = "archive_tenant_locks"
    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)


class ArchiveService:
    def __init__(self, engine, secret):
        self.engine, self.secret = engine, secret
        self.workflow_url = os.getenv("WORKFLOW_URL", "http://workflow:8000").rstrip("/")
        self.store = ArchiveStore(os.getenv("ARCHIVE_PATH", ".state/archive"), os.getenv("AUDIT_KEY_PATH", ".state/audit-signing.pem"))
        self.interval = max(0, int(os.getenv("ARCHIVE_INTERVAL_SECONDS", "0")))
        self.stopped = threading.Event()
        self.thread = None

    def workflow(self, path, tenant):
        request = Request(self.workflow_url + "/audit/" + path, headers={
            "X-Internal-Secret": self.secret, "X-DXOS-User": "archive-worker",
            "X-DXOS-Tenant": tenant, "X-DXOS-Roles": "admin"})
        try:
            with urlopen(request, timeout=15) as response:
                content = response.read(64 * 1024 * 1024 + 1)
                if len(content) > 64 * 1024 * 1024:
                    raise HTTPException(413, detail="Workflow snapshot exceeds 64 MiB")
                return json.loads(content)
        except HTTPError as exc:
            if exc.code == 413:
                raise HTTPException(413, detail="Workflow audit exceeds snapshot limit") from exc
            raise HTTPException(503, detail="Workflow audit source unavailable") from exc
        except (URLError, TimeoutError, ValueError) as exc:
            raise HTTPException(503, detail="Workflow audit source unavailable") from exc

    def sources(self, db, tenant):
        try:
            entries, checkpoint = audit.snapshot(db, tenant, "data")
        except ValueError as exc:
            raise HTTPException(413, detail=str(exc)) from exc
        return [{"entries": entries, "checkpoint": checkpoint}, self.workflow("snapshot", tenant)]

    def export(self, tenant):
        with Session(self.engine) as db:
            db.execute(text("INSERT INTO archive_tenant_locks (tenant) VALUES (:tenant) ON CONFLICT (tenant) DO NOTHING"), {"tenant": tenant})
            db.scalar(select(ArchiveLock).where(ArchiveLock.tenant == tenant).with_for_update())
            result = self.store.export(tenant, self.sources(db, tenant))
            db.commit()
            return result

    def verify_live(self, tenant):
        with Session(self.engine) as db:
            snapshots = self.sources(db, tenant)
        latest = self.store.latest(tenant)
        previous = self.store.verify(tenant, latest["id"], latest["manifest_sha256"])["manifest"] if latest else None
        checks = []
        for item in snapshots:
            rows, head = item["entries"], item["checkpoint"]
            check = {**head, **audit.verify(rows, head)}
            old = next((h for h in previous["checkpoints"] if h["stream"] == head["stream"]), None) if previous else None
            if old:
                anchor = next((row["hash"] for row in rows if row["seq"] == old["seq"]), audit.GENESIS)
                check["matches_checkpoint"] = head["seq"] >= old["seq"] and anchor == old["hash"]
            checks.append(check)
        return {"valid": all(c["valid"] and c.get("matches_checkpoint", True) for c in checks),
                "streams": checks, "checkpoint": latest, "key": self.store.key(),
                "coverage": "Only events recorded since audit activation are covered"}

    def start(self):
        Base.metadata.create_all(self.engine)
        if self.interval:
            self.thread = threading.Thread(target=self.work, daemon=True, name="archive-worker")
            self.thread.start()

    def work(self):
        while not self.stopped.wait(self.interval):
            try:
                with Session(self.engine) as db:
                    tenants = set(db.scalars(select(audit.Head.tenant).where(audit.Head.stream == "data")))
                tenants.update(self.workflow("_tenants", "system"))
                for tenant in tenants:
                    if self.stopped.is_set():
                        return
                    try:
                        self.export(tenant)
                    except Exception:
                        log.exception("Archive export failed for a tenant")
            except Exception:
                log.exception("Archive worker could not discover source tenants")

    def stop(self):
        self.stopped.set()
        if self.thread:
            self.thread.join(timeout=20)


def register_analytics(app, engine, caller, secret):
    service = ArchiveService(engine, secret)
    app.state.archive = service

    def manager(identity=Depends(caller)):
        if "admin" not in identity[2]:
            raise HTTPException(403, detail="Tenant administrator required")
        return identity

    def safe(task):
        try:
            return task()
        except ArchiveError as exc:
            raise HTTPException(409, detail=str(exc)) from exc

    @app.get("/audit/verify")
    def verify_live(identity=Depends(manager)):
        return safe(lambda: service.verify_live(identity[1]))

    @app.get("/audit/key")
    def key(identity=Depends(manager)):
        return service.store.key()

    @app.post("/analytics/exports", status_code=201)
    def export(identity=Depends(manager)):
        return safe(lambda: service.export(identity[1]))

    @app.get("/analytics/exports")
    def exports(identity=Depends(manager)):
        return safe(lambda: service.store.list(identity[1]))

    @app.get("/analytics/exports/{export_id}/verify")
    def verify(export_id: str, expected_sha256: str | None = Query(None, pattern="^[a-f0-9]{64}$"), identity=Depends(manager)):
        return safe(lambda: service.store.verify(identity[1], export_id, expected_sha256))

    @app.get("/analytics/exports/{export_id}/report")
    def report(export_id: str, group_by: str = "resource_type", identity=Depends(manager)):
        return safe(lambda: service.store.report(identity[1], export_id, group_by))

    @app.get("/analytics/exports/{export_id}/events")
    def events(export_id: str, group_by: str | None = None, value: str | None = Query(None, max_length=128),
               resource_id: str | None = Query(None, max_length=128), offset: int = Query(0, ge=0, le=100000),
               limit: int = Query(100, ge=1, le=200), identity=Depends(manager)):
        return safe(lambda: service.store.events(identity[1], export_id, group_by=group_by, value=value,
                                                resource_id=resource_id, offset=offset, limit=limit))
