# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Shared helpers for loading each core service in isolation."""

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET = "test-secret"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path, submodule_search_locations=[str(path.parent)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def headers(user: str, tenant: str = "tenant-a", roles: str = "citizen") -> dict:
    return {
        "X-Internal-Secret": SECRET,
        "X-DXOS-User": user,
        "X-DXOS-Tenant": tenant,
        "X-DXOS-Roles": roles,
    }
