# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 HouHackathon-CHP
"""Recoverable process starts shared by package and compatibility APIs."""

from functools import lru_cache
from sqlalchemy import text
from fastapi import HTTPException


@lru_cache(maxsize=4)
def ensure_start_dedup(engine):
    if engine.dialect.name != "postgresql":
        return False
    # Namespace only DX-OS starts. History is retained, including completed runs,
    # so a lost HTTP response cannot create a second process for the same case.
    with engine.begin() as connection:
        connection.execute(text("""
            CREATE UNIQUE INDEX IF NOT EXISTS dxos_process_business_key
            ON act_hi_procinst (tenant_id_, business_key_)
            WHERE business_key_ LIKE 'dxos:%'
        """))
    return True


def process_id(db, link, tenant, reference, owner, flowable):
    if link.process_id:
        return link.process_id
    found = flowable.find_process(tenant, reference)
    if found:
        link.process_id, link.start_status = found, "active"
        db.commit()
        return found
    safe_retry = ensure_start_dedup(db.get_bind())
    if link.start_status != "pending" and not safe_retry:
        raise HTTPException(503, detail={"case_id": reference, "message": "Start uncertain; durable deduplication unavailable"})
    link.start_status = "starting"
    db.commit()
    # SQLAlchemy expires the row at commit; refresh with a lock before sending.
    db.refresh(link, with_for_update=True)
    if link.process_id:
        return link.process_id
    try:
        found = flowable.start(link.definition_id, tenant, reference, owner)
    except HTTPException as exc:
        if exc.status_code == 422:
            link.start_status = "pending"
            db.commit()
        raise
    link.process_id, link.start_status = found, "active"
    db.commit()
    return found
