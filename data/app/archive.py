# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Signed Parquet snapshots and bounded, read-only analytical queries."""

import hashlib
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID, uuid4

import duckdb
from dxos_runtime import audit


class ArchiveError(ValueError):
    pass


def checksum(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


class ArchiveStore:
    def __init__(self, root, key_path):
        self.root, self.key_path = Path(root), Path(key_path)

    def directory(self, tenant):
        return self.root / hashlib.sha256(tenant.encode()).hexdigest()

    def key(self):
        return audit.public_key(self.key_path)

    def read_signed(self, path):
        try:
            envelope = json.loads(path.read_bytes())
            if not audit.verify_seal(envelope, self.key()["public_key"]):
                raise ArchiveError("Invalid archive signature")
            return envelope["document"]
        except (OSError, ValueError, KeyError, TypeError) as exc:
            raise ArchiveError("Missing or invalid signed archive metadata") from exc

    def latest(self, tenant):
        path = self.directory(tenant) / "latest.json"
        exports = path.parent / "exports"
        if not path.exists() and exports.exists() and any(p.is_dir() and not p.name.startswith(".") for p in exports.iterdir()):
            raise ArchiveError("Archive checkpoint pointer is missing; restore it from backup")
        return self.read_signed(path) if path.exists() else None

    def paths(self, tenant, export_id):
        try:
            if str(UUID(export_id)) != export_id:
                raise ValueError("Non-canonical export id")
        except (ValueError, TypeError) as exc:
            raise ArchiveError("Invalid export id") from exc
        directory = self.directory(tenant) / "exports" / export_id
        return directory / "manifest.json", directory / "events.parquet"

    def manifest(self, tenant, export_id, expected=None):
        path, parquet = self.paths(tenant, export_id)
        document = self.read_signed(path)
        if document.get("tenant") != tenant or document.get("id") != export_id:
            raise ArchiveError("Archive identity mismatch")
        if expected and checksum(path) != expected:
            raise ArchiveError("Archive differs from the pinned manifest")
        if not parquet.exists() or checksum(parquet) != document["parquet_sha256"]:
            raise ArchiveError("Parquet checksum mismatch")
        return document

    def verify(self, tenant, export_id, expected=None):
        document = self.manifest(tenant, export_id, expected)
        seen = set()
        previous = document.get("previous")
        while previous:
            if len(seen) >= 1000:
                raise ArchiveError("Archive ancestry exceeds 1000 snapshots")
            if previous["id"] in seen:
                raise ArchiveError("Archive ancestry cycle")
            seen.add(previous["id"])
            old = self.manifest(tenant, previous["id"], previous["manifest_sha256"])
            previous = old.get("previous")
        rows = self.events(tenant, export_id, limit=None, checked=True)
        if len(rows) != document["rows"]:
            raise ArchiveError("Archive row count mismatch")
        for head in document["checkpoints"]:
            selected = [row for row in rows if row["stream"] == head["stream"]]
            if not audit.verify(selected, head)["valid"]:
                raise ArchiveError("Archived event chain is invalid")
        if set(row["stream"] for row in rows) - set(h["stream"] for h in document["checkpoints"]):
            raise ArchiveError("Unknown archived stream")
        return {"valid": True, "manifest_sha256": checksum(self.paths(tenant, export_id)[0]),
                "key": self.key(), "manifest": document}

    def export(self, tenant, snapshots):
        """Caller holds the tenant's archive lock until publication finishes."""
        streams = {item["checkpoint"]["stream"] for item in snapshots}
        if len(streams) != len(snapshots) or streams != {"data", "workflow"}:
            raise ArchiveError("Both source streams are required")
        rows, heads = [], []
        for snapshot in snapshots:
            head, entries = snapshot["checkpoint"], snapshot["entries"]
            if head["tenant"] != tenant or not audit.verify(entries, head)["valid"]:
                raise ArchiveError("Source audit chain is invalid")
            heads.append(head)
            rows.extend(entries)
        heads.sort(key=lambda head: head["stream"])
        previous = self.latest(tenant)
        if previous:
            old = self.verify(tenant, previous["id"], previous["manifest_sha256"])["manifest"]
            for old_head in old["checkpoints"]:
                current = next(head for head in heads if head["stream"] == old_head["stream"])
                anchor = next((r["hash"] for r in rows if r["stream"] == old_head["stream"]
                               and r["seq"] == old_head["seq"]), audit.GENESIS)
                if current["seq"] < old_head["seq"] or anchor != old_head["hash"]:
                    raise ArchiveError("Live history differs from the signed checkpoint")
            if old["checkpoints"] == heads:
                return {**old, "created": False}
        export_id = str(uuid4())
        parent = self.directory(tenant)
        exports = parent / "exports"
        exports.mkdir(parents=True, exist_ok=True)
        stage = exports / (".staging-" + export_id)
        stage.mkdir()
        try:
            parquet = stage / "events.parquet"
            with duckdb.connect(":memory:", config={"threads": "2", "memory_limit": "256MB"}) as db:
                db.execute("CREATE TABLE events (tenant VARCHAR, stream VARCHAR, seq BIGINT, event_id VARCHAR, "
                           "resource_type VARCHAR, resource_id VARCHAR, actor VARCHAR, action VARCHAR, "
                           "created_at VARCHAR, event_json VARCHAR)")
                if rows:
                    db.executemany("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
                        [row[k] for k in ("tenant", "stream", "seq", "event_id", "resource_type", "resource_id", "actor", "action", "created_at")]
                        + [audit.canonical(row).decode()] for row in rows])
                db.execute("COPY (SELECT * FROM events ORDER BY stream, seq) TO ? (FORMAT PARQUET, COMPRESSION ZSTD)", [str(parquet)])
            document = {"format": "dxos.archive.v1", "id": export_id, "tenant": tenant,
                        "created_at": audit.stamp(datetime.now(timezone.utc)), "rows": len(rows),
                        "checkpoints": heads, "parquet_sha256": checksum(parquet), "previous": previous,
                        "coverage": "Events recorded after audit activation; no retroactive proof of older rows"}
            (stage / "manifest.json").write_bytes(audit.canonical(audit.seal(document, self.key_path)))
            manifest_hash = checksum(stage / "manifest.json")
            stage.rename(exports / export_id)
            temporary = parent / (".latest-" + export_id)
            temporary.write_bytes(audit.canonical(audit.seal({"id": export_id, "manifest_sha256": manifest_hash}, self.key_path)))
            os.replace(temporary, parent / "latest.json")
            return {**document, "created": True}
        finally:
            if stage.exists():
                shutil.rmtree(stage)

    def list(self, tenant):
        pointer = self.latest(tenant)
        result = []
        while pointer:
            document = self.manifest(tenant, pointer["id"], pointer["manifest_sha256"])
            result.append({**document, "manifest_sha256": pointer["manifest_sha256"]})
            pointer = document.get("previous")
            if len(result) > 1000:
                raise ArchiveError("Archive listing exceeds 1000 snapshots")
        return result

    def query(self, tenant, export_id, sql, parameters, checked=False):
        if not checked:
            self.manifest(tenant, export_id)
        _, path = self.paths(tenant, export_id)
        with duckdb.connect(":memory:", config={"threads": "2", "memory_limit": "256MB"}) as db:
            # A fixed view over one verified Parquet file; caller never provides SQL.
            db.read_parquet(str(path)).create_view("events")
            return db.execute(sql, parameters).fetchall()

    def report(self, tenant, export_id, group_by):
        expressions = {"resource_type": "resource_type", "action": "action", "stream": "stream", "day": "substr(created_at, 1, 10)"}
        if group_by not in expressions:
            raise ArchiveError("Unsupported report dimension")
        expression = expressions[group_by]
        rows = self.query(tenant, export_id,
            f"SELECT {expression} AS category, count(*) AS count FROM events GROUP BY 1 ORDER BY count DESC, category", [])
        return {"export_id": export_id, "group_by": group_by, "total": sum(row[1] for row in rows),
                "groups": [{"value": value, "count": count} for value, count in rows]}

    def events(self, tenant, export_id, *, group_by=None, value=None, resource_id=None, offset=0, limit=100, checked=False):
        expressions = {"resource_type": "resource_type", "action": "action", "stream": "stream", "day": "substr(created_at, 1, 10)"}
        clauses, args = [], []
        if group_by is not None:
            if group_by not in expressions or value is None:
                raise ArchiveError("Invalid event filter")
            clauses.append(expressions[group_by] + " = ?")
            args.append(value)
        if resource_id:
            clauses.append("resource_id = ?")
            args.append(resource_id)
        sql = "SELECT event_json FROM events" + (" WHERE " + " AND ".join(clauses) if clauses else "") + " ORDER BY stream, seq"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            args += [limit, offset]
        return [json.loads(row[0]) for row in self.query(tenant, export_id, sql, args, checked)]
