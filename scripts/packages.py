# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Manage declarative packages through the authenticated API (stdlib only)."""

import argparse
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def load_bundle(directory: Path) -> dict:
    result = {name: json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
              for name in ("manifest", "forms", "workflows")}
    for spec in result["workflows"].values():
        if spec.get("engine") == "flowable" and "xml_file" in spec:
            path = (directory / spec.pop("xml_file")).resolve()
            if not path.is_relative_to(directory.resolve()) or path.suffix != ".bpmn":
                raise ValueError("BPMN resource must be a .bpmn file within the package")
            spec["xml"] = path.read_text(encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://localhost:8000/api/apps")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("validate", "install"):
        actions.add_parser(name).add_argument("directory", type=Path)
    actions.add_parser("list")
    actions.add_parser("reconcile")
    actions.add_parser("disable").add_argument("package")
    args = parser.parse_args()
    token = os.environ.get("DXOS_TOKEN")
    if not token:
        parser.error("Set DXOS_TOKEN to a Keycloak access token; install/disable/validate require tenant admin")
    path, method, body = "/packages", "GET", None
    if args.action in {"validate", "install"}:
        try:
            body = json.dumps(load_bundle(args.directory)).encode()
        except (OSError, ValueError) as exc:
            parser.error(str(exc))
        method = "POST"
        if args.action == "validate":
            path += "/validate"
    elif args.action == "disable":
        method, path = "POST", f"/packages/{quote(args.package, safe='')}/disable"
    elif args.action == "reconcile":
        method, path = "POST", "/reconcile"
    request = Request(args.url.rstrip("/") + path, data=body, method=method,
                      headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urlopen(request, timeout=30) as response:
            print(json.dumps(json.load(response), indent=2, ensure_ascii=False))
    except HTTPError as exc:
        raise SystemExit(f"HTTP {exc.code}: {exc.read().decode('utf-8', errors='replace')}") from exc
    except URLError as exc:
        raise SystemExit(f"API unavailable: {exc.reason}") from exc


if __name__ == "__main__":
    main()
