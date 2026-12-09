# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0
"""Build the installable package from declarative files, without copying Core code."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def bundle():
    directory = ROOT / "package"
    content = {name: json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
               for name in ("manifest", "forms", "workflows")}
    for workflow in content["workflows"].values():
        name = workflow.pop("xml_file")
        path = (directory / name).resolve()
        if not path.is_relative_to(directory.resolve()) or path.suffix != ".bpmn":
            raise ValueError("Workflow XML must be inside the package")
        workflow["xml"] = path.read_text(encoding="utf-8")
    return content


if __name__ == "__main__":
    target = ROOT / "web/public/procurement.bundle.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(bundle(), ensure_ascii=False, indent=2), encoding="utf-8")
    print("Built installable procurement package 1.0.0")
