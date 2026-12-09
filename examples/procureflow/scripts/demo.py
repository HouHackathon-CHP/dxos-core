# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Provision local demo accounts and manage the package using public platform APIs."""

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import time
from urllib.error import URLError
from urllib.parse import urlencode

from build_bundle import ROOT, bundle
from core_http import read_env, request, require, token

ACCOUNTS = ROOT / ".demo-accounts.env"
ROLES = {"ADMIN": "admin", "REQUESTER": "purchase_requester", "FINANCE": "purchase_finance",
         "APPROVER": "purchase_approver", "BUYER": "purchase_buyer", "OUTSIDER": "admin"}


def setup(args):
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,30}", args.tenant):
        raise ValueError("Use a tenant identifier of at most 31 lowercase letters, digits or hyphens")
    master_password = read_env(args.core_env)["KEYCLOAK_ADMIN_PASSWORD"]
    for url in (args.gateway.rstrip("/") + "/health", args.identity.rstrip("/") + "/realms/dxos/.well-known/openid-configuration"):
        for attempt in range(60):
            try:
                if request("GET", url)[0] == 200:
                    break
            except (URLError, OSError):
                pass
            time.sleep(2)
        else:
            raise RuntimeError("Core did not become ready: " + url)
    master = token(args.identity, "admin", master_password, master=True)
    base = args.identity.rstrip("/") + "/admin/realms/dxos"
    def admin_request(method, path, body=None):
        nonlocal master
        status, result = request(method, base + path, body, master)
        if status == 401:
            master = token(args.identity, "admin", master_password, master=True)
            status, result = request(method, base + path, body, master)
        return status, result

    def admin_call(method, path, body=None, expected=200):
        status, result = admin_request(method, path, body)
        return require(status, expected, result)
    profile = admin_call("GET", "/users/profile")
    if not any(attribute["name"] == "tenant_id" for attribute in profile["attributes"]):
        profile["attributes"].append({"name": "tenant_id", "displayName": "Tenant ID",
                                      "permissions": {"view": ["admin", "user"], "edit": ["admin"]}})
        admin_call("PUT", "/users/profile", profile)
    for role in sorted(set(ROLES.values())):
        status, result = admin_request("GET", "/roles/" + role)
        if status == 404:
            admin_call("POST", "/roles", {"name": role}, 201)
        elif status != 200:
            require(status, 200, result)
    saved = read_env(ACCOUNTS) if ACCOUNTS.exists() else {}
    values = {"TENANT": args.tenant, "GATEWAY_URL": args.gateway.rstrip("/"), "IDENTITY_URL": args.identity.rstrip("/")}
    for actor, role in ROLES.items():
        username = f"{args.tenant}-{actor.lower()}"
        password = saved.get(actor + "_PASSWORD") or secrets.token_urlsafe(24)
        tenant = args.tenant + "-other" if actor == "OUTSIDER" else args.tenant
        definition = {"username": username, "enabled": True, "firstName": "ProcureFlow", "lastName": actor,
                      "email": username + "@example.invalid", "emailVerified": True, "requiredActions": [],
                      "attributes": {"tenant_id": [tenant]}}
        search = "/users?" + urlencode({"username": username, "exact": "true"})
        users = admin_call("GET", search)
        if not users:
            admin_call("POST", "/users", definition, 201)
            users = admin_call("GET", search)
        user_id = users[0]["id"]
        admin_call("PUT", "/users/" + user_id, definition, 204)
        admin_call("PUT", "/users/" + user_id + "/reset-password", {"type": "password", "value": password, "temporary": False}, 204)
        admin_call("POST", "/users/" + user_id + "/role-mappings/realm", [admin_call("GET", "/roles/" + role)], 204)
        values[actor + "_USERNAME"], values[actor + "_PASSWORD"] = username, password
    temporary = ACCOUNTS.with_suffix(".env.tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as target:
        target.write("# Local demo credentials. Do not commit or share.\n")
        target.write("\n".join(f"{key}={value}" for key, value in values.items()) + "\n")
    temporary.replace(ACCOUNTS)
    print("Provisioned procurement roles and accounts. Credentials saved privately to " + str(ACCOUNTS))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["setup", "install", "disable", "status", "export"])
    parser.add_argument("--core-env", type=Path, default=ROOT.parents[1] / ".env")
    parser.add_argument("--gateway", default="http://localhost:8000")
    parser.add_argument("--identity", default="http://localhost:8081")
    parser.add_argument("--tenant", default="procure-demo")
    args = parser.parse_args()
    if args.action == "setup":
        setup(args)
        return
    values = read_env(ACCOUNTS)
    admin = token(values["IDENTITY_URL"], values["ADMIN_USERNAME"], values["ADMIN_PASSWORD"])
    method, path, content, expected = "GET", "/api/apps/packages", None, 200
    if args.action == "install":
        method, content, expected = "POST", bundle(), 201
    elif args.action == "disable":
        method, path = "POST", "/api/apps/packages/procurement/disable"
    elif args.action == "export":
        method, path, expected = "POST", "/api/analytics/exports", 201
    code, result = request(method, values["GATEWAY_URL"] + path, content, admin)
    print(json.dumps(require(code, expected, result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
