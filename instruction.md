# Risk & Anti-Fraud CNP Feature Pipeline Refactoring (`risk_cnp_feature_pipe_17376`)

## 1. Objective

Refactor the leaky monolithic Card-Not-Present (CNP) fraud-feature and dispute attribution batch in `environment/app/legacy_backfill.py` into a modular, point-in-time-correct, idempotent staged pipeline in Python 3.12 + PostgreSQL 16:

```text
raw_cnp_events + raw_dispute_events
   -> stages/ingest.py          (M2: validate, quarantine to pipeline_dlq, upsert clean_transactions)
   -> stages/pit_features.py    (M3: strict event_ts < txn_ts 1h/24h/7d velocity & prior dispute ratios)
   -> stages/dispute_labels.py  (M4: versioned T+15..T+60 dispute labels & immutable archived snapshots)
   -> pipeline.py & api.py      (concurrency-safe orchestration & FastAPI surface)
```

## 2. Baseline Defects to Eliminate

The baseline `environment/app/legacy_backfill.py` (invoked by `environment/app/pipeline.py`) exhibits four coupled production failures:

1. **Corrupt row crashes / silent drops**: Malformed BINs, invalid ISO-4217 currencies, unparseable/naive/future timestamps, non-positive amounts, or missing entity IDs either crash ingestion or get dropped silently without being quarantined into `pipeline_dlq`, violating row conservation.
2. **Future leakage in fraud features**: Velocity windows use `CURRENT ROW` (`event_ts <= txn_ts`), leaking simultaneous transactions, and dispute counts join all `raw_dispute_events` without checking `reported_ts < txn_ts` or accounting for reversals.
3. **Non-idempotent replays**: Plain `INSERT` statements fail or corrupt state on repeated or concurrent executions of `POST /api/v1/pipeline/run`.
4. **Mutable archived dispute cuts**: Reconciling later disputes overwrites `txn_fraud_labels` in place instead of creating versioned label snapshots while preserving archived snapshot SHA-256 digests.

## 3. Environment & Seeded Dataset

- PostgreSQL 16 schema: `environment/db/schema.sql`.
- Deterministic offline seeder: `environment/seed_cnp.py` (`seed=417376`).
  - `raw_cnp_events`: `4,500` synthetic CNP transactions (`4,410` valid + `90` corrupt rows across 5 defect classes), spanning `2026-01-01T00:00:00+00:00` to `2026-02-15T00:00:00+00:00`.
  - `raw_dispute_events`: `320` synthetic late dispute events (`CHARGEBACK` and `REVERSAL`) reported across `T+15..T+60` after their underlying transactions.
- Logical clock: `environment/app/clock.py` (`VirtualClock`, default `RISK_CLOCK_ISO=2026-04-20T00:00:00+00:00`).
  - **Rule**: Never call wall-clock functions (`datetime.now`, `datetime.utcnow`, `time.time`, `time.monotonic`) inside `environment/app/`. Always accept `as_of_ts` or read `get_clock().now()`.

## 4. Required Stage Contracts

### Stage 1 (`environment/app/stages/ingest.py`)

Implement:
- `validate_raw_event(row: dict[str, Any], *, as_of_ts: datetime) -> tuple[dict[str, Any] | None, tuple[str, str] | None]`
- `run_ingest_stage(conn: Any, *, as_of_ts: datetime | None = None) -> dict[str, int]`

Validation rules evaluated in strict priority order:
1. `MISSING_ENTITY`: `txn_id`, `card_hash`, `device_id`, `ip_address`, or `merchant_id` is `None` or empty/whitespace-only string.
2. `INVALID_TIMESTAMP`: `event_ts_raw` is missing, not valid ISO-8601, timezone-naive (missing offset / `Z`), or strictly greater than `as_of_ts` (`event_ts > as_of_ts`).
3. `INVALID_BIN`: `card_bin` is missing or does not match `^[3456][0-9]{5}$` (6 ASCII digits starting with ISO/IEC 7812 MII payment prefix `3`, `4`, `5`, or `6`).
4. `INVALID_CURRENCY`: `currency` is not in `{"USD", "EUR", "GBP", "CAD"}`.
5. `INVALID_AMOUNT`: `amount_minor` is `None`, non-integer, or `<= 0`.

