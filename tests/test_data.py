# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Data service: records, history and S3 objects with tenant isolation."""

import io

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi.testclient import TestClient
from sqlalchemy import event

from helpers import ROOT, SECRET, headers, load_module


class FakeS3:
    """In-memory stand-in for the parts of the S3 API the data service uses."""

    def __init__(self):
        self.buckets: set[str] = set()
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}

    def head_bucket(self, Bucket):
        if Bucket not in self.buckets:
            raise ClientError({"Error": {"Code": "404"}}, "HeadBucket")

    def create_bucket(self, Bucket):
        self.buckets.add(Bucket)

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[(Bucket, Key)] = (Body, ContentType)

    def get_object(self, Bucket, Key):
        body, _ = self.objects[(Bucket, Key)]

        class Stream:
            def iter_chunks(self):
                yield body

        return {"Body": Stream()}


@pytest.fixture()
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'data.db'}")
    monkeypatch.setenv("INTERNAL_GATEWAY_SECRET", SECRET)
    module = load_module(f"dxos_data_{tmp_path.name}", ROOT / "data/app/main.py")
    event.listen(module.engine, "connect", lambda connection, _: connection.execute("PRAGMA foreign_keys=ON"))
    s3 = FakeS3()
    monkeypatch.setattr(module, "s3_client", lambda: s3)
    monkeypatch.setattr(module, "scan", lambda _: None)
    module.fake_s3 = s3
    return module


def create(client, user="alice", tenant="tenant-a", payload=None):
    response = client.post("/records", json={"kind": "report", "payload": payload or {"title": "Ổ gà"}},
                           headers=headers(user, tenant))
    assert response.status_code == 201
    return response.json()


def test_record_validation(data):
    with TestClient(data.app) as client:
        assert client.post("/records", json={"kind": "", "payload": {}}, headers=headers("alice")).status_code == 422
        assert client.post("/records", json={"kind": "x" * 129, "payload": {}}, headers=headers("alice")).status_code == 422
        assert client.post("/records", json={"kind": "report"}, headers=headers("alice")).status_code == 422


def test_unicode_payload_round_trips(data):
    with TestClient(data.app) as client:
        record = create(client, payload={"title": "Đèn đường hỏng", "lat": 21.03, "tags": ["chiếu sáng"]})
        fetched = client.get(f"/records/{record['id']}", headers=headers("alice")).json()
        assert fetched["payload"] == {"title": "Đèn đường hỏng", "lat": 21.03, "tags": ["chiếu sáng"]}
        assert fetched["created_by"] == "alice"


def test_other_tenant_cannot_update_or_read_history(data):
    with TestClient(data.app) as client:
        record = create(client)
        foreign = headers("mallory", "tenant-b", "admin")
        assert client.patch(f"/records/{record['id']}", json={"payload": {}}, headers=foreign).status_code == 404
        assert client.get(f"/records/{record['id']}/history", headers=foreign).status_code == 404
        assert client.get(f"/records/{record['id']}", headers=headers("alice")).json()["payload"] == {"title": "Ổ gà"}


def test_operator_update_is_attributed_in_history(data):
    with TestClient(data.app) as client:
        record = create(client)
        response = client.patch(f"/records/{record['id']}", json={"payload": {"title": "Đã sửa"}},
                                headers=headers("op", roles="operator"))
        assert response.status_code == 200
        history = client.get(f"/records/{record['id']}/history", headers=headers("alice")).json()
        assert [(row["action"], row["actor"]) for row in history] == [("create", "alice"), ("update", "op")]


def test_object_upload_and_download(data):
    with TestClient(data.app) as client:
        record = create(client)
        uploaded = client.post(
            f"/objects?record_id={record['id']}", files={"file": ("photo.jpg", b"\xff\xd8jpeg", "image/jpeg")},
            headers=headers("alice"),
        )
        assert uploaded.status_code == 201
        body = uploaded.json()
        assert body["size"] == 6 and body["content_type"] == "image/jpeg" and body["record_id"] == record["id"]
        assert ("dxos-objects", f"tenant-a/{body['id']}") in data.fake_s3.objects
        download = client.get(f"/objects/{body['id']}", headers=headers("alice"))
        assert download.status_code == 200
        assert download.content == b"\xff\xd8jpeg"
        assert download.headers["content-type"] == "image/jpeg"


def test_objects_are_private_to_owner_and_tenant(data):
    with TestClient(data.app) as client:
        uploaded = client.post("/objects", files={"file": ("a.txt", b"hello", "text/plain")}, headers=headers("alice")).json()
        assert client.get(f"/objects/{uploaded['id']}", headers=headers("bob")).status_code == 404
        assert client.get(f"/objects/{uploaded['id']}", headers=headers("op", "tenant-b", "operator")).status_code == 404
        assert client.get(f"/objects/{uploaded['id']}", headers=headers("op", roles="operator")).status_code == 200


def test_cannot_attach_to_someone_elses_record(data):
    with TestClient(data.app) as client:
        record = create(client)
        response = client.post(f"/objects?record_id={record['id']}", files={"file": ("a.txt", b"x", "text/plain")},
                               headers=headers("bob"))
        assert response.status_code == 404
        assert data.fake_s3.objects == {}


def test_upload_size_limit(data, monkeypatch):
    monkeypatch.setattr(data, "MAX_UPLOAD_BYTES", 8)
    with TestClient(data.app) as client:
        too_big = client.post("/objects", files={"file": ("big.bin", io.BytesIO(b"0123456789"), "application/octet-stream")},
                              headers=headers("alice"))
        assert too_big.status_code == 413
        ok = client.post("/objects", files={"file": ("small.bin", b"01234567", "application/octet-stream")},
                         headers=headers("alice"))
        assert ok.status_code == 201


def test_storage_outage_returns_503(data, monkeypatch):
    def broken():
        raise EndpointConnectionError(endpoint_url="http://object-store:8333")

    monkeypatch.setattr(data, "s3_client", broken)
    with TestClient(data.app) as client:
        response = client.post("/objects", files={"file": ("a.txt", b"x", "text/plain")}, headers=headers("alice"))
        assert response.status_code == 503


def test_ensure_bucket_creates_missing_bucket_only(data):
    data.ensure_bucket(data.fake_s3)
    assert data.fake_s3.buckets == {"dxos-objects"}

    class Denied(FakeS3):
        def head_bucket(self, Bucket):
            raise ClientError({"Error": {"Code": "403"}}, "HeadBucket")

    with pytest.raises(ClientError):
        data.ensure_bucket(Denied())


def test_requires_gateway_secret(data):
    with TestClient(data.app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "data"}
        assert client.get("/records", headers={**headers("alice"), "X-Internal-Secret": "forged"}).status_code == 403
        no_user = {key: value for key, value in headers("alice").items() if key != "X-DXOS-User"}
        assert client.get("/records", headers=no_user).status_code == 403


def test_empty_secret_configuration_denies_everything(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'data.db'}")
    monkeypatch.setenv("INTERNAL_GATEWAY_SECRET", "")
    module = load_module("dxos_data_no_secret", ROOT / "data/app/main.py")
    with TestClient(module.app) as client:
        assert client.get("/records", headers={**headers("alice"), "X-Internal-Secret": ""}).status_code == 403
