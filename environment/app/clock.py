# SPDX-License-Identifier: MIT
"""Deterministic monotonic virtual clock immune to host wall-clock spoofing."""

from __future__ import annotations

import os
from datetime import UTC, datetime, timedelta

DEFAULT_CLOCK_ISO = "2026-04-20T00:00:00+00:00"


def parse_utc_iso(iso_str: str) -> datetime:
    """Parse an ISO-8601 timestamp string and require explicit timezone awareness."""
    cleaned = iso_str.strip()
    if not cleaned:
        raise ValueError("empty timestamp string")
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"
    dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError(f"timezone-naive timestamp not permitted: {iso_str!r}")
    return dt.astimezone(UTC)


class VirtualClock:
    """Monotonic logical clock used across all pipeline stages and tests."""

    def __init__(self, initial_iso: str | None = None) -> None:
        raw = initial_iso or os.environ.get("RISK_CLOCK_ISO", DEFAULT_CLOCK_ISO)
        self._current: datetime = parse_utc_iso(raw)

    def now(self) -> datetime:
        """Return the current logical UTC timestamp."""
        return self._current

    def now_iso(self) -> str:
        """Return the current logical UTC timestamp as ISO-8601 string."""
        return self._current.isoformat()

    def set(self, new_iso: str) -> datetime:
        """Advance the logical clock forward; rejects backward rewinds."""
        target = parse_utc_iso(new_iso)
        if target < self._current:
            raise ValueError(
                f"VirtualClock rewind rejected: {target.isoformat()} < {self._current.isoformat()}"
            )
        self._current = target
        return self._current

    def advance(self, **delta_kwargs: float) -> datetime:
        """Advance the logical clock by a non-negative timedelta."""
        delta = timedelta(**delta_kwargs)
        if delta.total_seconds() < 0:
            raise ValueError("VirtualClock advance cannot be negative")
        self._current = self._current + delta
        return self._current


_GLOBAL_CLOCK = VirtualClock()


def get_clock() -> VirtualClock:
    """Return the process-wide logical clock."""
    return _GLOBAL_CLOCK
