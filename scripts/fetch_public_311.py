"""Fetch the public 311 subsets and record their provenance in data/MANIFEST.json.

Only the columns listed below are requested. House-number addresses, free-text
resolution notes and every requester field are never downloaded.

    python scripts/fetch_public_311.py            # verify the cached snapshot
    python scripts/fetch_public_311.py --force    # download a new snapshot
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "data" / "MANIFEST.json"
START, END = "2026-07-01T00:00:00", "2026-09-30T23:59:59"
PAGE = 50_000

DATASETS = {
    "nyc": {
        "name": "NYC 311 Service Requests (erm2-nwe9)",
        "url": "https://data.cityofnewyork.us/resource/erm2-nwe9.csv",
        "file": "data/raw/nyc_311_signal_streetlight.csv",
        "key": "unique_key",
        "columns": ["unique_key", "created_date", "closed_date", "status", "complaint_type",
                    "descriptor", "descriptor_2", "borough", "intersection_street_1",
                    "intersection_street_2", "latitude", "longitude", "open_data_channel_type"],
        "where": "complaint_type in('Traffic Signal Condition','Street Light Condition')",
    },
    "chicago": {
        "name": "Chicago 311 Service Requests (v6vf-nfxy)",
        "url": "https://data.cityofchicago.org/resource/v6vf-nfxy.csv",
        "file": "data/raw/chicago_311_signal_streetlight.csv",
        "key": "sr_number",
        "columns": ["sr_number", "created_date", "closed_date", "status", "sr_type",
                    "duplicate", "parent_sr_number", "latitude", "longitude"],
        "where": ("sr_type in('Traffic Signal Out Complaint','Street Light Out Complaint',"
                  "'Alley Light Out Complaint','Viaduct Light Out Complaint',"
                  "'Street Light Pole Damage Complaint','Street Light Pole Door Missing Complaint')"),
    },
}


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def query_url(spec: dict, offset: int) -> str:
    params = {
        "$select": ",".join(spec["columns"]),
        "$where": f"{spec['where']} AND created_date between '{START}' and '{END}'",
        "$order": spec["key"],
        "$limit": PAGE,
        "$offset": offset,
    }
    return f"{spec['url']}?{urllib.parse.urlencode(params)}"


def download(spec: dict) -> list[list[str]]:
    rows: list[list[str]] = []
    offset = 0
    while True:
        request = urllib.request.Request(query_url(spec, offset),
                                         headers={"User-Agent": "sigops-triage-fetch"})
        with urllib.request.urlopen(request, timeout=180) as response:
            page = list(csv.reader(io.StringIO(response.read().decode("utf-8"))))
        header, body = page[0], page[1:]
        if not rows:
            rows.append(header)
        rows.extend(body)
        if len(body) < PAGE:
            return rows
        offset += PAGE


def verify(manifest: dict) -> list[str]:
    """Return the keys of datasets whose cached file is missing or altered."""
    bad = []
    for key, entry in manifest["datasets"].items():
        path = ROOT / entry["file"]
        if not path.exists() or sha256_file(path) != entry["sha256"]:
            bad.append(key)
    return bad


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true", help="download a new snapshot")
    args = parser.parse_args()

    if MANIFEST.exists() and not args.force:
        bad = verify(json.loads(MANIFEST.read_text(encoding="utf-8")))
        print(f"SHA-256 MISMATCH: {bad}" if bad else "Cached snapshot matches data/MANIFEST.json")
        return 1 if bad else 0

    manifest = {"created_window": [START, END], "datasets": {}}
    for key, spec in DATASETS.items():
        rows = download(spec)
        path = ROOT / spec["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", newline="", encoding="utf-8") as handle:
            csv.writer(handle, lineterminator="\n").writerows(rows)
        manifest["datasets"][key] = {
            "name": spec["name"],
            "source_url": query_url(spec, 0),
            "downloaded_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "file": spec["file"],
            "row_count": len(rows) - 1,
            "columns": rows[0],
            "sha256": sha256_file(path),
        }
        print(f"{key}: {len(rows) - 1:,} rows")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
