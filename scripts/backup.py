# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Consistent Docker backups and restore into a fresh, isolated drill project."""

import argparse
import hashlib
import json
import re
import subprocess
import tarfile
import time
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DATABASES = ("dxos_identity", "dxos_data", "dxos_workflow")
VOLUMES = {"object-data", "opencity-bulletins", "audit-state", "archive-data"}
TAR_IMAGE = "python:3.12-slim@sha256:cb33f7f771ecec2ef1225cf39b159591a040391bd73e4c01f00fdfc4c47611d2"


def run(command, **kwargs):
    result = subprocess.run(command, check=False, stderr=subprocess.PIPE, **kwargs)
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors="replace")[-2000:])
    return result


def compose(args, *command, **kwargs):
    base = ["docker", "compose", "--env-file", str(Path(args.env_file).resolve()), "-p", args.project]
    for file in args.file:
        base += ["-f", str(Path(file).resolve())]
    return run(base + list(command), **kwargs)


def output(command):
    return run(command, stdout=subprocess.PIPE).stdout.decode().strip()


def containers(args):
    ids = compose(args, "ps", "-aq", stdout=subprocess.PIPE).stdout.decode().split()
    return json.loads(output(["docker", "inspect", *ids])) if ids else []


def mounts(items):
    result = {}
    for item in items:
        for mount in item["Mounts"]:
            if mount["Type"] != "volume":
                continue
            name = mount["Name"]
            labels = json.loads(output(["docker", "volume", "inspect", name]))[0].get("Labels") or {}
            logical = labels.get("com.docker.compose.volume")
            if logical in VOLUMES:
                result[logical] = name
    return result


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() if hasattr(hashlib, "file_digest") else _digest(stream)


def _digest(stream):
    value = hashlib.sha256()
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        value.update(block)
    return value.hexdigest()


def checksums(directory):
    files = sorted(p for p in directory.iterdir() if p.is_file() and p.name != "SHA256SUMS")
    (directory / "SHA256SUMS").write_text("".join(f"{digest(p)}  {p.name}\n" for p in files), encoding="utf-8")


def validate(directory):
    listed = {}
    for line in (directory / "SHA256SUMS").read_text().splitlines():
        checksum, name = line.split("  ", 1)
        if Path(name).name != name or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            raise ValueError("Unsafe archive filename")
        if digest(directory / name) != checksum:
            raise ValueError(f"Checksum mismatch: {name}")
        listed[name] = checksum
    if "manifest.json" not in listed:
        raise ValueError("Missing checksummed manifest")
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest.get("format") != "dxos.backup.v1" or set(manifest["databases"]) != set(DATABASES):
        raise ValueError("Unsupported backup format")
    for name in manifest["databases"]:
        if f"{name}.dump" not in listed:
            raise ValueError("Missing database dump")
    for name in manifest["volumes"]:
        if name not in VOLUMES or f"{name}.tar.gz" not in listed:
            raise ValueError("Unexpected volume")
        with tarfile.open(directory / f"{name}.tar.gz") as archive:
            for member in archive:
                path = PurePosixPath(member.name)
                if path.is_absolute() or ".." in path.parts or not (member.isfile() or member.isdir()):
                    raise ValueError("Unsafe volume archive member")
    return manifest


def wait_database(args):
    for _ in range(60):
        result = subprocess.run(compose_command(args) + ["exec", "-T", "postgres", "pg_isready", "-U", "dxos"], capture_output=True)
        if result.returncode == 0:
            return
        time.sleep(1)
    raise RuntimeError("Restore PostgreSQL did not become ready")


def compose_command(args):
    cmd = ["docker", "compose", "--env-file", str(Path(args.env_file).resolve()), "-p", args.project]
    for file in args.file:
        cmd.extend(["-f", str(Path(file).resolve())])
    return cmd


