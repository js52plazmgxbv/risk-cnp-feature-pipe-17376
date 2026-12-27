# SPDX-License-Identifier: MIT
"""Shared pytest fixtures for risk_cnp_feature_pipe_17376 decoupled grading tests."""

from __future__ import annotations

import http.client
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

_DEFAULT_ENV = (
    Path("/workspace/environment")
    if Path("/workspace/environment").is_dir()
    else Path(__file__).resolve().parents[1] / "environment"
)
ENV_DIR = Path(os.environ.get("HARBOR_ENV_DIR", str(_DEFAULT_ENV))).resolve()
if str(ENV_DIR) not in sys.path:
    sys.path.insert(0, str(ENV_DIR))

from app.db import (  # noqa: E402
    apply_schema,
    db_transaction,
    reset_derived_tables,
    truncate_all_tables,
)
from seed_cnp import DEFAULT_SEED, generate_dataset, load_dataset_into_db  # noqa: E402

_CACHED_DATASET: dict[str, Any] | None = None
_CACHE_FILE = Path("/tmp/ch17376_seed_417376_cache.json")


def get_cached_seed_dataset() -> dict[str, Any]:
    """Return cached seed=417376 dataset across pytest invocations for fast replay."""
    global _CACHED_DATASET
    if _CACHED_DATASET is not None:
        return _CACHED_DATASET
    if _CACHE_FILE.is_file():
        _CACHED_DATASET = json.loads(_CACHE_FILE.read_text(encoding="utf-8"))
        return _CACHED_DATASET
    _CACHED_DATASET = generate_dataset(DEFAULT_SEED)
    try:
        _CACHE_FILE.write_text(json.dumps(_CACHED_DATASET), encoding="utf-8")
    except OSError:
        pass
    return _CACHED_DATASET


@pytest.fixture()
def clean_db() -> Any:
    """Truncate all tables and return db_transaction context factory."""
    with db_transaction() as conn:
        apply_schema(conn)
        truncate_all_tables(conn)
    return db_transaction


@pytest.fixture()
def seeded_db() -> Any:
    """Ensure deterministic seed=417376 raw tables exist and reset all derived tables."""
    with db_transaction() as conn:
        apply_schema(conn)
        cur = conn.cursor()
        cur.execute(
            "SELECT COUNT(*) FROM raw_cnp_events WHERE ingested_batch_id = 'seed_417376'"
        )
        raw_cnt = int(cur.fetchone()[0])
        cur.execute(
            "SELECT COUNT(*) FROM raw_dispute_events WHERE dispute_event_id LIKE 'DSP-417376-%'"
        )
        seed_disp_cnt = int(cur.fetchone()[0])
        cur.execute("SELECT COUNT(*) FROM raw_dispute_events")
        total_disp_cnt = int(cur.fetchone()[0])
        cur.close()
        if raw_cnt == 4500 and seed_disp_cnt == 320 and total_disp_cnt == 320:
            reset_derived_tables(conn)
        else:
            load_dataset_into_db(conn, get_cached_seed_dataset(), reset=True)
    return db_transaction


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture()
def live_api_port() -> Iterator[int]:
    """Launch isolated uvicorn app.api:app subprocess bound to localhost ephemeral port."""
    port = _pick_free_port()
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ENV_DIR)
    env["HARBOR_ENV_DIR"] = str(ENV_DIR)
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "error",
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    ready = False
    deadline = time.monotonic() + 15.0
    while time.monotonic() < deadline:
        try:
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1.0)
            conn.request("GET", "/health")
            resp = conn.getresponse()
            resp.read()
            conn.close()
            if resp.status == 200:
                ready = True
                break
        except OSError:
            time.sleep(0.1)
    if not ready:
        proc.terminate()
        out, err = proc.communicate(timeout=5)
        raise RuntimeError(f"uvicorn failed to start: {out!r} {err!r}")
    try:
        yield port
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
