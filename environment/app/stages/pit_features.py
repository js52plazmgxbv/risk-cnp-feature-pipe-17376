# SPDX-License-Identifier: MIT
"""Stage 2 (M3): Strict point-in-time (event_ts < txn_ts) CNP feature computation."""

from __future__ import annotations

from datetime import datetime
from typing import Any


def run_pit_features_stage(
    conn: Any,
    *,
    as_of_ts: datetime | None = None,
) -> dict[str, int]:
    """Compute 1h/24h/7d card/device/IP velocity and prior-dispute ratios strictly for < txn_ts.

    Must upsert idempotently into txn_pit_features via ON CONFLICT (txn_id) DO UPDATE.
    """
    raise NotImplementedError("M3 stage pit_features.run_pit_features_stage not yet implemented")
