# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Restricted server-side Admin REST adapter; never forwards user-supplied URLs."""
import json
import os
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from fastapi import HTTPException


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Keycloak:
    def __init__(self):
        self.base = os.getenv("IDENTITY_ADMIN_BASE_URL", "http://identity:8080").rstrip("/")
        self.realm = os.getenv("IDENTITY_ADMIN_REALM", "dxos")
        self.client_id = os.getenv("IDENTITY_ADMIN_CLIENT_ID", "dxos-identity-admin")
        self.secret = os.getenv("IDENTITY_ADMIN_CLIENT_SECRET", "")
        self._access = ""
        self._expires = 0
        self._lock = threading.Lock()
        self._http = build_opener(NoRedirect())
        parsed = urlparse(self.base)
        if (parsed.scheme not in {"http", "https"} or not parsed.netloc or parsed.username
                or parsed.password or parsed.query or parsed.fragment
                or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", self.realm)):
            raise ValueError("Invalid identity administration endpoint")

    def _token(self, refresh=False):
        if not self.secret:
            raise HTTPException(503, "Identity administration is not configured")
        with self._lock:
            if not refresh and self._access and time.monotonic() < self._expires:
                return self._access
            body = urlencode({"grant_type": "client_credentials", "client_id": self.client_id,
                              "client_secret": self.secret}).encode()
            req = Request(f"{self.base}/realms/{self.realm}/protocol/openid-connect/token", data=body,
                          headers={"Content-Type": "application/x-www-form-urlencoded"})
            try:
                with self._http.open(req, timeout=10) as response:
                    content = json.load(response)
                self._access = content["access_token"]
                self._expires = time.monotonic() + max(0, int(content["expires_in"]) - 15)
                return self._access
            except (OSError, URLError, ValueError, KeyError) as exc:
                raise HTTPException(503, "Identity administration is unavailable") from exc

    def request(self, method, path, body=None, params=None, *, location=False):
        if not path.startswith("/") or ".." in path.split("/") or "?" in path:
            raise ValueError("Invalid admin resource path")
        url = f"{self.base}/admin/realms/{self.realm}{path}"
        if params:
            url += "?" + urlencode(params)
        for attempt in range(2):
            access = self._token(refresh=attempt == 1)
            req = Request(url, method=method, data=None if body is None else json.dumps(body).encode(),
                          headers={"Authorization": "Bearer " + access, "Content-Type": "application/json"})
            try:
                with self._http.open(req, timeout=10) as response:
                    if location:
                        value = urlparse(response.headers.get("Location", "")).path.rsplit("/", 1)[-1]
                        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", value):
                            raise HTTPException(503, "Identity provider did not confirm creation")
                        return value
                    raw = response.read()
                    return json.loads(raw) if raw else None
            except HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    continue
                if exc.code == 404:
                    raise HTTPException(404, "User or role not found") from exc
                if exc.code == 409:
                    raise HTTPException(409, "Username or email is already in use") from exc
                if exc.code == 400:
                    raise HTTPException(422, "Identity provider rejected the supplied values") from exc
                raise HTTPException(503, "Identity operation failed; check service permissions and SMTP") from exc
            except (OSError, URLError, ValueError) as exc:
                raise HTTPException(503, "Identity administration is unavailable") from exc

    def user(self, user_id):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", user_id):
            raise HTTPException(404, "User not found")
        return self.request("GET", "/users/" + quote(user_id, safe=""))

    def roles(self, user_id):
        path = f"/users/{quote(user_id, safe='')}/role-mappings"
        result = self.request("GET", path)
        result["effectiveRealmMappings"] = self.request("GET", path + "/realm/composite")
        return result
