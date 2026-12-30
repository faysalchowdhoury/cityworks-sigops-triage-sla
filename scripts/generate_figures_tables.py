"""Supporting figures (assets/fig2-4) and tables (results/tables) from the cached snapshot."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate import compute  # noqa: E402
from generate_hero_figure import AMBER, INK, MUTED, NAVY, RED  # noqa: E402  (shared style)
from src.rules import LABELS, P1  # noqa: E402
from src.triage_engine import load_nyc, manifest, run_batch  # noqa: E402

COLOURS = {"P1": RED, "P2": AMBER, "P3": NAVY}
NYC_NOTE = "Source: NYC 311 (erm2-nwe9), 1 Jul – 30 Sep 2026."


def save(fig, name: str, note: str) -> None:
    fig.text(0.01, 0.01, note, fontsize=9, color=MUTED)
    for suffix in ("png", "pdf"):
        meta = {"CreationDate": None} if suffix == "pdf" else None
        fig.savefig(ROOT / "assets" / f"{name}.{suffix}", dpi=300, metadata=meta)
    plt.close(fig)


def tidy(ax) -> None:
    ax.spines[["top", "right"]].set_visible(False)


def closure_curves(tickets: pd.DataFrame) -> None:
    """Share of all tickets closed by each age. Open tickets stay in the denominator.

    Every ticket was at least 90 days old at download, so the curves need no
    censoring correction up to 2,000 hours.
    """
    fig, ax = plt.subplots(figsize=(8, 5))
    fig.subplots_adjust(left=0.1, right=0.97, top=0.95, bottom=0.17)
    grid = np.logspace(-1, np.log10(2000), 300)
    for key, group in tickets.groupby("priority"):
        hours = np.sort(group["closure_hours"].dropna().to_numpy())
        share = 100 * np.searchsorted(hours, grid, side="right") / len(group)
        ax.plot(grid, share, color=COLOURS[key], lw=2.2,
                label=f"{LABELS[key]} (n = {len(group):,})")
    for h, label in ((24, "1 day"), (168, "7 days"), (720, "30 days")):
        ax.axvline(h, color=MUTED, lw=0.8, ls=":")
        ax.text(h * 1.06, 3, label, fontsize=9.5, color=MUTED)
    ax.set_xscale("log")
    ax.set_xticks([0.1, 1, 10, 100, 1000], ["0.1", "1", "10", "100", "1,000"])
    ax.set_xlim(0.1, 2000)
    ax.set_ylim(0, 100)
    ax.set_xlabel("Hours since first report (log scale)")
    ax.set_ylabel("Tickets closed (%)")
    ax.legend(frameon=False, loc="upper left")
    tidy(ax)
    save(fig, "fig2_closure_curves", NYC_NOTE)


def dedup_sweep(validation: dict) -> None:
    fig, ax = plt.subplots(figsize=(8, 5.4))
    fig.subplots_adjust(left=0.1, right=0.97, top=0.95, bottom=0.16)
    styles = {10: (AMBER, "o"), 30: (RED, "s"), 50: (NAVY, "^"), 100: (MUTED, "D")}
    for radius, (colour, marker) in styles.items():
        rows = [s for s in validation["sweep"] if s["radius_m"] == radius]
        ax.plot([s["holdout"]["recall"] for s in rows],
                [s["holdout"]["precision"] for s in rows],
                color=colour, marker=marker, lw=1.6, label=f"{radius} m radius")
        if radius == 30:
            for s in rows:
                ax.annotate(f"{s['window_h']} h", (s["holdout"]["recall"],
                            s["holdout"]["precision"]), textcoords="offset points",
                            xytext=(-30, -16) if s["window_h"] == 24 else (4, 8),
                            fontsize=9.5)
    default = validation["default"]["holdout"]
    ax.scatter(default["recall"], default["precision"], s=260, facecolors="none",
               edgecolors=INK, lw=1.4, zorder=5, label="Default (30 m, 72 h)")
    ax.set_xlabel("Recall of city-flagged duplicates")
    ax.set_ylabel("Precision")
    ax.legend(frameon=False, loc="lower left")
    tidy(ax)
    save(fig, "fig3_dedup_sweep",
         "Source: Chicago 311 (v6vf-nfxy), September 2026 holdout, city duplicate flag.")


def rule_counts(metrics: dict, p1_rules: set) -> None:
    rows = sorted(metrics["reports_by_rule"].items(), key=lambda kv: kv[1])
    fig, ax = plt.subplots(figsize=(9, 4.8))
    fig.subplots_adjust(left=0.36, right=0.93, top=0.97, bottom=0.17)
    names = [k.replace("_", " ").capitalize() for k, _ in rows]
    colours = [RED if k in p1_rules else NAVY for k, _ in rows]
    ax.barh(names, [v for _, v in rows], color=colours, height=0.62)
    for i, (_, v) in enumerate(rows):
        ax.text(v + 100, i, f"{v:,}", va="center", fontsize=10)
    ax.set_xlim(0, max(v for _, v in rows) * 1.12)
    ax.xaxis.set_major_formatter("{x:,.0f}")
    ax.set_xlabel("Reports (red = P1 override, blue = P2 or P3)")
    tidy(ax)
    save(fig, "fig4_rule_counts", NYC_NOTE)


def write_table(frame: pd.DataFrame, name: str) -> str:
    """Write CSV and booktabs LaTeX; return Markdown."""
    out = ROOT / "results" / "tables"
    out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / f"{name}.csv", index=False, lineterminator="\n")
    header = list(frame.columns)
    body = frame.astype(str).values.tolist()
    escape = lambda s: s.replace("%", r"\%").replace("_", r"\_")  # noqa: E731
    align = "l" + "r" * (len(header) - 1)
    tex = [rf"\begin{{tabular}}{{{align}}}", r"\toprule",
           " & ".join(map(escape, header)) + r" \\", r"\midrule",
           *[" & ".join(map(escape, row)) + r" \\" for row in body],
           r"\bottomrule", r"\end{tabular}"]
    (out / f"{name}.tex").write_text("\n".join(tex) + "\n", encoding="utf-8", newline="\n")
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header),
             *["| " + " | ".join(row) + " |" for row in body]]
    return "\n".join(lines)


def tables(metrics: dict, tickets: pd.DataFrame, validation: dict) -> None:
    priority_rows = []
    for key, d in metrics["closure_by_priority"].items():
        group = tickets[tickets["priority"] == key]
        within = lambda h: f"{100 * (group['closure_hours'] <= h).mean():.1f}"  # noqa: E731
        priority_rows.append({
            "Priority": LABELS[key], "Tickets": f"{d['tickets']:,}", "Open": f"{d['open']:,}",
            "Median h": f"{d['median_h']:,.1f}", "Mean h": f"{d['mean_h']:,.1f}",
            "P90 h": f"{d['p90_h']:,.1f}", "Closed in 24 h %": within(24),
            "Closed in 7 d %": within(168),
        })
    dedup_rows = [{
        "Radius m": str(s["radius_m"]), "Window h": str(s["window_h"]),
        "Precision": f"{s['holdout']['precision']:.3f}",
        "Recall": f"{s['holdout']['recall']:.3f}", "F1": f"{s['holdout']['f1']:.3f}",
    } for s in validation["sweep"] if s["radius_m"] in (10, 30, 50)
        and s["window_h"] in (24, 72, 336)]
    text = ("# Result tables\n\nGenerated by `scripts/generate_figures_tables.py`.\n\n"
            "## Table 1. Tickets and closure by priority (NYC)\n\n"
            + write_table(pd.DataFrame(priority_rows), "table1_priority")
            + "\n\nMean, median and P90 use closed tickets. The two 'closed in' columns use all "
              "tickets, open ones included.\n\n"
              "## Table 2. Deduplication sweep (Chicago, September holdout)\n\n"
            + write_table(pd.DataFrame(dedup_rows), "table2_dedup") + "\n")
    (ROOT / "results" / "tables" / "README.md").write_text(text, encoding="utf-8", newline="\n")
    print(text)


def main() -> None:
    metrics, _, _ = compute()
    reports = load_nyc()
    _, decisions, tickets = run_batch(reports, manifest()["datasets"]["nyc"]["downloaded_utc"])
    validation = json.loads((ROOT / "results" / "dedup_validation.json")
                            .read_text(encoding="utf-8"))
    closure_curves(tickets)
    dedup_sweep(validation)
    rule_counts(metrics, set(decisions.loc[decisions["report_priority"] == P1, "rule_id"]))
    tables(metrics, tickets, validation)


if __name__ == "__main__":
    main()
