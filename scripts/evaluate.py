"""Compute every reported number from the cached snapshot into results/metrics.json."""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import ml_baseline  # noqa: E402
from src.export_gdot_log import DEFAULT_START, build_log, write_log  # noqa: E402
from src.fetch_check import require_verified_snapshot  # noqa: E402
from src.rules import P1  # noqa: E402
from src.triage_engine import load_nyc, manifest, run_batch  # noqa: E402


def compute():
    source = require_verified_snapshot()["nyc"]
    reports = load_nyc()
    engine, decisions, tickets = run_batch(reports, manifest()["datasets"]["nyc"]["downloaded_utc"])
    log = build_log(tickets, DEFAULT_START)
    ticket_priority = dict(zip(tickets["ticket_id"], tickets["priority"]))
    p1 = decisions["report_priority"] == P1
    closure = {}
    for priority, group in tickets.groupby("priority"):
        hours = group["closure_hours"].dropna()
        closure[priority] = {
            "tickets": len(group), "with_closure_time": len(hours),
            "open": int(group["closed_date"].isna().sum()),
            "mean_h": round(float(hours.mean()), 1),
            "median_h": round(float(hours.median()), 1),
            "p90_h": round(float(hours.quantile(0.9)), 1),
        }
    metrics = {
        "source_sha256": source["sha256"],
        "raw_reports": len(reports),
        "tickets_after_dedup": len(tickets),
        "duplicates_merged": int(decisions["is_duplicate"].sum()),
        "duplicate_reduction_pct": round(100 * float(decisions["is_duplicate"].mean()), 1),
        "tickets_escalated_by_later_report": int(decisions["escalated_ticket"].sum()),
        "tickets_by_priority": {k: int(v) for k, v in
                                tickets["priority"].value_counts().sort_index().items()},
        "reports_by_rule": {k: int(v) for k, v in decisions["rule_id"].value_counts().items()},
        "p1_reports": int(p1.sum()),
        "p1_reports_in_non_p1_ticket": int(sum(
            ticket_priority[t] != P1 for t in decisions.loc[p1, "ticket_id"])),
        "closure_by_priority": closure,
        "export_start": DEFAULT_START,
        "export_signal_tickets": len(log),
        "export_signal_p1": int((log["priority"] == P1).sum()),
        "audit_head": engine.audit.head,
        "ml_routine_score": ml_baseline.routine_score(tickets),
        "ml_model_only_p1": ml_baseline.model_only_p1(reports, p1),
    }
    return metrics, engine, log


def main() -> None:
    metrics, engine, log = compute()
    out = ROOT / "results"
    out.mkdir(exist_ok=True)
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n",
                                      encoding="utf-8", newline="\n")
    engine.audit.save(out / "audit_log.jsonl")
    write_log(log, out, DEFAULT_START)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
