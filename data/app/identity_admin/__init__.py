# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Tenant-scoped identity administration through the platform API."""
from .router import register_identity_admin

__all__ = ["register_identity_admin"]
