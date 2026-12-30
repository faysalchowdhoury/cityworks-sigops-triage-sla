"""Draw assets/hero_triage_sla_funnel.{png,pdf} from the cached public snapshot."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate import compute  # noqa: E402

INK, GREY, MUTED = "#111111", "#9AA3AD", "#6B6B6B"
NAVY, RED, AMBER = "#1F3A5F", "#9E2A2B", "#C98A2B"

plt.rcParams.update({
    "font.family": "serif", "font.serif": ["Times New Roman", "Georgia", "DejaVu Serif"],
    "mathtext.fontset": "stix", "pdf.fonttype": 42, "figure.facecolor": "#FFFFFF",
    "axes.facecolor": "#FFFFFF", "savefig.facecolor": "#FFFFFF", "font.size": 11,
    "text.color": INK, "axes.labelcolor": INK, "xtick.color": INK, "ytick.color": INK,
})


def callout(ax, text, xy, xytext):
    ax.annotate(text, xy=xy, xytext=xytext, fontsize=10, va="center", ha="left",
                linespacing=1.35,
                bbox=dict(boxstyle="square,pad=0.45", fc="white", ec=INK, lw=0.9),
                arrowprops=dict(arrowstyle="-", color=INK, lw=0.9, shrinkA=0, shrinkB=2))


def funnel(ax, m, chicago):
    split = m["tickets_by_priority"]
    routine = split["P2"] + split["P3"]
    start = pd.Timestamp(m["export_start"])
    end = pd.bdate_range(start, periods=5)[-1]
    stages = [
        ("Raw public 311 reports", m["raw_reports"], GREY),
        ("Tickets after deduplication", m["tickets_after_dedup"], NAVY),
        ("P1 safety-critical override", split["P1"], RED),
        ("Routine timing / maintenance (P2 + P3)", routine, AMBER),
        (f"5-day SigOps log (signals, {start.day}–{end.day} {end:%b})",
         m["export_signal_tickets"], INK),
    ]
    top = m["raw_reports"]
    for i, (label, value, colour) in enumerate(stages):
        ax.barh(i, value, height=0.46, color=colour)
        ax.text(0, i - 0.36, label, fontsize=11, va="bottom")
        ax.text(value + top * 0.012, i, f"{value:,}", va="center", fontsize=11,
                fontweight="bold")
    holdout = chicago["default"]["holdout"]
    column = top * 1.19  # callouts sit in their own column, clear of every bar
    callout(ax, f"{m['duplicate_reduction_pct']}% of reports merged\n"
                f"({m['duplicates_merged']:,} duplicates)",
            (m["tickets_after_dedup"] + top * 0.12, 1.0), (column, 0.55))
    callout(ax, "Dedup check against Chicago\ncity flags: "
                f"precision {holdout['precision']:.2f},\nrecall {holdout['recall']:.2f}",
            (m["tickets_after_dedup"] + top * 0.12, 1.12), (column, 1.55))
    callout(ax, f"{m['p1_reports_in_non_p1_ticket']} of {m['p1_reports']:,} rule-matched\n"
                "hazard reports ranked below P1\n(guaranteed by rule design)",
            (split["P1"] + top * 0.11, 2.0), (column, 2.65))
    ax.set_xlim(0, top * 1.68)
    ax.set_ylim(len(stages) - 0.55, -0.75)
    ax.axis("off")
    ax.set_title("(a) Triage funnel", loc="left", fontsize=13, fontweight="bold", pad=12)


def closure_bars(ax, m):
    names = {"P1": "P1\nImmediate", "P2": "P2\nUrgent", "P3": "P3\nRoutine"}
    data = m["closure_by_priority"]
    top = max(d["mean_h"] for d in data.values())
    for i, (key, colour) in enumerate(zip(names, (RED, AMBER, NAVY))):
        d = data[key]
        ax.bar(i, d["mean_h"], width=0.56, color=colour, label="_")
        ax.plot([i - 0.28, i + 0.28], [d["median_h"]] * 2, color=INK, lw=2.2,
                label="Median" if i == 0 else "_")
        ax.text(i, d["mean_h"] + top * 0.015,
                f"mean {d['mean_h']:,.0f} h\nmedian {d['median_h']:,.1f} h",
                ha="center", va="bottom", fontsize=10.5)
    ax.set_xticks(range(3), [f"{v}\n(n = {data[k]['with_closure_time']:,})"
                             for k, v in names.items()])
    ax.set_ylabel("311 ticket closure time (hours)")
    ax.set_ylim(0, top * 1.22)
    ax.set_xlim(-0.55, 2.55)
    ax.spines[["top", "right"]].set_visible(False)
    share = data["P1"]["median_h"]
    callout(ax, f"Half of P1 tickets close\nwithin {share:.1f} h; the mean is\n"
                "pulled up by a long tail", (0.05, data["P1"]["mean_h"] + top * 0.14),
            (0.02, top * 0.80))
    ax.set_title("(b) Closure time by priority", loc="left", fontsize=13,
                 fontweight="bold", pad=12)


def main() -> None:
    metrics, _, _ = compute()
    chicago = json.loads((ROOT / "results" / "dedup_validation.json").read_text(encoding="utf-8"))
    fig, (left, right) = plt.subplots(1, 2, figsize=(13.5, 6.4),
                                      gridspec_kw={"width_ratios": [1.45, 1]})
    fig.subplots_adjust(left=0.03, right=0.98, top=0.90, bottom=0.19, wspace=0.18)
    funnel(left, metrics, chicago)
    closure_bars(right, metrics)
    fig.text(0.03, 0.025,
             "Source: NYC 311 Open Data (erm2-nwe9), Traffic Signal and Street Light Condition, "
             f"1 Jul – 30 Sep 2026 — SHA-256 {metrics['source_sha256'][:16]}… "
             "(data/MANIFEST.json). Duplicate check: Chicago 311 (v6vf-nfxy), Sep 2026.",
             fontsize=9, color=MUTED)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    for suffix in ("png", "pdf"):
        meta = {"CreationDate": None} if suffix == "pdf" else None
        fig.savefig(assets / f"hero_triage_sla_funnel.{suffix}", dpi=300, metadata=meta)
    plt.close(fig)
    print("wrote assets/hero_triage_sla_funnel.png and .pdf")


if __name__ == "__main__":
    main()
