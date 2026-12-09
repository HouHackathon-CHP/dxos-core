# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

import sys
import io
import json
import pytest
from fastapi import HTTPException
from sqlalchemy import select
from dxos_runtime import audit
from helpers import headers
from test_archive import archive_stack

BODY = {"text": "Cần kiểm tra máy hỏng", "labels": ["repair", "monitor"], "examples": [
    {"label": "repair", "text": "Thiết bị hỏng cần sửa"}, {"label": "monitor", "text": "Theo dõi trạng thái thiết bị"}]}


def test_generic_inference_context_and_result_are_audited(archive_stack, monkeypatch):
    client, _, data = archive_stack
    provider = sys.modules[data.register_intelligence.__module__]
    seen = []
    def infer(body, identity):
        seen.append(identity)
        return {"format": "dxos.ai.classification.v1", "advisory": True, "model_version": "fixture",
                "abstained": False, "ranked_labels": [{"label": "repair", "score": 0.9}, {"label": "monitor", "score": 0.1}]}
    monkeypatch.setattr(provider, "classify_provider", infer)
    response = client.post("/intelligence/classify", headers=headers("alice"), json=BODY)
    assert response.status_code == 200, response.text
    assert seen[0][1] == "tenant-a"
    with data.SessionLocal() as db:
        row = db.scalar(select(audit.Entry).where(audit.Entry.resource_type == "inference"))
        assert row.resource_id == response.json()["request_id"]
        assert row.details["input"]["labels"] == ["repair", "monitor"]
        assert row.details["output"]["advisory"] is True
    assert client.post("/intelligence/classify", headers=headers("anonymous", roles="public"), json=BODY).status_code == 403
    assert client.post("/intelligence/classify", json=BODY).status_code == 403


def test_provider_missing_or_failed_does_not_fabricate_inference(archive_stack, monkeypatch):
    client, _, data = archive_stack
    monkeypatch.delenv("INTELLIGENCE_URL", raising=False)
    assert client.post("/intelligence/classify", headers=headers("alice"), json=BODY).status_code == 503
    with data.SessionLocal() as db:
        assert list(db.scalars(select(audit.Entry))) == []
    broken = {**BODY, "labels": ["repair", "other"]}
    assert client.post("/intelligence/classify", headers=headers("alice"), json=broken).status_code == 422


@pytest.mark.parametrize("corruption", [None, "label", "advisory", "nan"])
def test_provider_wire_context_and_untrusted_output_validation(archive_stack, monkeypatch, corruption):
    client, _, data = archive_stack
    provider = sys.modules[data.register_intelligence.__module__]
    monkeypatch.setenv("INTELLIGENCE_URL", "http://provider:8000")
    monkeypatch.setenv("INTELLIGENCE_SECRET", "provider-secret")
    result = {"format": "dxos.ai.classification.v1", "advisory": True, "model_version": "fixture",
              "abstained": False, "ranked_labels": [{"label": "repair", "score": 0.8}, {"label": "monitor", "score": 0.2}]}
    if corruption == "label":
        result["ranked_labels"][0]["label"] = "undeclared-command"
    elif corruption == "advisory":
        result["advisory"] = False
    elif corruption == "nan":
        result["ranked_labels"][0]["score"] = float("nan")
    def call(request, timeout):
        assert request.full_url == "http://provider:8000/capabilities/classify"
        assert request.get_header("X-dxos-tenant") == "tenant-a"
        assert request.get_header("X-internal-secret") == "provider-secret"
        return io.BytesIO(json.dumps(result).encode())
    monkeypatch.setattr(provider, "urlopen", call)
    response = client.post("/intelligence/classify", headers=headers("alice"), json=BODY)
    assert response.status_code == (200 if corruption is None else 503), response.text
