"""Bronze Parquet snapshot archiver and atomic daily DuckDB/PyArrow compaction."""

from __future__ import annotations

import fcntl
import json
import os
import threading
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from dealtruth.db.repository import _ensure_utc
from dealtruth.platform.contracts import _FORBIDDEN_METADATA_KEYS, CrawlSnapshotContract
from dealtruth.vn_sale_calendar import to_vn_time

_STALE_PART_TMP_AGE_SEC = 600.0

_BRONZE_ARROW_SCHEMA = pa.schema(
    [
        ("schema_version", pa.string()),
        ("event_id", pa.string()),
        ("observed_at", pa.timestamp("us", tz="UTC")),
        ("platform", pa.string()),
        ("platform_item_id", pa.string()),
        ("platform_sku_id", pa.string()),
        ("title", pa.string()),
        ("url", pa.string()),
        ("selling_price_vnd", pa.int64()),
        ("original_price_vnd", pa.int64()),
        ("pack_quantity", pa.float64()),
        ("unit_label", pa.string()),
        ("public_vouchers_json", pa.string()),
        ("conditional_offers_json", pa.string()),
        ("gifts_json", pa.string()),
        ("stock_status", pa.string()),
        ("source_type", pa.string()),
        ("source_confidence", pa.float64()),
        ("extractor_version", pa.string()),
        ("client_fingerprint_hash", pa.string()),
        ("raw_metadata_json", pa.string()),
    ]
)

BRONZE_SNAPSHOT_COLUMNS: tuple[str, ...] = tuple(_BRONZE_ARROW_SCHEMA.names)


