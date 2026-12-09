# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Security contract for tenant administration, including direct API abuse."""
import copy
import json
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from helpers import ROOT, load_module
from dxos_runtime import audit


class Directory:
    realm = "dxos"

    def __init__(self):
        self.users = {}
        self.role_map = {}
        self.groups = {}
        self.calls = []
        self.composites = set()
        self.fail_role_write = False
        self.fail_email = False
        for name, tenant, roles in [("manager-a", "tenant-a", ["tenant_admin"]),
                                     ("manager-b", "tenant-b", ["tenant_admin"]),
                                     ("person-a", "tenant-a", ["worker"]),
                                     ("person-b", "tenant-b", ["worker"]),
                                     ("platform-a", "tenant-a", ["admin"]),
                                     ("group-a", "tenant-a", ["worker"])]:
            self.users[name] = {"id": name, "username": name, "email": name + "@example.invalid",
                                "enabled": True, "attributes": {"tenant_id": [tenant], "private": ["hidden"]}}
            self.role_map[name] = roles
            self.groups[name] = []
        self.groups["group-a"] = [{"id": "inherited-group"}]

    def user(self, key):
        if key not in self.users:
            raise HTTPException(404, "User not found")
        return copy.deepcopy(self.users[key])

    def roles(self, key):
        values = [{"id": x, "name": x, "composite": x in self.composites} for x in self.role_map[key]]
        return {"realmMappings": values, "effectiveRealmMappings": values, "clientMappings": {}}

    def request(self, method, path, body=None, params=None, **kwargs):
        self.calls.append((method, path, copy.deepcopy(body), params))
        if path == "/roles":
            return [{"name": name, "composite": name in self.composites, "clientRole": False}
                    for name in ["worker", "reviewer", "admin", "unrelated-role"]]
        if path.startswith("/roles/"):
            name = path.rsplit("/", 1)[-1]
            return {"id": name, "name": name, "composite": name in self.composites, "clientRole": False}
        if path == "/users" and method == "GET":
            # Deliberately ignore q: the facade must also validate every returned tenant.
            return copy.deepcopy(list(self.users.values()))
        if path == "/users" and method == "POST":
            key = "created-user"
            self.users[key] = {"id": key, **copy.deepcopy(body)}
            self.role_map[key] = []
            self.groups[key] = [{"id": "default-citizens"}]
            return key
        parts = path.split("/")
        key = parts[2]
        if path.endswith("/groups"):
            return copy.deepcopy(self.groups[key])
        if "/groups/" in path and method == "DELETE":
            self.groups[key] = []
            return
        if path.endswith("/role-mappings/realm"):
            if self.fail_role_write:
                raise HTTPException(503, "Identity administration is unavailable")
            for role in body:
                if method == "POST" and role["name"] not in self.role_map[key]:
                    self.role_map[key].append(role["name"])
                if method == "DELETE" and role["name"] in self.role_map[key]:
                    self.role_map[key].remove(role["name"])
            return
        if path.endswith("/execute-actions-email"):
            if self.fail_email:
                raise HTTPException(503, "Identity operation failed; check service permissions and SMTP")
            return
        if path.endswith("/logout"):
            return
        if method == "PUT":
            self.users[key].update(copy.deepcopy(body))
            return
        raise AssertionError((method, path))


HEADERS = {"X-Internal-Secret": "identity-test-secret", "X-DXOS-User": "manager-a",
           "X-DXOS-Tenant": "tenant-a", "X-DXOS-Roles": "tenant_admin"}
PROFILE = {"email": "person-a@example.invalid", "first_name": "An", "last_name": "Nguyễn",
           "attributes": {"unit_id": "north"}}
CREATE = {**PROFILE, "username": "new-person", "roles": ["worker"]}


@pytest.mark.parametrize("tenant", [None, "", ["demo"], "tenant/escape"])
def test_gateway_never_defaults_a_tenant_administrator_to_demo(monkeypatch, tenant):
    monkeypatch.setenv("ALLOWED_CLIENT_IDS", "dxos-cli")
    gateway = load_module("identity_gateway_" + type(tenant).__name__ + str(bool(tenant)), ROOT / "gateway/app/main.py")
    monkeypatch.setattr(gateway.JWK_CLIENT, "get_signing_key_from_jwt", lambda _: SimpleNamespace(key="fixture"))
    monkeypatch.setattr(gateway.jwt, "decode", lambda *args, **kwargs: {
        "sub": "manager-a", "azp": "dxos-cli", "tenant_id": tenant,
        "realm_access": {"roles": ["tenant_admin"]}})
    with pytest.raises(HTTPException) as error:
        gateway.claims_from_authorization("Bearer fixture")
    assert error.value.status_code == 403