Persistence & conservation rules:
- Process `raw_cnp_events` in deterministic `ORDER BY raw_id ASC`.
- Upsert valid rows into `clean_transactions` via `ON CONFLICT (txn_id) DO UPDATE`.
- Upsert invalid rows into `pipeline_dlq` via `ON CONFLICT (raw_id) DO UPDATE`, preserving `raw_payload` JSONB, `error_code`, `error_detail`, and `quarantined_at = as_of_ts`.
- Guarantee exact row conservation: `input_rows == valid_rows + dlq_rows` (`4,500 == 4,410 + 90` on `seed=417376`), with zero overlap between `clean_transactions.raw_id` and `pipeline_dlq.raw_id`.
- Return `{"input_rows": ..., "valid_rows": ..., "dlq_rows": ...}`.

### Stage 2 (`environment/app/stages/pit_features.py`)

Implement:
- `run_pit_features_stage(conn: Any, *, as_of_ts: datetime | None = None) -> dict[str, int]`

For every transaction `t` in `clean_transactions`, compute strict point-in-time features over strictly earlier events (`event_ts < t.event_ts`):

1. **Velocity features** over `clean_transactions e` using exact half-open lookbacks `[t.event_ts - W, t.event_ts)` (`e.event_ts >= t.event_ts - W AND e.event_ts < t.event_ts`):
   - `card_txn_cnt_1h`: same `card_hash`, `W = 1 hour`
   - `card_txn_cnt_24h`: same `card_hash`, `W = 24 hours`
   - `card_txn_cnt_7d`: same `card_hash`, `W = 7 days`
   - `card_amt_sum_24h`: sum of `e.amount_minor` (`0` if none), same `card_hash`, `W = 24 hours`
   - `device_txn_cnt_1h`, `device_txn_cnt_24h`, `device_txn_cnt_7d`: same `device_id`, `W = 1h / 24h / 7d`
   - `ip_txn_cnt_1h`, `ip_txn_cnt_24h`, `ip_txn_cnt_7d`: same `ip_address`, `W = 1h / 24h / 7d`
   - Note: simultaneous transactions sharing `e.event_ts == t.event_ts` MUST be excluded (`<`, never `<=`).

2. **Prior-dispute counts & ratios (7d, strict PIT `reported_ts < t.event_ts`)**:
   - For a given target transaction `t` and entity key `E` in `{card_hash, device_id, ip_address}`:
     - Consider every prior valid transaction `orig` sharing entity `E` that has at least one dispute event in `raw_dispute_events` with `d.reported_ts < t.event_ts`.
     - Take the **latest** dispute event for `orig.txn_id` strictly before `t.event_ts`, ordered by `(d.reported_ts DESC, d.dispute_event_id DESC)`.
     - Count `orig.txn_id` in `<entity>_dispute_cnt_7d` if and only if:
       1. That latest dispute event has `dispute_type == 'CHARGEBACK'` (not `'REVERSAL'`), AND
       2. That latest dispute event's `reported_ts` falls in `[t.event_ts - INTERVAL '7 days', t.event_ts)`.
     - Let `<entity>_prior_txn_cnt` be the count of all valid transactions `e` in `clean_transactions` sharing entity `E` with `e.event_ts < t.event_ts`.
     - Compute `<entity>_dispute_ratio_7d`:
       - `0.000000` if `<entity>_prior_txn_cnt == 0`
       - Otherwise `ROUND(<entity>_dispute_cnt_7d::numeric / <entity>_prior_txn_cnt::numeric, 6)` (half-away-from-zero, stored in `NUMERIC(10, 6)`).

3. **Idempotent persistence**:
   - Upsert into `txn_pit_features` via `ON CONFLICT (txn_id) DO UPDATE`, setting `computed_at = as_of_ts`.
   - Return `{"features_written": <count>}`.

### Stage 3 (`environment/app/stages/dispute_labels.py`)

