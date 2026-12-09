# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Small CLI HTTP client; credentials are never printed or committed."""

import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def read_env(path):
    return dict(line.strip().split("=", 1) for line in Path(path).read_text(encoding="utf-8").splitlines()
                if line.strip() and not line.lstrip().startswith("#") and "=" in line)


def request(method, url, body=None, token=None, headers=None, form=False):
    extra = dict(headers or {})
    if token:
        extra["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        data = urlencode(body).encode() if form else json.dumps(body, ensure_ascii=False).encode()
        extra["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    try:
        with urlopen(Request(url, data=data, headers=extra, method=method), timeout=25) as response:
            raw = response.read()
            return response.status, json.loads(raw) if raw and "json" in response.headers.get("Content-Type", "") else raw.decode()
    except HTTPError as exc:
        raw = exc.read()
        try:
            content = json.loads(raw)
        except ValueError:
            content = raw.decode(errors="replace")[:1000]
        return exc.code, content


def require(status, expected, content):
    if status != expected:
        raise RuntimeError(f"Expected HTTP {expected}; got {status}: {content}")
    return content


def token(identity, username, password, *, master=False):
    status, result = request("POST", identity.rstrip("/") + f"/realms/{'master' if master else 'dxos'}/protocol/openid-connect/token",
        body={"grant_type": "password", "client_id": "admin-cli" if master else "dxos-cli",
              "username": username, "password": password}, form=True)
    return require(status, 200, result)["access_token"]
