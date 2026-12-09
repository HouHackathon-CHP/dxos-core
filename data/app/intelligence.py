# SPDX-FileCopyrightText: 2026 HouHackathon-CHP
# SPDX-License-Identifier: Apache-2.0

"""Provider-neutral, advisory classification capability with auditable results."""

import json
import os
from typing import Annotated, Literal
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy.orm import Session
from dxos_runtime import audit


class Example(BaseModel):
    label: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=3, max_length=2000)


class ClassificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=5, max_length=4000)
    labels: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(min_length=2, max_length=20)
    examples: list[Example] = Field(min_length=2, max_length=120)

    @model_validator(mode="after")
    def references(self):
        if len(set(self.labels)) != len(self.labels) or set(e.label for e in self.examples) != set(self.labels):
            raise ValueError("Each unique declared label requires a reference example")
        return self


class RankedLabel(BaseModel):
    label: str
    score: float = Field(ge=0, le=1, allow_inf_nan=False)


class ClassificationResult(BaseModel):
    format: Literal["dxos.ai.classification.v1"]
    advisory: Literal[True]
    model_version: str = Field(min_length=1, max_length=200)
    ranked_labels: list[RankedLabel] = Field(min_length=2, max_length=20)
    abstained: bool


def classify_provider(body, identity):
    url = os.getenv("INTELLIGENCE_URL", "").rstrip("/")
    secret = os.getenv("INTELLIGENCE_SECRET", "")
    if not url or not secret:
        raise HTTPException(503, detail="Intelligence provider is not configured")
    request = Request(url + "/capabilities/classify", data=body.model_dump_json().encode(), method="POST", headers={
        "Content-Type": "application/json", "X-Internal-Secret": secret,
        "X-DXOS-Tenant": identity[1], "X-DXOS-User": identity[0]})
    try:
        with urlopen(request, timeout=30) as response:
            result = ClassificationResult.model_validate(json.loads(response.read(65536)))
        if len(result.ranked_labels) != len(body.labels) or {r.label for r in result.ranked_labels} != set(body.labels):
            raise ValueError("Provider returned undeclared labels")
        return result.model_dump()
    except (HTTPError, URLError, TimeoutError, ValueError, ValidationError) as exc:
        raise HTTPException(503, detail="Intelligence provider unavailable or returned an invalid result") from exc


def register_intelligence(app, engine, caller):
    @app.post("/intelligence/classify")
    def classify(body: ClassificationRequest, identity=Depends(caller)):
        if "public" in identity[2]:
            raise HTTPException(403, detail="Authenticated user required")
        result = classify_provider(body, identity)
        request_id = str(uuid4())
        with Session(engine) as db:
            audit.append(db, tenant=identity[1], stream="data", event_id=request_id, resource_type="inference",
                         resource_id=request_id, actor=identity[0], action="classify",
                         details={"application": identity.application, "input": body.model_dump(), "output": result})
            db.commit()
        return {**result, "request_id": request_id}