@pytest.fixture
def identity_stack(tmp_path, monkeypatch, request):
    policies = tmp_path / "policies.json"
    policies.write_text(json.dumps({tenant: {"label": tenant, "roles": {"worker": "Worker", "reviewer": "Reviewer"},
        "attributes": {"unit_id": {"label": "Unit", "choices": {"north": "North"}}}}
        for tenant in ["tenant-a", "tenant-b"]}), encoding="utf-8")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///" + (tmp_path / "identity.db").as_posix())
    monkeypatch.setenv("INTERNAL_GATEWAY_SECRET", "identity-test-secret")
    monkeypatch.setenv("IDENTITY_ADMIN_POLICY_FILE", str(policies))
    data = load_module("identity_data_" + request.node.name, ROOT / "data/app/main.py")
    directory = Directory()
    data.app.state.identity_admin = directory
    monkeypatch.setattr(data.app.state.archive, "start", lambda: None)
    monkeypatch.setattr(data.app.state.archive, "stop", lambda: None)
    with TestClient(data.app) as client:
        yield client, directory, data


def test_administration_requires_gateway_and_dedicated_role(identity_stack):
    client, _, _ = identity_stack
    assert client.get("/identity/users").status_code == 403
    for roles in ["citizen", "admin", "operator", ""]:
        assert client.get("/identity/users", headers={**HEADERS, "X-DXOS-Roles": roles}).status_code == 403
    assert client.get("/identity/users", headers={**HEADERS, "X-DXOS-Application": "foreign-app"}).status_code == 403


def test_actor_tenant_is_verified_against_keycloak(identity_stack):
    client, directory, _ = identity_stack
    assert client.get("/identity/policy", headers={**HEADERS, "X-DXOS-Tenant": "tenant-b"}).status_code == 403
    directory.users["manager-a"]["attributes"]["tenant_id"] = ["tenant-a", "tenant-b"]
    assert client.get("/identity/policy", headers=HEADERS).status_code == 403


@pytest.mark.parametrize("change", ["disabled", "revoked", "missing"])
def test_live_actor_changes_revoke_broker_access(identity_stack, change):
    client, directory, _ = identity_stack
    if change == "disabled":
        directory.users["manager-a"]["enabled"] = False
    elif change == "revoked":
        directory.role_map["manager-a"] = []
    else:
        directory.users.pop("manager-a")
    assert client.get("/identity/policy", headers=HEADERS).status_code == 403


def test_list_is_scoped_even_if_provider_returns_foreign_rows(identity_stack):
    client, directory, _ = identity_stack
    result = client.get("/identity/users?tenant_id=tenant-b&search=person", headers=HEADERS)
    assert result.status_code == 200
    users = result.json()["items"]
    assert "person-a" in {u["id"] for u in users}
    assert "person-b" not in {u["id"] for u in users}
    assert "private" not in str(users)
    query = next(p for m, path, b, p in directory.calls if path == "/users")
    assert query["q"] == "tenant_id:tenant-a"
    assert query["briefRepresentation"] == "false"


@pytest.mark.parametrize("method,path,body", [
    ("GET", "/identity/users/person-b", None),
    ("PUT", "/identity/users/person-b", PROFILE),
    ("PUT", "/identity/users/person-b/enabled", {"enabled": False}),
    ("PUT", "/identity/users/person-b/roles", {"role": "worker", "assigned": True}),
    ("POST", "/identity/users/person-b/password-reset", None),
])
def test_foreign_user_ids_are_inaccessible(identity_stack, method, path, body):
    client, directory, _ = identity_stack
    result = client.request(method, path, headers=HEADERS, json=body)
    assert result.status_code == 404
    assert not any(m != "GET" for m, *_ in directory.calls)


@pytest.mark.parametrize("extra", [{"tenant_id": "tenant-b"}, {"enabled": True},
                                   {"roles": ["admin"]}, {"credentials": []}])
def test_profile_rejects_protected_fields(identity_stack, extra):
    client, _, _ = identity_stack
    assert client.put("/identity/users/person-a", headers=HEADERS, json={**PROFILE, **extra}).status_code == 422


@pytest.mark.parametrize("user_id", ["manager-a", "platform-a", "group-a"])
def test_protected_self_and_group_accounts_cannot_be_changed(identity_stack, user_id):
    client, directory, _ = identity_stack
    result = client.put(f"/identity/users/{user_id}/enabled", headers=HEADERS, json={"enabled": False})
    assert result.status_code == 403
    assert directory.users[user_id]["enabled"]


def test_service_accounts_are_not_exposed(identity_stack):
    client, directory, _ = identity_stack
    directory.users["person-a"]["serviceAccountClientId"] = "confidential-service"
    assert client.get("/identity/users/person-a", headers=HEADERS).status_code == 404
    assert "person-a" not in {u["id"] for u in client.get("/identity/users", headers=HEADERS).json()["items"]}


