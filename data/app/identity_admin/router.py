# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Public identity facade: actor/target tenant checks, leaf-role allowlists and audit."""
from contextlib import contextmanager
import os
import re
from uuid import uuid4

from fastapi import Depends, HTTPException, Query
from pydantic import Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from dxos_runtime import audit
from .keycloak import Keycloak
from .policy import PROTECTED, Strict, load_policy


class Profile(Strict):
    first_name: str = Field(default="", max_length=100)
    last_name: str = Field(default="", max_length=100)
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    attributes: dict[str, str] = Field(default_factory=dict, max_length=20)


class CreateUser(Profile):
    username: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.@-]{2,63}$")
    roles: list[str] = Field(default_factory=list, max_length=100)

    @field_validator("username")
    @classmethod
    def safe_username(cls, value):
        # Keycloak's local user store normalizes usernames to lowercase.
        value = value.lower()
        if value.startswith("service-account-"):
            raise ValueError("Service account names are reserved")
        return value


class Enabled(Strict):
    enabled: bool


class RoleChange(Strict):
    role: str = Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")
    assigned: bool


def register_identity_admin(app, engine, caller):
    app.state.identity_admin = Keycloak()
    policy_file = os.getenv("IDENTITY_ADMIN_POLICY_FILE", "/service/identity/tenant-admin-policies.json")
    app.state.identity_admin_policy_file = policy_file

    def scoped(user, tenant):
        return (user.get("attributes", {}).get("tenant_id") == [tenant]
                and not user.get("serviceAccountClientId")
                and not user.get("username", "").startswith("service-account-"))

    def manager(identity=Depends(caller)):
        actor, tenant, roles = identity
        if getattr(identity, "application", "") or "tenant_admin" not in roles:
            raise HTTPException(403, "Tenant administrator role required")
        kc = app.state.identity_admin
        try:
            user = kc.user(actor)
        except HTTPException as exc:
            if exc.status_code == 404:
                raise HTTPException(403, "Tenant administrator is not active") from exc
            raise
        # No fallback tenant: authoritative user attributes must match the signed context.
        if not scoped(user, tenant) or not user.get("enabled"):
            raise HTTPException(403, "Tenant administrator is not active in this tenant")
        current = kc.roles(actor)
        if "tenant_admin" not in {r["name"] for r in current.get("realmMappings", [])}:
            raise HTTPException(403, "Tenant administrator permission was revoked")
        return actor, tenant, load_policy(app.state.identity_admin_policy_file, tenant)

    def target(user_id, tenant):
        kc = app.state.identity_admin
        user = kc.user(user_id)
        if not scoped(user, tenant):
            raise HTTPException(404, "User not found")
        return user

    def describe(user, policy):
        kc = app.state.identity_admin
        mapping = kc.roles(user["id"])
        realm = mapping.get("realmMappings", [])
        effective = mapping.get("effectiveRealmMappings", realm)
        baseline = {"offline_access", "uma_authorization", f"default-roles-{kc.realm}"}
        privileged = any(r["name"] in PROTECTED - baseline or
                         r["name"] not in policy.roles and r["name"] not in baseline or
                         r.get("composite", False) and r["name"] not in baseline for r in effective)
        privileged |= any(name != "account" and entry.get("mappings")
                          for name, entry in mapping.get("clientMappings", {}).items())
        # Existing groups can carry inherited roles/attributes. They remain platform-managed;
        # this facade neither edits memberships nor guesses permissions inherited from them.
        groups = kc.request("GET", f"/users/{user['id']}/groups", params={"max": 1})
        can_manage = not privileged and not groups
        return {
            "id": user["id"], "username": user["username"],
            "first_name": user.get("firstName", ""), "last_name": user.get("lastName", ""),
            "email": user.get("email", ""), "enabled": user.get("enabled", False),
            "email_verified": user.get("emailVerified", False),
            "roles": sorted(r["name"] for r in realm if r["name"] in policy.roles),
            "attributes": {key: user.get("attributes", {}).get(key, [""])[0]
                           for key in policy.attributes if user.get("attributes", {}).get(key)},
            "can_manage": bool(can_manage),
        }

    def editable(user_id, actor, tenant, policy):
        user = target(user_id, tenant)
        if user_id == actor or not describe(user, policy)["can_manage"]:
            raise HTTPException(403, "This account is managed by the platform administrator")
        return user

    def allowed_roles(names, policy):
        if len(names) != len(set(names)) or set(names) - policy.roles.keys():
            raise HTTPException(422, "Role is outside the tenant policy")
        result = []
        for name in names:
            role = app.state.identity_admin.request("GET", "/roles/" + name)
            # Leaf realm roles only: composite/client roles can hide broader privileges.
            if role.get("composite") or role.get("clientRole") or role.get("name") != name:
                raise HTTPException(422, "Only non-composite business realm roles may be assigned")
            result.append({"id": role["id"], "name": role["name"]})
        return result

    def log(actor, tenant, user_id, action, details):
        with Session(engine) as db:
            audit.append(db, tenant=tenant, stream="data", event_id=str(uuid4()),
                         resource_type="identity.user", resource_id=user_id,
                         actor=actor, action=action, details=details)
            db.commit()

    @contextmanager
    def operation(actor, tenant, user_id, action, details=None):
        operation_id = str(uuid4())
        detail = {"operation_id": operation_id, **(details or {})}
        # Keycloak and audit DB are separate systems: retain intent before the external write.
        log(actor, tenant, user_id, action + ".requested", detail)
        try:
            yield operation_id
        except Exception:
            log(actor, tenant, user_id, action + ".failed", detail)
            raise
        log(actor, tenant, user_id, action + ".completed", detail)

    @app.get("/identity/policy", tags=["Tenant Identity"])
    def policy_view(context=Depends(manager)):
        _, tenant, policy = context
        available = {r["name"] for r in app.state.identity_admin.request("GET", "/roles", params={"max": 1000})
                     if not r.get("composite") and not r.get("clientRole")}
        return {"tenant": tenant, **policy.model_dump(),
                "roles": {name: label for name, label in policy.roles.items() if name in available}}

    @app.get("/identity/users", tags=["Tenant Identity"])
    def users(first: int = Query(0, ge=0, le=100000), limit: int = Query(20, ge=1, le=50),
              search: str = Query("", max_length=100), context=Depends(manager)):
        _, tenant, policy = context
        rows = app.state.identity_admin.request("GET", "/users", params={
            "q": "tenant_id:" + tenant, "first": first, "max": limit + 1,
            "briefRepresentation": "false", **({"search": search} if search else {})})
        visible = [u for u in rows if scoped(u, tenant)]
        return {"items": [describe(u, policy) for u in visible[:limit]],
                "has_more": len(visible) > limit, "first": first, "limit": limit}

    @app.get("/identity/users/{user_id}", tags=["Tenant Identity"])
    def user_detail(user_id: str, context=Depends(manager)):
        _, tenant, policy = context
        return describe(target(user_id, tenant), policy)

    @app.post("/identity/users", status_code=201, tags=["Tenant Identity"])
    def create(body: CreateUser, context=Depends(manager)):
        actor, tenant, policy = context
        policy.validate_attributes(body.attributes)
        roles = allowed_roles(body.roles, policy)
        kc = app.state.identity_admin
        attrs = {key: [value] for key, value in body.attributes.items()}
        attrs["tenant_id"] = [tenant]
        with operation(actor, tenant, "new-user", "identity.create", {"roles": body.roles}) as operation_id:
            user_id = kc.request("POST", "/users", {
                "username": body.username, "email": body.email, "emailVerified": False,
                "firstName": body.first_name, "lastName": body.last_name, "enabled": False,
                "attributes": attrs, "requiredActions": ["UPDATE_PASSWORD"]}, location=True)
            user = target(user_id, tenant)
            if user.get("username") != body.username:
                raise HTTPException(503, "Identity provider did not confirm creation")
            try:
                for group in kc.request("GET", f"/users/{user_id}/groups"):
                    kc.request("DELETE", f"/users/{user_id}/groups/{group['id']}")
                if roles:
                    kc.request("POST", f"/users/{user_id}/role-mappings/realm", roles)
                if not describe(target(user_id, tenant), policy)["can_manage"]:
                    raise HTTPException(503, "New account has unexpected inherited permissions")
                kc.request("PUT", f"/users/{user_id}", {"enabled": True})
            except Exception:
                # Fail closed: account was created disabled; never enable a partially configured user.
                raise
            log(actor, tenant, user_id, "identity.created", {"roles": body.roles, "operation_id": operation_id})
        return describe(target(user_id, tenant), policy)

    @app.put("/identity/users/{user_id}", tags=["Tenant Identity"])
    def update(user_id: str, body: Profile, context=Depends(manager)):
        actor, tenant, policy = context
        policy.validate_attributes(body.attributes)
        user = editable(user_id, actor, tenant, policy)
        attrs = dict(user.get("attributes", {}))
        for key in policy.attributes:
            attrs.pop(key, None)
        attrs.update({key: [value] for key, value in body.attributes.items()})
        content = {"firstName": body.first_name, "lastName": body.last_name,
                   "email": body.email, "attributes": attrs}
        if body.email != user.get("email"):
            content["emailVerified"] = False
        with operation(actor, tenant, user_id, "identity.profile"):
            app.state.identity_admin.request("PUT", f"/users/{user_id}", content)
        return describe(target(user_id, tenant), policy)

    @app.put("/identity/users/{user_id}/enabled", tags=["Tenant Identity"])
    def enable(user_id: str, body: Enabled, context=Depends(manager)):
        actor, tenant, policy = context
        editable(user_id, actor, tenant, policy)
        with operation(actor, tenant, user_id, "identity.enabled", {"enabled": body.enabled}):
            kc = app.state.identity_admin
            kc.request("PUT", f"/users/{user_id}", {"enabled": body.enabled})
            if not body.enabled:
                kc.request("POST", f"/users/{user_id}/logout")
        return describe(target(user_id, tenant), policy)

    @app.put("/identity/users/{user_id}/roles", tags=["Tenant Identity"])
    def change_role(user_id: str, body: RoleChange, context=Depends(manager)):
        actor, tenant, policy = context
        roles = allowed_roles([body.role], policy)
        editable(user_id, actor, tenant, policy)
        with operation(actor, tenant, user_id, "identity.role", body.model_dump()):
            app.state.identity_admin.request("POST" if body.assigned else "DELETE",
                                             f"/users/{user_id}/role-mappings/realm", roles)
        return describe(target(user_id, tenant), policy)

    @app.post("/identity/users/{user_id}/password-reset", status_code=202, tags=["Tenant Identity"])
    def password_reset(user_id: str, context=Depends(manager)):
        actor, tenant, policy = context
        editable(user_id, actor, tenant, policy)
        with operation(actor, tenant, user_id, "identity.password_reset"):
            app.state.identity_admin.request("PUT", f"/users/{user_id}/execute-actions-email",
                                             ["UPDATE_PASSWORD"], params={"lifespan": 1800})
        return {"status": "email_requested"}

    @app.get("/identity/audit", tags=["Tenant Identity"])
    def history(before: int | None = Query(None, ge=1), limit: int = Query(30, ge=1, le=100),
                context=Depends(manager)):
        _, tenant, _ = context
        with Session(engine) as db:
            query = select(audit.Entry).where(audit.Entry.tenant == tenant, audit.Entry.stream == "data",
                                              audit.Entry.resource_type == "identity.user")
            if before is not None:
                query = query.where(audit.Entry.seq < before)
            rows = list(db.scalars(query.order_by(audit.Entry.seq.desc()).limit(limit)))
            return {"items": [audit.view(row) for row in rows],
                    "next_before": rows[-1].seq if len(rows) == limit else None}
