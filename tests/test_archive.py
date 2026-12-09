# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Verify source transactions, pinned history, cold reads and tenant boundaries."""

import copy
import json
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from dxos_runtime import audit

from helpers import ROOT, SECRET, headers, load_module
import sys
sys.path.insert(0, str(ROOT / "scripts"))
from verify_archive import verify as verify_offline

ADMIN = headers("admin", roles="admin")


@pytest.fixture()
def archive_stack(tmp_path, monkeypatch):
    monkeypatch.setenv("INTERNAL_GATEWAY_SECRET", SECRET)
    monkeypatch.setenv("ARCHIVE_INTERVAL_SECONDS", "0")
    monkeypatch.setenv("ARCHIVE_PATH", str(tmp_path / "archive"))
    monkeypatch.setenv("AUDIT_KEY_PATH", str(tmp_path / "key.pem"))
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "data.sqlite").as_posix())
    data = load_module("archive_data_" + uuid4().hex, ROOT / "data/app/main.py")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "workflow.sqlite").as_posix())
    monkeypatch.setenv("DEFINITIONS_DIR", str(ROOT / "workflow/definitions"))
    monkeypatch.setenv("WORKFLOW_REPORT_ENGINE", "json")
    workflow = load_module("archive_workflow_" + uuid4().hex, ROOT / "workflow/app/main.py")
    with TestClient(workflow.app) as wc, TestClient(data.app) as dc:
        def source(path, tenant):
            response = wc.get("/audit/" + path, headers=headers("archive-worker", tenant=tenant, roles="admin"))
            response.raise_for_status()
            return response.json()
        monkeypatch.setattr(data.app.state.archive, "workflow", source)
        yield dc, wc, data


def record(dc, tenant="tenant-a", name="Phản ánh rác thải"):
    result = dc.post("/records", headers=headers("citizen", tenant=tenant), json={"kind": "field-report", "payload": {"title": name}})
    assert result.status_code == 201, result.text
    return result.json()


def export(dc):
    result = dc.post("/analytics/exports", headers=ADMIN)
    assert result.status_code == 201, result.text
    return result.json()


def test_report_drills_to_frozen_source_after_operational_sources_stop(archive_stack, monkeypatch):
    dc, wc, data = archive_stack
    item = record(dc)
    started = wc.post("/instances", headers=headers("citizen"), json={"definition_key": "report-handling", "reference_id": item["id"]})
    assert started.status_code == 201
    snapshot = export(dc)
    assert snapshot["rows"] == 2
    assert export(dc)["created"] is False  # unchanged heads do not duplicate exports
    def unavailable(*args):
        raise AssertionError("An analytical read touched an operational source")
    monkeypatch.setattr(data.app.state.archive, "sources", unavailable)
    monkeypatch.setattr(data.engine, "connect", unavailable)
    url = "/analytics/exports/" + snapshot["id"]
    report = dc.get(url + "/report", headers=ADMIN).json()
    assert report["total"] == 2
    assert {g["value"]: g["count"] for g in report["groups"]} == {"field-report": 1, "workflow-instance": 1}
    rows = dc.get(url + "/events?group_by=resource_type&value=field-report", headers=ADMIN).json()
    assert rows[0]["resource_id"] == item["id"]
    assert rows[0]["details"]["payload"]["title"] == "Phản ánh rác thải"
    workflow = dc.get(url + "/events?group_by=stream&value=workflow", headers=ADMIN).json()
    assert workflow[0]["details"]["reference_id"] == item["id"]
    verified = dc.get(url + "/verify", headers=ADMIN)
    assert verified.json()["valid"] is True
    assert dc.get(url + "/verify?expected_sha256=" + "a" * 64, headers=ADMIN).status_code == 409
    store = data.app.state.archive.store
    manifest, _ = store.paths("tenant-a", snapshot["id"])
    assert verify_offline(manifest.parent, store.key()["public_key"], verified.json()["manifest_sha256"])["valid"]


