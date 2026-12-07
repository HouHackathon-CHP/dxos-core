# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Package the current source tree, declared dependency SBOM and SHA256SUMS."""

import argparse
import gzip
import hashlib
import json
import re
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--include-apps", action="store_true", help="Also package sibling frontend/backend/AI sources")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z._-]{0,63}", args.version):
        parser.error("Invalid release version")
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        parser.error("Output directory must be empty")
    paths = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT).decode().split("\0")
    name = f"dxos-core-{args.version}"
    epoch = int(subprocess.check_output(["git", "log", "-1", "--format=%ct"], cwd=ROOT))
    with (out / f"{name}.tar.gz").open("wb") as stream, gzip.GzipFile(fileobj=stream, mode="wb", filename="", mtime=epoch) as compressed, tarfile.open(fileobj=compressed, mode="w") as archive:
        for path in sorted(set(paths)):
            source = (ROOT / path).resolve()
            if not path or not source.is_file() or source.is_relative_to(out) or not source.is_relative_to(ROOT):
                continue
            if source.name == ".env" or ".git" in Path(path).parts:
                continue
            info = archive.gettarinfo(str(source), f"{name}/{path.replace(chr(92), '/')}")
            info.mtime = epoch; info.uid = info.gid = 0; info.uname = info.gname = ""; info.mode = 0o644
            with source.open("rb") as content: archive.addfile(info, content)
    dependencies = {}
    for req in ROOT.glob("*/requirements.txt"):
        for line in req.read_text().splitlines():
            match = re.fullmatch(r"([A-Za-z0-9_.-]+)(?:\[[^]]+\])?==([^\s]+)", line.strip())
            if match:
                package, version = match.groups(); dependencies[package.lower()] = version
    components = [{"type": "library", "name": p, "version": v, "purl": f"pkg:pypi/{p}@{v}"} for p,v in sorted(dependencies.items())]
    compose = (ROOT / "compose.yaml").read_text()
    images = sorted(set(re.findall(r"image:\s+([^\s]+)", compose)))
    for dockerfile in ROOT.glob("*/Dockerfile"):
        images += re.findall(r"^FROM\s+([^\s]+@sha256:[0-9a-f]+)", dockerfile.read_text(), re.M)
    images = sorted(set(images))
    components += [{"type": "container", "name": image, "properties": [{"name": "dxos:scope", "value": "image-reference; internal packages not inventoried"}]} for image in images]
    bom = {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
           "metadata": {"component": {"type": "application", "name": "dxos-core", "version": args.version},
                        "properties": [{"name": "dxos:inventory-scope", "value": "Declared direct Python dependencies and Compose image references; excludes transitive/image internals"}]},
           "components": components}
    (out / "bom.cdx.json").write_text(json.dumps(bom, indent=2) + "\n")
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT).decode().strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT))
    repositories = []
    for repo in (["dxos-core", "opencity-backend", "opencity-frontend", "opencity-ai"] if args.include_apps else ["dxos-core"]):
        checkout = ROOT.parent / repo
        repositories.append({"name": repo, "base_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=checkout).decode().strip(),
                             "includes_working_tree_changes": bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=checkout))})
    (out / "release.json").write_text(json.dumps({"name": name, "base_commit": revision, "includes_working_tree_changes": dirty, "repositories": repositories,
                                               "build": "docker compose --env-file .env.example up --build -d", "images": images}, indent=2) + "\n")
    if args.include_apps:
        stack = f"opencity-stack-{args.version}"
        with (out / f"{stack}.tar.gz").open("wb") as stream, gzip.GzipFile(fileobj=stream, mode="wb", filename="", mtime=epoch) as compressed, tarfile.open(fileobj=compressed, mode="w") as archive:
            for repo in ("dxos-core", "opencity-backend", "opencity-frontend", "opencity-ai"):
                checkout = ROOT.parent / repo
                files = subprocess.check_output(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=checkout).decode().split("\0")
                for relative in sorted(set(files)):
                    source = (checkout / relative).resolve()
                    if not relative or not source.is_file() or not source.is_relative_to(checkout) or source.is_relative_to(out): continue
                    if any(part in {".git", ".idea", ".venv", "node_modules", "dist", "test-results", "playwright-report"} for part in Path(relative).parts): continue
                    if source.name in {".env", ".env.local"}: continue
                    info = archive.gettarinfo(str(source), f"{stack}/{repo}/{relative.replace(chr(92), '/')}")
                    info.mtime = epoch; info.uid = info.gid = 0; info.uname = info.gname = ""; info.mode = 0o644
                    with source.open("rb") as content: archive.addfile(info, content)
    entries = []
    for file in sorted(out.iterdir()):
        entries.append(f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.name}\n")
    (out / "SHA256SUMS").write_text("".join(entries))
    print(f"PASS: source archive, declared-dependency SBOM and checksums in {out}")


if __name__ == "__main__":
    main()