def _sanitize_metadata(raw: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive PII/cookie keys defensively before Parquet serialization."""
    clean: dict[str, Any] = {}
    for key, val in raw.items():
        if str(key).strip().lower() in _FORBIDDEN_METADATA_KEYS:
            continue
        if isinstance(val, dict):
            clean[key] = _sanitize_metadata(val)
        elif isinstance(val, list):
            clean[key] = [
                _sanitize_metadata(item) if isinstance(item, dict) else item
                for item in val
            ]
        else:
            clean[key] = val
    return clean


def _contract_to_row(contract: CrawlSnapshotContract) -> dict[str, Any]:
    obs_utc = _ensure_utc(contract.observed_at)
    return {
        "schema_version": contract.schema_version,
        "event_id": contract.event_id,
        "observed_at": obs_utc,
        "platform": contract.platform.value,
        "platform_item_id": contract.platform_item_id,
        "platform_sku_id": contract.platform_sku_id,
        "title": contract.title,
        "url": contract.url,
        "selling_price_vnd": int(contract.selling_price_vnd),
        "original_price_vnd": int(contract.original_price_vnd),
        "pack_quantity": float(contract.pack_quantity),
        "unit_label": contract.unit_label,
        "public_vouchers_json": json.dumps(
            [v.model_dump(mode="json") for v in contract.public_vouchers],
            ensure_ascii=False,
        ),
        "conditional_offers_json": json.dumps(
            [c.model_dump(mode="json") for c in contract.conditional_offers],
            ensure_ascii=False,
        ),
        "gifts_json": json.dumps(list(contract.gifts), ensure_ascii=False),
        "stock_status": contract.stock_status,
        "source_type": contract.source_type.value,
        "source_confidence": float(contract.source_confidence),
        "extractor_version": contract.extractor_version,
        "client_fingerprint_hash": contract.client_fingerprint_hash,
        "raw_metadata_json": json.dumps(
            _sanitize_metadata(contract.raw_metadata),
            ensure_ascii=False,
        ),
    }


def _read_valid_parquet_meta(path: Path) -> tuple[bool, int]:
    """Return (is_valid_with_rows, num_rows) by reading the Parquet footer via PyArrow."""
    if not path.is_file():
        return False, 0
    try:
        pf = pq.ParquetFile(path)
        if pf.metadata is None:
            return False, 0
        num_rows = int(pf.metadata.num_rows)
        return num_rows > 0, num_rows
    except (OSError, pa.ArrowInvalid, pa.ArrowException, ValueError):
        return False, 0


def _validate_partition_platform(platform: str) -> str:
    clean_platform = platform.strip()
    if not clean_platform or "/" in clean_platform or "\\" in clean_platform or ".." in clean_platform:
        raise ValueError(f"Invalid platform partition key: '{platform}'")
    return clean_platform


@contextmanager
def _partition_compaction_lock(part_dir: Path) -> Iterator[None]:
    """Serialize compaction on a single platform/dt directory across threads and processes."""
    lock_path = part_dir / ".compact.lock"
    with open(lock_path, "a+", encoding="utf-8") as lock_fh:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)


def _is_stale_part_tmp(path: Path, now_epoch: float | None = None) -> bool:
    ref_epoch = time.time() if now_epoch is None else now_epoch
    try:
        return (ref_epoch - path.stat().st_mtime) > _STALE_PART_TMP_AGE_SEC
    except FileNotFoundError:
        return False


def _cleanup_orphan_temps(part_dir: Path) -> None:
    """Remove crashed compaction temps and stale part temps without disturbing active part writers."""
    now_epoch = time.time()
    for tmp_file in part_dir.glob("compacted-*.tmp"):
        tmp_file.unlink(missing_ok=True)
    for tmp_file in part_dir.glob("part-*.tmp"):
        if _is_stale_part_tmp(tmp_file, now_epoch=now_epoch):
            tmp_file.unlink(missing_ok=True)


def _has_pending_compaction(dt_dir: Path) -> bool:
    now_epoch = time.time()
    return (
        any(dt_dir.glob("part-*.parquet"))
        or any(dt_dir.glob("compacted-*.tmp"))
        or any(_is_stale_part_tmp(p, now_epoch=now_epoch) for p in dt_dir.glob("part-*.tmp"))
    )


class BronzeSnapshotArchiver:
    """Buffered ZSTD Parquet writer with atomic VN-date partition compaction."""

    def __init__(
        self,
        lake_root: Path | str,
        *,
        flush_rows: int = 500,
        flush_interval_sec: int = 300,
    ) -> None:
        self.lake_root = Path(lake_root)
        self.snapshots_root = self.lake_root / "bronze" / "snapshots"
        self.flush_rows = max(1, int(flush_rows))
        self.flush_interval_sec = max(1, int(flush_interval_sec))
        self._buffers: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._total_buffered = 0
        self._last_flush_monotonic = time.monotonic()
        self._lock = threading.Lock()

    def append(self, contract: CrawlSnapshotContract) -> None:
        """Buffer a validated contract partitioned by VN business date (observed_at stays UTC)."""
        plat = contract.platform.value
        dt_iso = to_vn_time(contract.observed_at).date().isoformat()
        row = _contract_to_row(contract)

        with self._lock:
            self._buffers.setdefault((plat, dt_iso), []).append(row)
            self._total_buffered += 1
            should_flush = (
                self._total_buffered >= self.flush_rows
                or (time.monotonic() - self._last_flush_monotonic) >= self.flush_interval_sec
            )
            if should_flush:
                self._flush_locked()

    def flush(self, *, force: bool = False) -> list[Path]:
        """Flush buffered rows to ZSTD Parquet part files atomically when triggered or forced."""
        with self._lock:
            if self._total_buffered == 0:
                return []
            if (
                not force
                and self._total_buffered < self.flush_rows
                and (time.monotonic() - self._last_flush_monotonic) < self.flush_interval_sec
            ):
                return []
            return self._flush_locked()

    def _flush_locked(self) -> list[Path]:
        if self._total_buffered == 0:
            return []

        written: list[Path] = []
        utc_ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        for key in sorted(self._buffers):
            plat, dt_iso = key
            rows = self._buffers.get(key) or []
            if not rows:
                self._buffers.pop(key, None)
                continue
            part_dir = self.snapshots_root / f"platform={plat}" / f"dt={dt_iso}"
            part_dir.mkdir(parents=True, exist_ok=True)
            final_name = f"part-{utc_ts}-{uuid.uuid4().hex[:8]}.parquet"
            final_path = part_dir / final_name
            tmp_path = part_dir / f"{final_name}.tmp"
            try:
                table = pa.Table.from_pylist(rows, schema=_BRONZE_ARROW_SCHEMA)
                pq.write_table(table, tmp_path, compression="zstd", compression_level=3)
                os.replace(tmp_path, final_path)
            except Exception:
                tmp_path.unlink(missing_ok=True)
                raise
            self._buffers.pop(key, None)
            self._total_buffered = max(0, self._total_buffered - len(rows))
            written.append(final_path)

        self._last_flush_monotonic = time.monotonic()
        return written

    def compact_partition_date(self, platform: str, dt_iso: str) -> dict[str, int]:
        """Atomically compact and deduplicate one platform/dt partition via DuckDB + PyArrow."""
        clean_platform = _validate_partition_platform(platform)
        clean_dt = date.fromisoformat(dt_iso).isoformat()

        part_dir = self.snapshots_root / f"platform={clean_platform}" / f"dt={clean_dt}"
        if not part_dir.exists():
            return {"rows_in": 0, "rows_out": 0, "parts_removed": 0}

        with _partition_compaction_lock(part_dir):
            # 1) Clean orphaned compaction temps and stale part temps safely under partition lock
            _cleanup_orphan_temps(part_dir)

            compacted_path = part_dir / f"compacted-{clean_dt}.parquet"
            part_files = sorted(part_dir.glob("part-*.parquet"))
            compacted_ok, compacted_rows = _read_valid_parquet_meta(compacted_path)

            # 2) Handle idempotent rerun & crash-after-swap without losing late-arriving parts
            if compacted_ok:
                if not part_files:
                    return {"rows_in": compacted_rows, "rows_out": compacted_rows, "parts_removed": 0}
                compacted_ids = set(
                    pq.read_table(compacted_path, columns=["event_id"]).column("event_id").to_pylist()
                )
                part_ids: set[str] = set()
                for p_file in part_files:
                    part_ids.update(
                        pq.read_table(p_file, columns=["event_id"]).column("event_id").to_pylist()
                    )
                if part_ids.issubset(compacted_ids):
                    for p_file in part_files:
                        p_file.unlink(missing_ok=True)
                    return {
                        "rows_in": compacted_rows,
                        "rows_out": compacted_rows,
                        "parts_removed": len(part_files),
                    }
                source_files = [compacted_path, *part_files]
            else:
                if not part_files:
                    return {"rows_in": 0, "rows_out": 0, "parts_removed": 0}
                source_files = part_files

            rows_in = 0
            for src in source_files:
                _, cnt = _read_valid_parquet_meta(src)
                rows_in += cnt

            # 3) DuckDB explicit column projection + event_id deduplication into unique temp file
            tmp_out = part_dir / f"compacted-{clean_dt}.{uuid.uuid4().hex[:8]}.parquet.tmp"
            cols_sql = ", ".join(BRONZE_SNAPSHOT_COLUMNS)
            out_escaped = str(tmp_out).replace("'", "''")
            con = duckdb.connect(":memory:")
            try:
                con.execute("SET memory_limit='256MB';")
                con.execute("SET threads=2;")
                con.execute(
                    f"""
                    COPY (
                        SELECT {cols_sql}
                        FROM read_parquet(?, hive_partitioning=false)
                        QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY observed_at ASC) = 1
                        ORDER BY platform_item_id, platform_sku_id, observed_at
                    ) TO '{out_escaped}' (FORMAT PARQUET, COMPRESSION ZSTD, COMPRESSION_LEVEL 3)
                    """,
                    [[str(p) for p in source_files]],
                )
            except Exception:
                tmp_out.unlink(missing_ok=True)
                raise
            finally:
                con.close()

            # 4) Verify footer and row count before atomic swap
            out_ok, rows_out = _read_valid_parquet_meta(tmp_out)
            if not out_ok or rows_out <= 0:
                tmp_out.unlink(missing_ok=True)
                raise RuntimeError(
                    f"Compacted Parquet verification failed for platform={clean_platform}, dt={clean_dt}"
                )

            # 5) Atomic replace, then delete merged part files
            os.replace(tmp_out, compacted_path)
            parts_removed = 0
            for p_file in part_files:
                p_file.unlink(missing_ok=True)
                parts_removed += 1

            return {
                "rows_in": rows_in,
                "rows_out": rows_out,
                "parts_removed": parts_removed,
            }

    def compact_pending_dates(
        self,
        before_dt_iso: str,
        *,
        platform: str | None = None,
    ) -> list[dict[str, int]]:
        """Compact all closed VN-date partitions strictly earlier than before_dt_iso."""
        cutoff = date.fromisoformat(before_dt_iso)
        target_plat = _validate_partition_platform(platform) if platform is not None else None
        if not self.snapshots_root.exists():
            return []

        if target_plat is not None:
            plat_dirs = [self.snapshots_root / f"platform={target_plat}"]
        else:
            plat_dirs = sorted(self.snapshots_root.glob("platform=*"))

        summaries: list[dict[str, int]] = []
        for plat_dir in plat_dirs:
            if not plat_dir.is_dir():
                continue
            plat = plat_dir.name.removeprefix("platform=")
            for dt_dir in sorted(plat_dir.glob("dt=*")):
                if not dt_dir.is_dir():
                    continue
                dt_str = dt_dir.name.removeprefix("dt=")
                try:
                    part_date = date.fromisoformat(dt_str)
                except ValueError:
                    continue
                if part_date >= cutoff:
                    continue
                if _has_pending_compaction(dt_dir):
                    summaries.append(self.compact_partition_date(plat, dt_str))
        return summaries
