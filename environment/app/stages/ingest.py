# SPDX-License-Identifier: MIT
"""Stage 1 (M2): Raw CNP ingestion, validation, and DLQ quarantine."""

from __future__ import annotations

from datetime import datetime
from typing import Any

VALID_CURRENCIES: frozenset[str] = frozenset({"USD", "EUR", "GBP", "CAD"})


def validate_raw_event(
    row: dict[str, Any],
    *,
    as_of_ts: datetime,
) -> tuple[dict[str, Any] | None, tuple[str, str] | None]:
    """Validate a raw CNP event dict against schema and virtual clock rules.

    Returns (clean_record, None) when valid, or (None, (error_code, error_detail))
    when corrupt and eligible for quarantine in pipeline_dlq.
    """
    raise NotImplementedError("M2 stage ingest.validate_raw_event not yet implemented")


def run_ingest_stage(
    conn: Any,
    *,
    as_of_ts: datetime | None = None,
) -> dict[str, int]:
    """Validate all raw_cnp_events and idempotently upsert clean_transactions & pipeline_dlq.

    Must enforce exact row conservation: input_rows == valid_rows + dlq_rows.
    """
    raise NotImplementedError("M2 stage ingest.run_ingest_stage not yet implemented")
