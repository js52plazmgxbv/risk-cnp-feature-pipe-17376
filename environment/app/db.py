# SPDX-License-Identifier: MIT
"""PostgreSQL 16 connection and schema helpers built on pure-Python pg8000."""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pg8000.dbapi

PIPELINE_LOCK_KEY = 41737601


def db_config() -> dict[str, Any]:
    """Read PostgreSQL connection settings from environment variables."""
    return {
        "host": os.environ.get("PGHOST", "db"),
        "port": int(os.environ.get("PGPORT", "5432")),
        "user": os.environ.get("PGUSER", "riskpipe"),
        "password": os.environ.get("PGPASSWORD", "riskpipe_offline_dev"),
        "database": os.environ.get("PGDATABASE", "risk_cnp_lab"),
    }


def open_connection() -> pg8000.dbapi.Connection:
    """Open a UTC-configured PostgreSQL 16 connection."""
    conn = pg8000.dbapi.connect(**db_config())
    conn.autocommit = False
    cur = conn.cursor()
    cur.execute("SET TIME ZONE 'UTC'")
    cur.close()
    conn.commit()
    return conn


@contextmanager
def db_transaction() -> Iterator[pg8000.dbapi.Connection]:
    """Context manager yielding a PostgreSQL connection with automatic commit/rollback."""
    conn = open_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def acquire_pipeline_lock(conn: pg8000.dbapi.Connection) -> None:
    """Acquire a transaction-scoped PostgreSQL advisory lock for concurrency safety."""
    cur = conn.cursor()
    cur.execute("SELECT pg_advisory_xact_lock(%s)", (PIPELINE_LOCK_KEY,))
    cur.close()


def resolve_schema_path() -> Path:
    """Locate environment/db/schema.sql relative to HARBOR_ENV_DIR or module location."""
    env_dir = os.environ.get("HARBOR_ENV_DIR")
    if env_dir:
        cand = Path(env_dir) / "db" / "schema.sql"
        if cand.is_file():
            return cand
    return Path(__file__).resolve().parents[1] / "db" / "schema.sql"


def _split_sql_statements(sql_text: str) -> list[str]:
    lines = [
        line for line in sql_text.splitlines() if not line.strip().startswith("--")
    ]
    cleaned = "\n".join(lines)
    return [stmt.strip() for stmt in cleaned.split(";") if stmt.strip()]


def apply_schema(conn: pg8000.dbapi.Connection, schema_path: Path | None = None) -> None:
    """Apply environment/db/schema.sql idempotently."""
    target = schema_path or resolve_schema_path()
    statements = _split_sql_statements(target.read_text(encoding="utf-8"))
    cur = conn.cursor()
    for stmt in statements:
        cur.execute(stmt)
    cur.close()


def truncate_all_tables(conn: pg8000.dbapi.Connection) -> None:
    """Clear all pipeline and raw staging tables for a clean deterministic run."""
    cur = conn.cursor()
    cur.execute(
        "TRUNCATE TABLE txn_fraud_labels, label_snapshots, txn_pit_features, "
        "pipeline_dlq, clean_transactions, pipeline_runs, raw_dispute_events, "
        "raw_cnp_events CASCADE"
    )
    cur.close()


def reset_derived_tables(conn: pg8000.dbapi.Connection) -> None:
    """Clear derived pipeline tables while preserving seeded raw_cnp_events/raw_dispute_events."""
    cur = conn.cursor()
    cur.execute(
        "TRUNCATE TABLE txn_fraud_labels, label_snapshots, txn_pit_features, "
        "pipeline_dlq, clean_transactions, pipeline_runs CASCADE"
    )
    cur.close()
