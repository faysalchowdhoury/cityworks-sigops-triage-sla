"""Append-only, SHA-256 hash-chained decision log (tamper-evident, not tamper-proof)."""
from __future__ import annotations

import hashlib
import json
import threading
from pathlib import Path

GENESIS = "0" * 64


def entry_hash(entry: dict) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":"))
                          .encode("utf-8")).hexdigest()


def verify_chain(entries: list[dict], expected_head: str | None = None) -> bool:
    """Detect edits, reordering and interior deletion.

    Removal of the newest entries is only detectable against an `expected_head`
    that was stored somewhere else.
    """
    previous = GENESIS
    for seq, entry in enumerate(entries):
        if entry.get("seq") != seq or entry.get("prev_hash") != previous \
                or entry.get("hash") != entry_hash(entry):
            return False
        previous = entry["hash"]
    return expected_head is None or previous == expected_head


class AuditLog:
    def __init__(self, path: Path | None = None):
        self.path = Path(path) if path else None
        self.entries: list[dict] = []
        self._lock = threading.Lock()
        if self.path and self.path.exists():
            self.entries = [json.loads(line) for line in
                            self.path.read_text(encoding="utf-8").splitlines() if line]
            if not verify_chain(self.entries):
                raise ValueError(f"audit chain broken: {self.path}")

    @property
    def head(self) -> str:
        return self.entries[-1]["hash"] if self.entries else GENESIS

    def append(self, record: dict) -> dict:
        with self._lock:
            entry = {**record, "seq": len(self.entries), "prev_hash": self.head}
            entry["hash"] = entry_hash(entry)
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8", newline="\n") as handle:
                    handle.write(json.dumps(entry, sort_keys=True) + "\n")
            self.entries.append(entry)
            return entry

    def save(self, path: Path) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
            handle.writelines(json.dumps(e, sort_keys=True) + "\n" for e in self.entries)
