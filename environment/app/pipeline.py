# SPDX-License-Identifier: MIT
"""Pipeline orchestrator (M1 baseline delegates to legacy_backfill; refactor to stages/)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.clock import get_clock
from app.legacy_backfill import run_legacy_backfill
from app.stages.dispute_labels import DEFAULT_CUT_DAYS


def run_pipeline(
    conn: Any,
    *,
    cut_days: list[int] | None = None,
    as_of_ts: datetime | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Execute the CNP pipeline. Baseline runs the leaky legacy monolith."""
    _ = idempotency_key
    effective_as_of = as_of_ts or get_clock().now()
    effective_cuts = list(cut_days) if cut_days is not None else list(DEFAULT_CUT_DAYS)
    return run_legacy_backfill(
        conn,
        cut_days=effective_cuts,
        as_of_ts=effective_as_of,
    )
