# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Transactional hash chains and externally pinnable Ed25519 checkpoints."""

import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile
from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, JSON, String, UniqueConstraint, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

GENESIS = "0" * 64


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def stamp(value):
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


class Base(DeclarativeBase):
    pass


class Head(Base):
    __tablename__ = "core_audit_heads"
    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    stream: Mapped[str] = mapped_column(String(32), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer)
    hash: Mapped[str] = mapped_column(String(64))


class Entry(Base):
    __tablename__ = "core_audit_entries"
    __table_args__ = (UniqueConstraint("tenant", "stream", "event_id"),)
    tenant: Mapped[str] = mapped_column(String(128), primary_key=True)
    stream: Mapped[str] = mapped_column(String(32), primary_key=True)
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    event_id: Mapped[str] = mapped_column(String(128))
    resource_type: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str] = mapped_column(String(128), index=True)
    actor: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(128))
    details: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


def view(row):
    return {"tenant": row.tenant, "stream": row.stream, "seq": row.seq, "event_id": row.event_id,
            "resource_type": row.resource_type, "resource_id": row.resource_id,
            "actor": row.actor, "action": row.action, "details": row.details,
            "created_at": stamp(row.created_at), "prev_hash": row.prev_hash, "hash": row.hash}


def digest(value):
    return hashlib.sha256(canonical({key: item for key, item in value.items() if key != "hash"})).hexdigest()


def append(db, *, tenant, stream, event_id, resource_type, resource_id, actor, action, details):
    """Append inside the caller's transaction; the head lock serializes each stream."""
    db.execute(text("INSERT INTO core_audit_heads (tenant, stream, seq, hash) "
                    "VALUES (:tenant, :stream, 0, :hash) ON CONFLICT (tenant, stream) DO NOTHING"),
               {"tenant": tenant, "stream": stream, "hash": GENESIS})
    head = db.scalar(select(Head).where(Head.tenant == tenant, Head.stream == stream).with_for_update())
    row = Entry(tenant=tenant, stream=stream, seq=head.seq + 1, event_id=event_id,
                resource_type=resource_type, resource_id=resource_id, actor=actor, action=action,
                details=details, created_at=datetime.now(timezone.utc), prev_hash=head.hash, hash="")
    row.hash = digest(view(row))
    db.add(row)
    head.seq = row.seq
    head.hash = row.hash
    db.flush()
    return row


def snapshot(db, tenant, stream, limit=50000):
    head = db.get(Head, (tenant, stream))
    checkpoint = {"tenant": tenant, "stream": stream, "seq": head.seq if head else 0,
                  "hash": head.hash if head else GENESIS}
    rows = [view(row) for row in db.scalars(select(Entry).where(
        Entry.tenant == tenant, Entry.stream == stream, Entry.seq <= checkpoint["seq"])
        .order_by(Entry.seq).limit(limit + 1))]
    if len(rows) > limit:
        raise ValueError("Audit snapshot exceeds the export limit; partitioned export is required")
    return rows, checkpoint


def verify(rows, checkpoint):
    previous = GENESIS
    for expected, row in enumerate(rows, 1):
        if (row["tenant"] != checkpoint["tenant"] or row["stream"] != checkpoint["stream"]
                or row["seq"] != expected or row["prev_hash"] != previous or digest(row) != row["hash"]):
            return {"valid": False, "first_invalid_seq": expected}
        previous = row["hash"]
    valid = checkpoint["seq"] == len(rows) and checkpoint["hash"] == previous
    return {"valid": valid, "entries": len(rows), "head": previous}


def signing_key(path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        key = Ed25519PrivateKey.generate()
        content = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                    serialization.NoEncryption())
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".signing-")
        try:
            with os.fdopen(descriptor, "wb") as output:
                output.write(content)
            try:
                os.link(temporary, path)
            except FileExistsError:
                pass
        finally:
            os.unlink(temporary)
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Audit signing key must be Ed25519")
    return key


def public_key(path):
    from cryptography.hazmat.primitives import serialization
    raw = signing_key(path).public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return {"algorithm": "Ed25519", "key_id": hashlib.sha256(raw).hexdigest(),
            "public_key": base64.b64encode(raw).decode()}


def seal(document, path):
    return {"document": document, "key": public_key(path),
            "signature": base64.b64encode(signing_key(path).sign(canonical(document))).decode()}


def verify_seal(envelope, trusted_public_key):
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(trusted_public_key, validate=True))
        key.verify(base64.b64decode(envelope["signature"], validate=True), canonical(envelope["document"]))
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False
