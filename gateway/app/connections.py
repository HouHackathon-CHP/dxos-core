# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Connection control-plane client. Disabled/revoked installations never fall back."""

import httpx
from fastapi import HTTPException


async def registry_request(base, secret, method, path, *, tenant=None, user=None, body=None, missing=False):
    headers = {"X-Internal-Secret": secret, "X-DXOS-User": user or "gateway",
               "X-DXOS-Tenant": tenant or "demo"}
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.request(method, base.rstrip("/") + "/connections/" + path,
                                            headers=headers, json=body)
    except httpx.RequestError as exc:
        raise HTTPException(503, detail="Application registry unavailable") from exc
    if missing and response.status_code == 404:
        return None
    if not response.is_success:
        try:
            detail = response.json().get("detail", "Connection request denied")
        except (ValueError, AttributeError):
            detail = "Connection request denied"
        raise HTTPException(response.status_code, detail=detail)
    return response.json()


def public_path_allowed(paths, path):
    import re
    parts = path.split("/")
    return any(len(template.split("/")) == len(parts) and all(
        expected == actual or (expected == "{id}" and actual not in {".", ".."}
                                and re.fullmatch(r"[A-Za-z0-9_.:-]{1,128}", actual))
        for expected, actual in zip(template.split("/"), parts)
    ) for template in paths)
