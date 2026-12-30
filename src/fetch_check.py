"""Refuse to compute anything from data that no longer matches the manifest."""
from __future__ import annotations

import hashlib

from .triage_engine import ROOT, manifest


def require_verified_snapshot() -> dict:
    datasets = manifest()["datasets"]
    for entry in datasets.values():
        actual = hashlib.sha256((ROOT / entry["file"]).read_bytes()).hexdigest()
        if actual != entry["sha256"]:
            raise SystemExit(f"SHA-256 mismatch for {entry['file']}; re-run the fetch script")
    return datasets