@pytest.mark.parametrize("role", ["admin", "tenant_admin", "manage-users", "other-tenant-role"])
def test_role_allowlist_blocks_escalation(identity_stack, role):
    client, directory, _ = identity_stack
    assert client.put("/identity/users/person-a/roles", headers=HEADERS,
                      json={"role": role, "assigned": True}).status_code == 422
    assert directory.role_map["person-a"] == ["worker"]


def test_composite_role_cannot_bypass_allowlist(identity_stack):
    client, directory, _ = identity_stack
    directory.composites.add("reviewer")
    assert client.put("/identity/users/person-a/roles", headers=HEADERS,
                      json={"role": "reviewer", "assigned": True}).status_code == 422


def test_ui_policy_only_exposes_available_leaf_roles_in_the_allowlist(identity_stack):
    client, directory, _ = identity_stack
    directory.composites.add("reviewer")
    response = client.get("/identity/policy", headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["roles"] == {"worker": "Worker"}


def test_create_removes_default_groups_and_sets_server_owned_tenant(identity_stack):
    client, directory, _ = identity_stack
    response = client.post("/identity/users", headers=HEADERS, json=CREATE)
    assert response.status_code == 201, response.text
    user = directory.users[response.json()["id"]]
    assert user["attributes"]["tenant_id"] == ["tenant-a"]
    assert user["requiredActions"] == ["UPDATE_PASSWORD"]
    assert directory.groups[user["id"]] == []
    assert response.json()["roles"] == ["worker"]
    assert "credentials" not in user


@pytest.mark.parametrize("username", ["service-account-pretend", "SERVICE-ACCOUNT-pretend"])
def test_create_cannot_reserve_a_service_account_name(identity_stack, username):
    client, directory, _ = identity_stack
    assert client.post("/identity/users", headers=HEADERS, json={**CREATE, "username": username}).status_code == 422
    assert not any(method != "GET" for method, *_ in directory.calls)


def test_create_normalizes_case_before_confirming_provider_creation(identity_stack):
    client, _, _ = identity_stack
    response = client.post("/identity/users", headers=HEADERS, json={**CREATE, "username": "New.Person"})
    assert response.status_code == 201
    assert response.json()["username"] == "new.person"


def test_incomplete_creation_remains_disabled(identity_stack):
    client, directory, _ = identity_stack
    directory.fail_role_write = True
    assert client.post("/identity/users", headers=HEADERS, json=CREATE).status_code == 503
    assert directory.users["created-user"]["enabled"] is False


def test_profile_only_edits_policy_attributes_and_preserves_tenant(identity_stack):
    client, directory, _ = identity_stack
    assert client.put("/identity/users/person-a", headers=HEADERS, json=PROFILE).status_code == 200
    attrs = directory.users["person-a"]["attributes"]
    assert attrs == {"tenant_id": ["tenant-a"], "private": ["hidden"], "unit_id": ["north"]}
    for attrs in [{"tenant_id": "tenant-b"}, {"unit_id": "south"}, {"private": "edit"}]:
        assert client.put("/identity/users/person-a", headers=HEADERS,
                          json={**PROFILE, "attributes": attrs}).status_code == 422


def test_role_assignment_lock_and_audit_are_scoped(identity_stack):
    client, directory, data = identity_stack
    for assigned in [True, False]:
        result = client.put("/identity/users/person-a/roles", headers=HEADERS,
                            json={"role": "reviewer", "assigned": assigned})
        assert result.status_code == 200
        assert ("reviewer" in result.json()["roles"]) == assigned
    assert client.put("/identity/users/person-a/enabled", headers=HEADERS, json={"enabled": False}).status_code == 200
    assert ("POST", "/users/person-a/logout", None, None) in directory.calls
    history = client.get("/identity/audit", headers=HEADERS).json()["items"]
    assert len(history) == 6
    assert all(row["tenant"] == "tenant-a" and row["actor"] == "manager-a" for row in history)
    other = {**HEADERS, "X-DXOS-User": "manager-b", "X-DXOS-Tenant": "tenant-b"}
    assert client.get("/identity/audit", headers=other).json()["items"] == []
    with data.SessionLocal() as db:
        rows, checkpoint = audit.snapshot(db, "tenant-a", "data")
        assert audit.verify(rows, checkpoint)["valid"]


def test_email_reset_uses_fixed_action_and_audits_failure(identity_stack):
    client, directory, _ = identity_stack
    assert client.post("/identity/users/person-a/password-reset", headers=HEADERS).status_code == 202
    assert ("PUT", "/users/person-a/execute-actions-email", ["UPDATE_PASSWORD"], {"lifespan": 1800}) in directory.calls
    directory.fail_email = True
    assert client.post("/identity/users/person-a/password-reset", headers=HEADERS).status_code == 503
    rows = client.get("/identity/audit", headers=HEADERS).json()["items"]
    assert rows[0]["action"] == "identity.password_reset.failed"