def backup(args):
    directory = Path(args.directory).resolve()
    directory.mkdir(parents=True, exist_ok=True)
    if any(directory.iterdir()):
        raise ValueError("Backup directory must be empty")
    items = containers(args)
    if not items:
        raise ValueError("Source project has no containers")
    original = [i["Config"]["Labels"]["com.docker.compose.service"] for i in items if i["State"]["Running"]]
    if "postgres" not in original:
        raise ValueError("Source PostgreSQL must be running")
    volume_names = mounts(items)
    try:
        # Stop every application writer, identity, engine and object store; keep
        # the database running for logical dumps of all three core databases.
        writers = [name for name in original if name != "postgres"]
        if writers:
            compose(args, "stop", *writers, stdout=subprocess.PIPE)
        for name in DATABASES:
            with (directory / f"{name}.dump").open("wb") as stream:
                compose(args, "exec", "-T", "postgres", "pg_dump", "-U", "dxos", "-Fc", "--no-owner", "--no-acl", name, stdout=stream)
        for logical, name in volume_names.items():
            with (directory / f"{logical}.tar.gz").open("wb") as stream:
                run(["docker", "run", "--rm", "--mount", f"type=volume,src={name},dst=/source,readonly", "--entrypoint", "tar", TAR_IMAGE, "-C", "/source", "-czf", "-", "."], stdout=stream)
        manifest = {"format": "dxos.backup.v1", "source_project": args.project,
                    "databases": list(DATABASES), "volumes": sorted(volume_names)}
        (directory / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
        checksums(directory)
        validate(directory)
    finally:
        compose(args, "start", *original, stdout=subprocess.PIPE)
    print(f"PASS: backup verified at {directory}; source services resumed")


def restore(args):
    directory = Path(args.directory).resolve()
    manifest = validate(directory)
    if not args.project.endswith("-restore-drill") or args.project == manifest["source_project"]:
        raise ValueError("Restore target must be a separate *-restore-drill project")
    existing = output(["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={args.project}"])
    volumes = output(["docker", "volume", "ls", "-q", "--filter", f"label=com.docker.compose.project={args.project}"])
    if existing or volumes:
        raise ValueError("Restore target must be fresh, with no existing containers or volumes")
    compose(args, "create", stdout=subprocess.PIPE)
    target_volumes = mounts(containers(args))
    compose(args, "start", "postgres", stdout=subprocess.PIPE)
    wait_database(args)
    for name in DATABASES:
        with (directory / f"{name}.dump").open("rb") as stream:
            compose(args, "exec", "-T", "postgres", "pg_restore", "-U", "dxos", "--clean", "--if-exists", "--no-owner", "--no-acl", "-d", name, stdin=stream, stdout=subprocess.PIPE)
    for logical in manifest["volumes"]:
        if logical not in target_volumes:
            raise ValueError(f"Target Compose is missing required volume: {logical}")
        with (directory / f"{logical}.tar.gz").open("rb") as stream:
            run(["docker", "run", "--rm", "-i", "--mount", f"type=volume,src={target_volumes[logical]},dst=/restore", "--entrypoint", "tar", TAR_IMAGE, "-C", "/restore", "-xzf", "-"], stdin=stream, stdout=subprocess.PIPE)
    compose(args, "start", stdout=subprocess.PIPE)
    print(f"PASS: restored into {args.project}; validate APIs using the target ports")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True)
    parser.add_argument("--env-file", default=str(ROOT / ".env.example"))
    parser.add_argument("-f", "--file", action="append")
    parser.add_argument("action", choices=("backup", "verify", "restore"))
    parser.add_argument("directory")
    args = parser.parse_args()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,80}", args.project):
        parser.error("Invalid project name")
    args.file = args.file or [str(ROOT / "compose.yaml")]
    if args.action == "backup": backup(args)
    elif args.action == "restore": restore(args)
    else:
        validate(Path(args.directory).resolve())
        print("PASS: checksums, manifest and volume archive paths verified")


if __name__ == "__main__":
    main()
