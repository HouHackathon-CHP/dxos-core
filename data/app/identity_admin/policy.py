# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Deployment-owned role/attribute policies; tenants cannot modify these policies."""
import json
from pathlib import Path

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

PROTECTED = {"admin", "tenant_admin", "platform_admin", "realm-admin", "manage-users",
             "manage-realm", "manage-clients", "impersonation", "offline_access", "uma_authorization"}


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Attribute(Strict):
    label: str = Field(min_length=1, max_length=100)
    choices: dict[str, str] = Field(min_length=1, max_length=100)


class Policy(Strict):
    label: str = Field(min_length=1, max_length=100)
    roles: dict[str, str] = Field(min_length=1, max_length=100)
    attributes: dict[str, Attribute] = Field(default_factory=dict, max_length=20)

    @model_validator(mode="after")
    def safe(self):
        if set(self.roles) & PROTECTED or any(r.startswith("default-roles-") for r in self.roles):
            raise ValueError("Administrative/system roles cannot be delegated")
        if set(self.attributes) & {"tenant_id", "email", "username", "enabled", "roles"}:
            raise ValueError("Protected attributes cannot be delegated")
        import re
        for name in [*self.roles, *self.attributes]:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", name):
                raise ValueError("Invalid policy identifier")
        return self

    def validate_attributes(self, values):
        if set(values) - self.attributes.keys() or any(
            value not in self.attributes[key].choices for key, value in values.items()
        ):
            raise HTTPException(422, "Attribute is outside the tenant policy")


def load_policy(path, tenant):
    try:
        policies = json.loads(Path(path).read_text(encoding="utf-8"))
        if tenant not in policies:
            raise HTTPException(403, "User administration is not enabled for this tenant")
        return Policy.model_validate(policies[tenant])
    except (OSError, ValueError, ValidationError, TypeError) as exc:
        raise HTTPException(503, "Tenant identity policy is unavailable") from exc
