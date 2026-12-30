"""Deduplicate, prioritise and log 311 signal and streetlight reports.

    python -m src.triage_engine      # batch run over the cached NYC snapshot
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import pandas as pd

from .audit import AuditLog
from .dedup import Cluster, DedupConfig, Deduplicator
from .rules import RANK, classify

ROOT = Path(__file__).resolve().parents[1]
ENGINE_VERSION = "1.0.0"


def _text(value) -> str:
    return "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)


def _place(report: dict) -> str:
    streets = [_text(report.get(f"intersection_street_{i}")).strip().upper() for i in (1, 2)]
    if not all(streets):
        return ""
    return f"{_text(report.get('borough')).upper()}|" + " & ".join(sorted(streets))


class TriageEngine:
    """Stateful: feed reports in arrival order."""

    def __init__(self, config: DedupConfig | None = None, audit: AuditLog | None = None):
        self.dedup = Deduplicator(config)
        self.audit = audit if audit is not None else AuditLog()
        self.tickets: list[Cluster] = []
        self._seen: set[str] = set()

    def submit(self, report: dict, decided_at: str) -> dict:
        report_id = str(report["unique_key"])
        if report_id in self._seen:
            raise ValueError(f"report {report_id} was already triaged")
        at = report["created_date"]
        lat, lon = report.get("latitude"), report.get("longitude")
        has_xy = not (lat is None or lon is None or pd.isna(lat) or pd.isna(lon))
        lat, lon = (float(lat), float(lon)) if has_xy else (None, None)
        family = report["complaint_type"]
        fields = {k: _text(report.get(k)) for k in ("descriptor", "descriptor_2", "description")}
        priority, rule_id = classify(family, **fields)
        place = _place(report)
        closed = report.get("closed_date")
        closed = None if closed is None or pd.isna(closed) or closed < at else closed

        ticket = self.dedup.match(family, at, lat, lon, place)
        duplicate = ticket is not None
        escalated = False
        if ticket is None:
            ticket = Cluster(report_id, family, at, lat, lon, place, closed, priority, rule_id)
            self.dedup.add(ticket)
            self.tickets.append(ticket)
        elif RANK[priority] < RANK[ticket.priority]:
            ticket.priority, ticket.rule_id, escalated = priority, rule_id, True
        ticket.members.append(report_id)
        self._seen.add(report_id)

        return self.audit.append({
            "report_id": report_id,
            "ticket_id": ticket.ticket_id,
            "reported_at": at.isoformat(),
            "decided_at": decided_at,
            "engine_version": ENGINE_VERSION,
            "inputs": {"complaint_type": family, **fields},
            "report_priority": priority,
            "ticket_priority": ticket.priority,
            "rule_id": rule_id,
            "is_duplicate": duplicate,
            "escalated_ticket": escalated,
        })


def load_nyc(path: Path | None = None) -> pd.DataFrame:
    path = path or ROOT / "data" / "raw" / "nyc_311_signal_streetlight.csv"
    frame = pd.read_csv(path, dtype={"unique_key": str}, parse_dates=["created_date", "closed_date"])
    return frame.sort_values(["created_date", "unique_key"], kind="stable").reset_index(drop=True)


def run_batch(frame: pd.DataFrame, decided_at: str, config: DedupConfig | None = None):
    """Triage a time-ordered frame. Returns (engine, per-report table, per-ticket table)."""
    engine = TriageEngine(config)
    decisions = pd.DataFrame([engine.submit(r, decided_at) for r in frame.to_dict("records")])
    first = frame.set_index("unique_key")
    tickets = pd.DataFrame([{
        "ticket_id": t.ticket_id,
        "priority": t.priority,
        "rule_id": t.rule_id,
        "n_reports": len(t.members),
    } for t in engine.tickets]).join(first, on="ticket_id")
    hours = (tickets["closed_date"] - tickets["created_date"]).dt.total_seconds() / 3600
    tickets["closure_hours"] = hours.where(hours >= 0)
    return engine, decisions, tickets


def manifest() -> dict:
    return json.loads((ROOT / "data" / "MANIFEST.json").read_text(encoding="utf-8"))


def main() -> None:
    stamp = manifest()["datasets"]["nyc"]["downloaded_utc"]
    engine, decisions, tickets = run_batch(load_nyc(), stamp)
    engine.audit.save(ROOT / "results" / "audit_log.jsonl")
    print(f"{len(decisions):,} reports -> {len(tickets):,} tickets; audit head {engine.audit.head}")


if __name__ == "__main__":
    main()
