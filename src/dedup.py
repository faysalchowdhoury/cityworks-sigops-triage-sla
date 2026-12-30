"""Incremental spatio-temporal deduplication.

A report joins an existing ticket when all of these hold:
  * same asset family (complaint type);
  * within `radius_m` of the ticket's first report, or the same named
    intersection when either side has no coordinates;
  * within `window_h` hours of the ticket's first report (no chaining);
  * the ticket was not already closed when the report arrived.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timedelta

CELL_DEG = 0.002  # about 170-220 m at these latitudes, so radii up to 150 m are safe


@dataclass(frozen=True)
class DedupConfig:
    radius_m: float = 30.0
    window_h: float = 72.0

    def __post_init__(self):
        if not 0 <= self.radius_m <= 150 or self.window_h < 0:
            raise ValueError("radius_m must be 0-150 and window_h non-negative")


@dataclass
class Cluster:
    ticket_id: str
    family: str
    opened: datetime
    lat: float | None
    lon: float | None
    place: str
    closed: datetime | None = None
    priority: str = "P3"
    rule_id: str = ""
    members: list[str] = field(default_factory=list)


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Equirectangular distance; accurate to well under 1 m at deduplication ranges."""
    x = math.radians(lon2 - lon1) * math.cos(math.radians((lat1 + lat2) / 2))
    y = math.radians(lat2 - lat1)
    return 6_371_000.0 * math.hypot(x, y)


class Deduplicator:
    def __init__(self, config: DedupConfig | None = None):
        self.config = config or DedupConfig()
        self._cells: dict[tuple, list[Cluster]] = defaultdict(list)
        self._places: dict[tuple, list[Cluster]] = defaultdict(list)

    def _open(self, cluster: Cluster, at: datetime) -> bool:
        age = at - cluster.opened
        return (timedelta(0) <= age <= timedelta(hours=self.config.window_h)
                and (cluster.closed is None or at <= cluster.closed))

    def match(self, family: str, at: datetime, lat, lon, place: str) -> Cluster | None:
        """Nearest eligible ticket, or None. Reports must arrive in time order."""
        best, best_d = None, float("inf")
        if lat is not None:
            row, col = int(lat // CELL_DEG), int(lon // CELL_DEG)
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    for c in self._cells.get((family, row + dr, col + dc), ()):
                        d = distance_m(lat, lon, c.lat, c.lon)
                        if d <= self.config.radius_m and d < best_d and self._open(c, at):
                            best, best_d = c, d
        if best is None and place:
            for c in reversed(self._places.get((family, place), [])):
                if (lat is None or c.lat is None) and self._open(c, at):
                    return c
        return best

    def add(self, cluster: Cluster) -> None:
        if cluster.lat is not None:
            key = (cluster.family, int(cluster.lat // CELL_DEG), int(cluster.lon // CELL_DEG))
            self._cells[key].append(cluster)
        if cluster.place:
            self._places[(cluster.family, cluster.place)].append(cluster)
