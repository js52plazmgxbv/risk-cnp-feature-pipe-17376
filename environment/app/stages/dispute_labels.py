# SPDX-License-Identifier: MIT
"""Stage 3 (M4): Versioned T+15..T+60 dispute label attribution & immutable snapshot cuts."""

from __future__ import annotations

from datetime import datetime
from typing import Any

DEFAULT_CUT_DAYS: tuple[int, ...] = (15, 30, 45, 60)


def compute_snapshot_sha256(rows: list[tuple[str, str, str | None, int]]) -> str:
    """Compute canonical SHA-256 over sorted (txn_id, label_status, latest_dispute_id, cnt)."""
    raise NotImplementedError("M4 stage dispute_labels.compute_snapshot_sha256 not yet implemented")


def run_dispute_labels_stage(
    conn: Any,
    *,
    cut_days: list[int] | tuple[int, ...] = DEFAULT_CUT_DAYS,
    as_of_ts: datetime | None = None,
) -> list[dict[str, Any]]:
    """Materialize versioned dispute label snapshots while keeping archived cuts immutable."""
    raise NotImplementedError(
        "M4 stage dispute_labels.run_dispute_labels_stage not yet implemented"
    )
