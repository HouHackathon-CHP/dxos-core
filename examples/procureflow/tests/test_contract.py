# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Validate the actual package against the unmodified Core contract."""

import importlib.util
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
CORE = Path(os.getenv("DXOS_CORE_SOURCE", ROOT.parents[1]))
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(CORE / "packages/dxos-runtime/src"))
from build_bundle import bundle

os.environ["DATABASE_URL"] = "sqlite://"
spec = importlib.util.spec_from_file_location("procurement_contract_core", CORE / "workflow/app/main.py", submodule_search_locations=[str(CORE / "workflow/app")])
core = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = core
spec.loader.exec_module(core)
business = sys.modules[core.register_business_api.__module__]


class PackageContract(unittest.TestCase):
    def test_installable_on_existing_core(self):
        content = bundle()
        parsed = business.Bundle.model_validate(content)
        self.assertEqual(business.validate_bundle(parsed, core.Definition)["manifest"]["id"], "procurement")

    def test_core_enforces_quantity_choices_and_required_fields(self):
        form = business.Form.model_validate(bundle()["forms"]["request"])
        valid = {"item": "Máy tính", "department": "Đào tạo", "quantity": "5", "budget_band": "20–100 triệu đồng", "reason": "Bổ sung phòng thực hành"}
        business.validate_payload(valid, form)
        for changed in ({**valid, "quantity": "-1"}, {**valid, "quantity": 5}, {**valid, "reason": ""}, {**valid, "unknown": True}):
            with self.subTest(payload=changed), self.assertRaises(core.HTTPException) as error:
                business.validate_payload(changed, form)
            self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
