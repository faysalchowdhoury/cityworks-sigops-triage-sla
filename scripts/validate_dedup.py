"""Score the deduplicator against Chicago 311's own `duplicate` flag.

Parameters are compared on July-August; September is reported separately.
Writes results/dedup_validation.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.dedup import Cluster, DedupConfig, Deduplicator  # noqa: E402

SPLIT = pd.Timestamp("2026-09-01")


def predict(frame: pd.DataFrame, config: DedupConfig) -> pd.DataFrame:
    dedup = Deduplicator(config)
    out = []
    for r in frame.itertuples():
        lat, lon = (None, None) if pd.isna(r.latitude) else (r.latitude, r.longitude)
        hit = dedup.match(r.sr_type, r.created_date, lat, lon, "")
        if hit is None:
            closed = None if pd.isna(r.closed_date) else r.closed_date
            dedup.add(Cluster(r.sr_number, r.sr_type, r.created_date, lat, lon, "", closed))
        out.append(None if hit is None else hit.ticket_id)
    return frame.assign(predicted_parent=out)


def score(result: pd.DataFrame) -> dict:
    predicted = result["predicted_parent"].notna()
    truth = result["duplicate"]
    hits = predicted & truth
    precision = hits.sum() / max(predicted.sum(), 1)
    recall = hits.sum() / max(truth.sum(), 1)
    return {
        "reports": len(result),
        "city_flagged_duplicates": int(truth.sum()),
        "predicted_duplicates": int(predicted.sum()),
        "precision": round(float(precision), 3),
        "recall": round(float(recall), 3),
        "f1": round(float(2 * precision * recall / max(precision + recall, 1e-9)), 3),
        "same_parent_share_of_hits": round(float(
            (result.loc[hits, "predicted_parent"] == result.loc[hits, "parent_sr_number"]).mean()), 3),
    }


def main() -> None:
    frame = pd.read_csv(ROOT / "data" / "raw" / "chicago_311_signal_streetlight.csv",
                        parse_dates=["created_date", "closed_date"],
                        dtype={"sr_number": str, "parent_sr_number": str})
    frame["duplicate"] = frame["duplicate"].astype(str).str.lower() == "true"
    frame = frame.sort_values(["created_date", "sr_number"], kind="stable")
    test = frame["created_date"] >= SPLIT
    sweep = []
    for radius in (10, 30, 50, 100):
        for window in (24, 72, 168, 336):
            result = predict(frame, DedupConfig(radius, window))
            sweep.append({"radius_m": radius, "window_h": window,
                          "tune": score(result[~test]), "holdout": score(result[test])})
    default = DedupConfig()
    chosen = next(s for s in sweep if (s["radius_m"], s["window_h"])
                  == (default.radius_m, default.window_h))
    best = max(sweep, key=lambda s: s["tune"]["f1"])
    out = {"default": chosen, "best_on_tune": best, "sweep": sweep}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "dedup_validation.json").write_text(json.dumps(out, indent=2) + "\n",
                                                            encoding="utf-8", newline="\n")
    print(pd.DataFrame([{"radius_m": s["radius_m"], "window_h": s["window_h"], **{
        f"{p}_{k}": s[p][k] for p in ("tune", "holdout") for k in ("precision", "recall", "f1")}}
        for s in sweep]).to_string(index=False))
    print("default", chosen["holdout"])


if __name__ == "__main__":
    main()
