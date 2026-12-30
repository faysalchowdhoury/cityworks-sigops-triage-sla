"""Export a 5-day, GDOT-style SigOps adjustment log (CSV and JSON).

This is a template, not an official GDOT or Cityworks format. Public 311 data has
no record of field adjustments, so those columns are left blank for a technician.

    python -m src.export_gdot_log --start 2026-09-14
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from .triage_engine import ROOT, load_nyc, manifest, run_batch

DEFAULT_START = "2026-09-14"
TECHNICIAN_COLUMNS = ["local_adjustment_action", "adjusted_by", "adjustment_timestamp",
                      "field_notes"]
COLUMNS = ["ticket_id", "report_date", "reported_at", "asset_family", "location", "borough",
           "priority", "rule_id", "descriptor", "descriptor_2", "linked_reports",
           "closeout_at", "closure_hours", "status", *TECHNICIAN_COLUMNS]


def build_log(tickets: pd.DataFrame, start: str = DEFAULT_START, signals_only: bool = True):
    """Tickets opened on five consecutive weekdays beginning at `start`."""
    days = pd.bdate_range(start, periods=5)
    keep = tickets["created_date"].dt.normalize().isin(days)
    if signals_only:
        keep &= tickets["complaint_type"] == "Traffic Signal Condition"
    t = tickets[keep].sort_values(["created_date", "ticket_id"])
    location = (t["intersection_street_1"].fillna("") + " & "
                + t["intersection_street_2"].fillna("")).str.strip(" &")
    log = pd.DataFrame({
        "ticket_id": t["ticket_id"],
        "report_date": t["created_date"].dt.strftime("%Y-%m-%d"),
        "reported_at": t["created_date"].dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "asset_family": t["complaint_type"],
        "location": location,
        "borough": t["borough"],
        "priority": t["priority"],
        "rule_id": t["rule_id"],
        "descriptor": t["descriptor"],
        "descriptor_2": t["descriptor_2"],
        "linked_reports": t["n_reports"],
        "closeout_at": t["closed_date"].dt.strftime("%Y-%m-%dT%H:%M:%S"),
        "closure_hours": t["closure_hours"].round(2),
        "status": t["status"],
        **{c: "" for c in TECHNICIAN_COLUMNS},
    })
    return log[COLUMNS]


def write_log(log: pd.DataFrame, out_dir: Path, start: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = out_dir / f"sigops_adjustment_log_{start}"
    log.to_csv(stem.with_suffix(".csv"), index=False, lineterminator="\n")
    source = manifest()["datasets"]["nyc"]
    payload = {
        "template": "GDOT-style 5-day SigOps adjustment log (unofficial)",
        "period": [str(d.date()) for d in pd.bdate_range(start, periods=5)],
        "source": {"name": source["name"], "sha256": source["sha256"]},
        "records": json.loads(log.to_json(orient="records")),
    }
    with stem.with_suffix(".json").open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, indent=2) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--start", default=DEFAULT_START, help="first weekday, YYYY-MM-DD")
    parser.add_argument("--include-streetlights", action="store_true")
    args = parser.parse_args()
    _, _, tickets = run_batch(load_nyc(), manifest()["datasets"]["nyc"]["downloaded_utc"])
    log = build_log(tickets, args.start, not args.include_streetlights)
    write_log(log, ROOT / "results", args.start)
    print(f"{len(log):,} tickets exported to results/")


if __name__ == "__main__":
    main()
