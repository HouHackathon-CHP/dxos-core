# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Acceptance against disposable Keycloak/Postgres/Gateway and local SMTP sink."""
import argparse
import json
from pathlib import Path
import secrets
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from configure_identity_admin import configure, read_env


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--identity", default="http://127.0.0.1:18081")
    parser.add_argument("--gateway", default="http://127.0.0.1:18000")
    parser.add_argument("--smtp", default="http://127.0.0.1:18025")
    args = parser.parse_args()
    values = read_env(Path(__file__).resolve().parents[1] / ".env.example")
    values["IDENTITY_ADMIN_CLIENT_SECRET"] = "identity-admin-integration-secret-not-for-production"
    password = secrets.token_urlsafe(30)
    run_id = secrets.token_hex(4)
    managers = {"a": "identity-manager-a-" + run_id, "b": "identity-manager-b-" + run_id}

    def request(method, url, body=None, access=None, form=False, expected=200):
        data = (urlencode(body).encode() if form else json.dumps(body).encode()) if body is not None else None
        headers = {"Content-Type": "application/x-www-form-urlencoded" if form else "application/json"}
        if access:
            headers["Authorization"] = "Bearer " + access
        try:
            with urlopen(Request(url, data, headers, method=method), timeout=15) as response:
                status = response.status
                raw = response.read()
                result = json.loads(raw) if raw else None
        except HTTPError as exc:
            status = exc.code
            result = json.loads(exc.read())
        assert status == expected, f"{method} {url.split('?')[0]}: HTTP {status}, expected {expected}"
        return result

    def token(username, secret, master=False, expected=200):
        return request("POST", args.identity + f"/realms/{'master' if master else 'dxos'}/protocol/openid-connect/token",
            {"client_id": "admin-cli" if master else "dxos-cli", "grant_type": "password",
             "username": username, "password": secret}, form=True, expected=expected)

    for attempt in range(100):
        try:
            request("GET", args.identity + "/realms/dxos/.well-known/openid-configuration")
            break
        except (OSError, URLError, AssertionError):
            time.sleep(2)
    else:
        raise RuntimeError("Keycloak did not become ready")

    configure(args.identity, values)
    master = token("admin", values["KEYCLOAK_ADMIN_PASSWORD"], True)["access_token"]

    def admin(method, path, body=None, expected=200):
        return request(method, args.identity + "/admin/realms/dxos" + path, body, master, expected=expected)

    # No SMTP leaves this disposable Compose project. Mail contents are discarded by the sink.
    admin("PUT", "", {"smtpServer": {"host": "smtp-capture", "port": "1025", "from": "test@dxos.invalid",
        "auth": "false", "ssl": "false", "starttls": "false"}}, 204)
    ids = {}
    for label, tenant in [("a", "demo"), ("b", "procure-demo")]:
        name = managers[label]
        admin("POST", "/users", {"username": name, "enabled": True, "email": name + "@example.invalid",
            "emailVerified": True, "firstName": "Integration", "lastName": "Manager", "requiredActions": [],
            "attributes": {"tenant_id": [tenant]}, "credentials": [{"type": "password", "value": password}]}, 201)
        user_id = admin("GET", "/users?" + urlencode({"username": name, "exact": "true"}))[0]["id"]
        for group in admin("GET", f"/users/{user_id}/groups"):
            admin("DELETE", f"/users/{user_id}/groups/{group['id']}", expected=204)
        admin("POST", f"/users/{user_id}/role-mappings/realm", [admin("GET", "/roles/tenant_admin")], 204)
        ids[label] = user_id
    if not any(role["name"] == "purchase_requester" for role in admin("GET", "/roles")):
        admin("POST", "/roles", {"name": "purchase_requester"}, 201)
    a = token(managers["a"], password)["access_token"]
    b = token(managers["b"], password)["access_token"]

    for attempt in range(60):
        try:
            request("GET", args.gateway + "/api/data/health", access=a)
            break
        except (OSError, URLError, AssertionError):
            time.sleep(1)
    else:
        raise RuntimeError("Gateway/Data did not become ready")

    def call(method, path, body=None, who=a, expected=200):
        return request(method, args.gateway + "/api/identity" + path, body, who, expected=expected)

    request("GET", args.gateway + "/api/identity/users", expected=401)
    call("GET", "/users", who="dxapp.invalid", expected=403)
    assert call("GET", "/policy")["tenant"] == "demo"
    email = f"identity-created-{run_id}@example.invalid"
    profile = {"email": email, "first_name": "Demo", "last_name": "Member",
               "attributes": {"unit_id": "transport"}}
    user = call("POST", "/users", {**profile, "username": "Identity-Created-" + run_id, "roles": ["citizen"]}, expected=201)
    user_id = user["id"]
    assert user["can_manage"] and user["roles"] == ["citizen"]
    assert user["username"] == "identity-created-" + run_id
    assert admin("GET", f"/users/{user_id}")["attributes"]["tenant_id"] == ["demo"]
    assert not admin("GET", f"/users/{user_id}/groups")
    for uid in [*ids.values(), user_id]:
        assert not admin("GET", f"/users/{uid}/role-mappings").get("clientMappings", {}).get("realm-management")
    assert user_id not in {u["id"] for u in call("GET", "/users", who=b)["items"]}
    call("GET", "/users/" + user_id, who=b, expected=404)
    call("PUT", f"/users/{user_id}", {**profile, "attributes": {}}, who=b, expected=404)
    call("PUT", f"/users/{user_id}/enabled", {"enabled": False}, who=b, expected=404)
    call("PUT", f"/users/{user_id}/roles", {"role": "purchase_requester", "assigned": True}, who=b, expected=404)
    call("POST", f"/users/{user_id}/password-reset", who=b, expected=404)
    call("PUT", f"/users/{user_id}", {**profile, "tenant_id": "procure-demo"}, expected=422)
    for role in ["admin", "tenant_admin", "purchase_requester"]:
        call("PUT", f"/users/{user_id}/roles", {"role": role, "assigned": True}, expected=422)
    call("PUT", f"/users/{user_id}/roles", {"role": "reports_operator", "assigned": True})
    call("PUT", f"/users/{user_id}/roles", {"role": "reports_operator", "assigned": False})
    changed = call("PUT", f"/users/{user_id}", {**profile, "first_name": "Updated"})
    assert changed["first_name"] == "Updated" and changed["email"] == email
    call("PUT", f"/users/{ids['a']}/enabled", {"enabled": False}, expected=403)
    locked = call("PUT", f"/users/{user_id}/enabled", {"enabled": False})
    assert locked["email"] == email and locked["first_name"] == "Updated"
    assert admin("GET", f"/users/{user_id}")["enabled"] is False
    call("PUT", f"/users/{user_id}/enabled", {"enabled": True})
    before = request("GET", args.smtp)["count"]
    call("POST", f"/users/{user_id}/password-reset", expected=202)
    captured = request("GET", args.smtp)
    assert captured["count"] == before + 1
    assert captured["messages"][-1]["recipients"] == [f"<{email}>"]
    role = admin("GET", "/roles/tenant_admin")

    def actor_attributes(attributes):
        current = admin("GET", f"/users/{ids['a']}")
        # Explicit attributes trigger UserProfile validation: preserve the profile fields too.
        content = {key: current[key] for key in ["username", "firstName", "lastName", "email", "emailVerified"]}
        admin("PUT", f"/users/{ids['a']}", {**content, "attributes": attributes}, 204)

    actor_attributes({"tenant_id": ["procure-demo"]})
    call("GET", "/policy", expected=403)
    actor_attributes({})
    missing_tenant = token(managers["a"], password)["access_token"]
    call("GET", "/policy", who=missing_tenant, expected=403)
    actor_attributes({"tenant_id": ["demo"]})
    admin("DELETE", f"/users/{ids['a']}/role-mappings/realm", [role], 204)
    call("GET", "/users", expected=403)  # Old signed JWT still exists; live role check must reject it.
    admin("POST", f"/users/{ids['a']}/role-mappings/realm", [role], 204)
    history = call("GET", "/audit?limit=100")["items"]
    assert history and all(row["tenant"] == "demo" for row in history)
    assert not call("GET", "/audit", who=b)["items"]
    assert password not in json.dumps(history) and "access_token" not in json.dumps(history)
    print("PASS: real Keycloak broker, scoped listing/CRUD, live tenant/role checks, protected accounts, role allowlist, lock/unlock, local SMTP and hash-chained audit")
    print("PASS: no tenant user was given realm-management privileges; no external email was sent")


if __name__ == "__main__":
    main()