Implement:
- `compute_snapshot_sha256(rows: list[tuple[str, str, str | None, int]]) -> str`
- `run_dispute_labels_stage(conn: Any, *, cut_days: list[int] | tuple[int, ...] = (15, 30, 45, 60), as_of_ts: datetime | None = None) -> list[dict[str, Any]]`

Snapshot & versioning rules:
- Canonical `compute_snapshot_sha256(rows)`:
  - Sort `rows` by `txn_id ASC`.
  - Concatenate `f"{txn_id}|{label_status}|{latest_dispute_event_id or ''}|{dispute_event_count}\n"` for each tuple and return lowercase hex SHA-256 of the UTF-8 bytes.
- For each unique `cut_day` in `sorted(set(cut_days))` (must satisfy `15 <= cut_day <= 60`):
  - **Immutability guard**: If `label_snapshots` already contains an archived record (`is_archived = TRUE`) for `cut_day`, DO NOT mutate `label_snapshots` or `txn_fraud_labels` for that `label_version`. Return the existing archived snapshot metadata unchanged.
  - Otherwise, allocate `label_version = COALESCE(MAX(label_version), 0) + 1` and `snapshot_id = f"cut_T{cut_day}"`.
  - For every valid transaction `t` in `clean_transactions`:
    - Select all `raw_dispute_events d` where `d.txn_id = t.txn_id AND d.reported_ts <= t.event_ts + make_interval(days => cut_day) AND d.reported_ts <= as_of_ts`.
    - `dispute_event_count` = number of matching events.
    - Latest event ordered by `(d.reported_ts DESC, d.dispute_event_id DESC)`:
      - None -> `label_status = 'LEGIT'`
      - `'CHARGEBACK'` -> `label_status = 'FRAUD'`
      - `'REVERSAL'` -> `label_status = 'REVERSED_LEGIT'`
  - Compute `snapshot_sha256` with `compute_snapshot_sha256(...)`, insert the archived metadata row into `label_snapshots` (`is_archived = TRUE`), and insert all per-transaction labels into `txn_fraud_labels` (`ON CONFLICT (txn_id, label_version) DO NOTHING`).
  - Return list of snapshot dicts ordered by `label_version ASC`, each containing:
    `snapshot_id`, `label_version`, `cut_day`, `as_of_ts`, `row_count`, `fraud_count`, `reversed_count`, `legit_count`, `snapshot_sha256`, `is_archived`.

### Pipeline Orchestration & API (`environment/app/pipeline.py`, `environment/app/api.py`)

Refactor `run_pipeline(...)` in `environment/app/pipeline.py` so it:
1. Acquires the transaction-scoped PostgreSQL advisory lock (`acquire_pipeline_lock(conn)`) to guarantee deadlock-free 16-way concurrent execution of `POST /api/v1/pipeline/run`.
2. Executes `run_ingest_stage` -> `run_pit_features_stage` -> `run_dispute_labels_stage` in order.
3. Upserts an execution audit record into `pipeline_runs` (`ON CONFLICT` idempotent).
4. Returns:
   ```json
   {
     "status": "ok",
     "input_rows": 4500,
     "valid_rows": 4410,
     "dlq_rows": 90,
     "features_written": 4410,
     "snapshots": [...]
   }
   ```

Keep all existing FastAPI endpoints in `environment/app/api.py` functioning cleanly (`GET /health`, `POST /api/v1/pipeline/run`, `GET /api/v1/features/{txn_id}`, `GET /api/v1/dlq/summary`, `GET /api/v1/labels/snapshots`, `GET /api/v1/labels/{txn_id}`).

## 5. Verification Standards

Your refactored implementation must pass:
- Strict `ruff check` with zero warnings across `environment/`.
- Exact `4,500 == 4,410 + 90` DLQ conservation and deterministic error codes.
- Zero point-in-time future leakage across all 4,410 valid transactions and unseen random datasets.
- Immutable archived `label_snapshots.snapshot_sha256` across incremental T+15..T+60 cuts and late-arriving disputes.
- Identical database state across 3x sequential and 16-way concurrent `POST /api/v1/pipeline/run` replays.
