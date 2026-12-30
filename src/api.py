"""Minimal FastAPI wrapper. Demonstration only: no authentication, single process.

    uvicorn src.api:app --reload
"""
from __future__ import annotations

import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from .audit import AuditLog, verify_chain
from .triage_engine import ROOT, TriageEngine


class Ticket(BaseModel):
    model_config = ConfigDict(extra="forbid")  # rejects requester names, phones, etc.

    unique_key: str = Field(min_length=1, max_length=64)
    created_date: datetime
    complaint_type: Literal["Traffic Signal Condition", "Street Light Condition"]
    descriptor: str = Field("", max_length=100)
    descriptor_2: str = Field("", max_length=100)
    description: str = Field("", max_length=1000,
                             description="Screened for hazard words; never stored.")
    borough: str = Field("", max_length=40)
    intersection_street_1: str = Field("", max_length=100)
    intersection_street_2: str = Field("", max_length=100)
    latitude: float | None = Field(None, ge=-90, le=90)
    longitude: float | None = Field(None, ge=-180, le=180)


class RedactingLog(AuditLog):
    """Free text may carry personal details, so only its hazard result is kept."""

    def append(self, record: dict) -> dict:
        inputs = {k: v for k, v in record["inputs"].items() if k != "description"}
        return super().append({**record, "inputs": inputs})


def create_app(log_path: Path | None = None) -> FastAPI:
    app = FastAPI(title="SigOps 311 triage", version="1.0.0")
    log_path = log_path or Path(os.environ.get("TRIAGE_AUDIT_LOG",
                                               ROOT / "results" / "api_audit_log.jsonl"))
    audit = RedactingLog(log_path)
    engine = TriageEngine(audit=audit)
    lock = threading.Lock()
    # Ticket clusters live in memory; after a restart only report ids are restored.
    engine._seen.update(e["report_id"] for e in audit.entries)

    @app.post("/tickets", status_code=201)
    def submit(ticket: Ticket) -> dict:
        report = ticket.model_dump()
        # Compare on local wall-clock time, matching the source data.
        report["created_date"] = ticket.created_date.replace(tzinfo=None)
        with lock:
            try:
                return engine.submit(report, datetime.now(timezone.utc).isoformat())
            except ValueError as error:
                raise HTTPException(409, str(error)) from error

    @app.get("/audit")
    def entries(offset: int = Query(0, ge=0), limit: int = Query(100, ge=1, le=1000),
                ticket_id: str | None = None) -> dict:
        rows = [e for e in audit.entries if ticket_id in (None, e["ticket_id"])]
        return {"total": len(rows), "head": audit.head, "entries": rows[offset:offset + limit]}

    @app.get("/audit/verify")
    def verify() -> dict:
        return {"valid": verify_chain(audit.entries), "entries": len(audit.entries),
                "head": audit.head}

    return app


app = create_app()