@pytest.mark.parametrize("tamper", ["edit", "delete", "recompute"])
def test_signed_checkpoint_detects_live_rewrites(archive_stack, tamper):
    dc, _, data = archive_stack
    record(dc)
    record(dc, name="Trạm quan trắc môi trường")
    snapshot = export(dc)
    with data.SessionLocal() as db:
        rows = list(db.scalars(select(audit.Entry).order_by(audit.Entry.seq)))
        if tamper == "delete":
            db.delete(rows[0])
        else:
            rows[0].details = {"payload": {"title": "Sửa ngầm"}}
            if tamper == "recompute":
                previous = audit.GENESIS
                for row in rows:
                    row.prev_hash = previous
                    row.hash = audit.digest(audit.view(row))
                    previous = row.hash
                db.get(audit.Head, ("tenant-a", "data")).hash = previous
        db.commit()
    check = dc.get("/audit/verify", headers=ADMIN).json()
    assert check["valid"] is False
    assert dc.post("/analytics/exports", headers=ADMIN).status_code == 409
    assert dc.get(f"/analytics/exports/{snapshot['id']}/verify", headers=ADMIN).json()["valid"] is True


@pytest.mark.parametrize("target", ["parquet", "manifest", "signature", "ancestor"])
def test_archive_damage_never_looks_like_an_empty_report(archive_stack, target):
    dc, _, data = archive_stack
    record(dc)
    first = export(dc)
    record(dc, name="Another report")
    latest = export(dc)
    store = data.app.state.archive.store
    manifest, parquet = store.paths("tenant-a", latest["id"])
    if target == "parquet":
        parquet.write_bytes(parquet.read_bytes() + b"tampered")
    elif target == "ancestor":
        store.paths("tenant-a", first["id"])[0].unlink()
    else:
        envelope = json.loads(manifest.read_bytes())
        if target == "manifest":
            envelope["document"]["rows"] = 0
        else:
            envelope["signature"] = "A" * 88
        manifest.write_bytes(audit.canonical(envelope))
    assert dc.get(f"/analytics/exports/{latest['id']}/verify", headers=ADMIN).status_code == 409
    if target != "ancestor":
        assert dc.get(f"/analytics/exports/{latest['id']}/report", headers=ADMIN).status_code == 409


def test_admin_and_tenant_boundaries_and_fixed_sql(archive_stack):
    dc, wc, _ = archive_stack
    record(dc)
    snapshot = export(dc)
    for path in ("/audit/verify", "/audit/key", "/analytics/exports", f"/analytics/exports/{snapshot['id']}/report"):
        assert dc.get(path, headers=headers("citizen")).status_code == 403
        assert dc.get(path).status_code == 403
    other_admin = headers("other-admin", tenant="tenant-b", roles="admin")
    assert dc.get("/analytics/exports", headers=other_admin).json() == []
    assert dc.get(f"/analytics/exports/{snapshot['id']}/events", headers=other_admin).status_code == 409
    assert dc.get(f"/analytics/exports/{snapshot['id']}/report?group_by=read_csv('/etc/passwd')", headers=ADMIN).status_code == 409
    assert wc.get("/audit/_tenants", headers=ADMIN).status_code == 403


def test_rollback_does_not_leave_an_audit_event(archive_stack):
    dc, _, data = archive_stack
    item = record(dc)
    with data.SessionLocal() as db:
        row = db.get(data.Record, item["id"])
        row.payload = {"title": "Should roll back"}
        audit.append(db, tenant="tenant-a", stream="data", event_id=str(uuid4()), resource_type="field-report",
                     resource_id=row.id, actor="operator", action="update", details={"payload": row.payload})
        db.rollback()
    assert export(dc)["rows"] == 1
    assert dc.get("/records/" + item["id"], headers=ADMIN).json()["payload"]["title"] == "Phản ánh rác thải"


def test_signatures_require_an_independently_trusted_key(tmp_path):
    first, second = tmp_path / "first.pem", tmp_path / "second.pem"
    document = {"tenant": "demo", "seq": 5, "hash": "abc"}
    envelope = audit.seal(document, first)
    assert audit.verify_seal(envelope, audit.public_key(first)["public_key"])
    assert not audit.verify_seal(envelope, audit.public_key(second)["public_key"])
    forged = copy.deepcopy(envelope)
    forged["document"]["seq"] = 1
    assert not audit.verify_seal(forged, audit.public_key(first)["public_key"])


def test_missing_latest_pointer_fails_closed_instead_of_resetting_history(archive_stack):
    dc, _, data = archive_stack
    record(dc)
    export(dc)
    (data.app.state.archive.store.directory("tenant-a") / "latest.json").unlink()
    assert dc.get("/analytics/exports", headers=ADMIN).status_code == 409
    assert dc.post("/analytics/exports", headers=ADMIN).status_code == 409
