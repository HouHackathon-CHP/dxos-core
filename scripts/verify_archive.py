# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Verify a copied snapshot using a separately pinned public key and manifest hash."""

import argparse
import base64
import hashlib
import json
from pathlib import Path
import sys

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/dxos-runtime/src"))
from dxos_runtime import audit  # noqa: E402


def verify(directory, public_key, expected_sha256):
    path = Path(directory)
    content = (path / "manifest.json").read_bytes()
    if hashlib.sha256(content).hexdigest() != expected_sha256:
        raise ValueError("Manifest differs from the independent checkpoint")
    envelope = json.loads(content)
    if not audit.verify_seal(envelope, public_key):
        raise ValueError("Signature does not match the trusted public key")
    doc = envelope["document"]
    with (path / "events.parquet").open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != doc["parquet_sha256"]:
            raise ValueError("Parquet checksum mismatch")
    with duckdb.connect(":memory:") as db:
        rows = [json.loads(item[0]) for item in db.execute(
            "SELECT event_json FROM read_parquet(?) ORDER BY stream, seq", [str(path / "events.parquet")]).fetchall()]
    if len(rows) != doc["rows"] or {row["stream"] for row in rows} - {h["stream"] for h in doc["checkpoints"]}:
        raise ValueError("Archive row count or stream mismatch")
    for head in doc["checkpoints"]:
        if head["tenant"] != doc["tenant"] or not audit.verify([r for r in rows if r["stream"] == head["stream"]], head)["valid"]:
            raise ValueError("Archived chain is invalid")
    return {"valid": True, "id": doc["id"], "tenant": doc["tenant"], "events": len(rows),
            "key_id": hashlib.sha256(base64.b64decode(public_key, validate=True)).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", help="Copied export directory with manifest.json and events.parquet")
    parser.add_argument("--public-key", required=True, help="Base64 Ed25519 key pinned independently")
    parser.add_argument("--expected-sha256", required=True, help="Manifest digest pinned independently")
    args = parser.parse_args()
    print(json.dumps(verify(args.directory, args.public_key, args.expected_sha256)))


if __name__ == "__main__":
    main()
