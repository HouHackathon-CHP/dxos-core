# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""API gateway: token validation, public route matching and configuration checks."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

from helpers import ROOT, load_module

PUBLIC = '{"opencity":{"tenant":"demo","paths":["bulletins","bulletins/{id}","bus/routes/{id}","parking/footprints"]}}'


@pytest.fixture()
def gateway(monkeypatch, request):
    monkeypatch.setenv("EXTRA_UPSTREAMS", '{"opencity":"http://opencity-backend:8000"}')
    monkeypatch.setenv("PUBLIC_GET_ROUTES", PUBLIC)
    return load_module(f"dxos_gateway_{request.node.name}", ROOT / "gateway/app/main.py")


@pytest.fixture()
def signer(gateway, monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        gateway, "JWK_CLIENT", SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=key.public_key()))
    )
    base = {
        "iss": gateway.ISSUER, "sub": "alice", "aud": gateway.API_AUDIENCE, "azp": "dxos-cli",
        "tenant_id": "tenant-a", "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
    }

    def sign(**changes):
        claims = {**base, **changes}
        claims = {k: v for k, v in claims.items() if v is not None}
        return "Bearer " + jwt.encode(claims, key, algorithm="RS256")

    return sign


@pytest.mark.parametrize(("path", "expected"), [
    ("bulletins", "demo"),
    ("bulletins/abc-123", "demo"),
    ("bulletins/2026:11.07_x", "demo"),
    ("bus/routes/42", "demo"),
    ("parking/footprints", "demo"),
    ("bulletins/abc/extra", None),
    ("bulletins/has space", None),
    ("bulletins/" + "x" * 129, None),
    ("bulletins/", None),
    ("bus/routes", None),
    ("reports", None),
    ("parking/{id}", None),
])
def test_public_route_matching(gateway, path, expected):
    assert gateway.public_tenant_for("opencity", path) == expected


def test_public_routes_reject_dot_segments(gateway):
    assert gateway.public_tenant_for("opencity", "bulletins/..") is None
    assert gateway.public_tenant_for("opencity", "bulletins/.") is None
    assert gateway.public_tenant_for("opencity", "bulletins/../reports") is None


def test_public_routes_only_exist_for_configured_services(gateway):
    assert gateway.public_tenant_for("data", "records") is None
    assert gateway.public_tenant_for("unknown", "bulletins") is None


@pytest.mark.parametrize("config", [
    '["not", "an", "object"]',
    '{"opencity":{"tenant":"bad tenant!","paths":["x"]}}',
    '{"opencity":{"tenant":"demo","paths":"bulletins"}}',
    '{"missing":{"tenant":"demo","paths":["x"]}}',
])
def test_invalid_public_route_configuration_fails_fast(monkeypatch, config):
    monkeypatch.setenv("EXTRA_UPSTREAMS", '{"opencity":"http://opencity-backend:8000"}')
    monkeypatch.setenv("PUBLIC_GET_ROUTES", config)
    with pytest.raises(ValueError):
        load_module("dxos_gateway_bad_public_config", ROOT / "gateway/app/main.py")


def test_extra_upstreams_must_be_an_object(monkeypatch):
    monkeypatch.setenv("EXTRA_UPSTREAMS", '["http://x"]')
    with pytest.raises(ValueError, match="JSON object"):
        load_module("dxos_gateway_bad_extra_type", ROOT / "gateway/app/main.py")


@pytest.mark.parametrize("header", [None, "", "Basic abc", "Bearer ", "Bearer    "])
def test_missing_or_malformed_bearer_is_401(gateway, header):
    with pytest.raises(HTTPException) as error:
        gateway.claims_from_authorization(header)
    assert error.value.status_code == 401


def test_expired_and_foreign_issuer_tokens_are_rejected(gateway, signer):
    for token in (
        signer(exp=datetime.now(timezone.utc) - timedelta(minutes=1)),
        signer(iss="https://evil.example/realms/dxos"),
        signer(sub=None),
    ):
        with pytest.raises(HTTPException) as error:
            gateway.claims_from_authorization(token)
        assert error.value.status_code == 401


def test_token_signed_by_another_key_is_rejected(gateway, signer, monkeypatch):
    token = signer()
    other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    monkeypatch.setattr(
        gateway, "JWK_CLIENT", SimpleNamespace(get_signing_key_from_jwt=lambda _: SimpleNamespace(key=other.public_key()))
    )
    with pytest.raises(HTTPException) as error:
        gateway.claims_from_authorization(token)
    assert error.value.status_code == 401


@pytest.mark.parametrize("tenant", ["", "has space", "x" * 65, 123])
def test_invalid_tenant_claim_falls_back_to_demo(gateway, signer, tenant):
    assert gateway.claims_from_authorization(signer(tenant_id=tenant))["tenant_id"] == "demo"


def test_valid_unit_claim_is_kept(gateway, signer):
    assert gateway.claims_from_authorization(signer(unit_id="environment"))["unit_id"] == "environment"


def test_health(gateway):
    from fastapi.testclient import TestClient

    with TestClient(gateway.app) as client:
        assert client.get("/health").json() == {"status": "ok", "service": "gateway"}
