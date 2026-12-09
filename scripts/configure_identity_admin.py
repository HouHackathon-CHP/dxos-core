# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Provision the server-side identity broker; never grant Keycloak admin roles to tenant users."""
import argparse
import hmac
import json
from pathlib import Path
import re
import secrets
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]


def read_env(path):
    return dict(line.split("=", 1) for line in Path(path).read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.lstrip().startswith("#") and "=" in line)


def configure(identity, values, *, manager=None, tenant=None):
    def call(method, path, body=None, access=None, form=False):
        data = (urlencode(body).encode() if form else json.dumps(body).encode()) if body is not None else None
        headers = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json"}
        if access:
            headers["Authorization"] = "Bearer " + access
        try:
            with urlopen(Request(identity.rstrip("/") + path, data, headers, method=method), timeout=15) as r:
                raw = r.read()
                return r.status, json.loads(raw) if raw else None
        except HTTPError as exc:
            return exc.code, None
    master = ""

    def login():
        status, result = call("POST", "/realms/master/protocol/openid-connect/token", {
            "grant_type": "password", "client_id": "admin-cli", "username": "admin",
            "password": values["KEYCLOAK_ADMIN_PASSWORD"]}, form=True)
        if status != 200:
            raise RuntimeError("Cannot authenticate platform provisioning account")
        return result["access_token"]
    master = login()

    def admin(method, path, body=None, expected=200):
        nonlocal master
        status, result = call(method, "/admin/realms/dxos" + path, body, master)
        if status == 401:
            master = login()
            status, result = call(method, "/admin/realms/dxos" + path, body, master)
        if status != expected:
            raise RuntimeError(f"Provisioning failed: {method} {path.split('?')[0]} returned HTTP {status}")
        return result

    roles = admin("GET", "/roles")
    if not any(r["name"] == "tenant_admin" for r in roles):
        admin("POST", "/roles", {"name": "tenant_admin", "description": "Manage users within own tenant through Core API"}, 201)
    clients = admin("GET", "/clients?clientId=dxos-identity-admin")
    secret = values["IDENTITY_ADMIN_CLIENT_SECRET"]
    if clients:
        client_id = clients[0]["id"]
        existing = admin("GET", f"/clients/{client_id}/client-secret")["value"]
        if not hmac.compare_digest(existing, secret):
            raise RuntimeError("Broker secret differs from the existing client; refusing implicit rotation")
    else:
        admin("POST", "/clients", {"clientId": "dxos-identity-admin", "enabled": True,
            "protocol": "openid-connect", "publicClient": False, "secret": secret,
            "serviceAccountsEnabled": True, "standardFlowEnabled": False,
            "directAccessGrantsEnabled": False, "fullScopeAllowed": False,
            "defaultClientScopes": ["roles"]}, 201)
        client_id = admin("GET", "/clients?clientId=dxos-identity-admin")[0]["id"]
    client = admin("GET", f"/clients/{client_id}")
    if (client.get("publicClient") or client.get("standardFlowEnabled") or client.get("directAccessGrantsEnabled")
            or client.get("fullScopeAllowed") or not client.get("serviceAccountsEnabled")):
        raise RuntimeError("Existing broker client has unexpected interactive access enabled")
    service = admin("GET", f"/clients/{client_id}/service-account-user")
    realm_management = admin("GET", "/clients?clientId=realm-management")[0]["id"]
    permissions = [admin("GET", f"/clients/{realm_management}/roles/{name}")
                   for name in ("manage-users", "view-realm")]
    existing_roles = admin("GET", f"/users/{service['id']}/role-mappings")
    mapped = existing_roles.get("clientMappings", {}).get("realm-management", {}).get("mappings", [])
    if {r["name"] for r in mapped} - {"manage-users", "view-realm"}:
        raise RuntimeError("Broker service account has unexpected administrative permissions")
    admin("POST", f"/users/{service['id']}/role-mappings/clients/{realm_management}", permissions, 204)
    admin("POST", f"/clients/{client_id}/scope-mappings/clients/{realm_management}", permissions, 204)
    if manager:
        if not tenant or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tenant):
            raise ValueError("--tenant is required with --manager")
        users = admin("GET", "/users?" + urlencode({"username": manager, "exact": "true"}))
        if len(users) != 1 or users[0].get("attributes", {}).get("tenant_id") != [tenant]:
            raise RuntimeError("Manager must already exist with exactly the requested tenant_id")
        role = admin("GET", "/roles/tenant_admin")
        if role.get("composite"):
            raise RuntimeError("tenant_admin must be a dedicated non-composite role")
        admin("POST", f"/users/{users[0]['id']}/role-mappings/realm", [role], 204)
    print("Configured dedicated identity broker. Tenant users received no Keycloak administrative roles.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-env", type=Path, default=ROOT / ".env")
    parser.add_argument("--identity", default="http://127.0.0.1:8081")
    parser.add_argument("--manager", help="Existing username to grant tenant_admin")
    parser.add_argument("--tenant", help="Expected tenant attribute for --manager")
    args = parser.parse_args()
    values = read_env(args.core_env)
    if not values.get("IDENTITY_ADMIN_CLIENT_SECRET"):
        secret = secrets.token_urlsafe(48)
        lines = args.core_env.read_text(encoding="utf-8").splitlines()
        lines = [line for line in lines if not line.startswith("IDENTITY_ADMIN_CLIENT_SECRET=")]
        args.core_env.write_text("\n".join(lines) + "\nIDENTITY_ADMIN_CLIENT_SECRET=" + secret + "\n", encoding="utf-8")
        values["IDENTITY_ADMIN_CLIENT_SECRET"] = secret
    configure(args.identity, values, manager=args.manager, tenant=args.tenant)
    print("Recreate the Core data service to load the secret from the env file. Secret was not printed.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, ValueError) as exc:
        sys.exit(str(exc))
