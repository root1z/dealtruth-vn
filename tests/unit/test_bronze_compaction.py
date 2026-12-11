"""Unit tests for Bronze Parquet snapshot archiver and atomic daily compaction."""

from datetime import UTC, datetime
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from dealtruth.engine.models import Platform, SourceType
from dealtruth.platform import bronze_archiver as archiver_mod
from dealtruth.platform.bronze_archiver import BRONZE_SNAPSHOT_COLUMNS, BronzeSnapshotArchiver
from dealtruth.platform.contracts import CrawlSnapshotContract, compute_event_id


def _make_contract(
    *,
    platform: Platform = Platform.TIKI,
    item_id: str = "101",
    sku_id: str = "s1",
    observed_at: datetime,
    selling_price_vnd: int = 5_990_000,
    original_price_vnd: int = 7_990_000,
    url: str = "https://tiki.vn/p101.html",
) -> CrawlSnapshotContract:
    return CrawlSnapshotContract(
        schema_version="1.0",
        event_id=compute_event_id(platform, item_id, sku_id, observed_at, SourceType.WORKER_API),
        observed_at=observed_at,
        platform=platform,
        platform_item_id=item_id,
        platform_sku_id=sku_id,
        title="Sony WH-1000XM5",
        url=url,
        selling_price_vnd=selling_price_vnd,
        original_price_vnd=original_price_vnd,
        pack_quantity=1.0,
        unit_label="sản phẩm",
        source_type=SourceType.WORKER_API,
        source_confidence=1.0,
        extractor_version="v1",
    )


def test_compaction_recovers_from_crash_tmp_and_preserves_parts_until_swap(tmp_path: Path) -> None:
    obs1 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)  # to_vn_time -> 2026-12-10
    obs2 = datetime(2026, 12, 10, 11, 0, tzinfo=UTC)
    c1 = _make_contract(observed_at=obs1, selling_price_vnd=5_990_000)
    c2 = _make_contract(observed_at=obs2, selling_price_vnd=5_890_000)

    archiver = BronzeSnapshotArchiver(tmp_path, flush_rows=2)
    archiver.append(c1)
    archiver.append(c2)  # auto-flush part 1
    archiver.append(c1)  # duplicate event_id in part 2
    archiver.flush(force=True)

    part_dir = tmp_path / "bronze" / "snapshots" / "platform=tiki" / "dt=2026-12-10"
    assert len(list(part_dir.glob("part-*.parquet"))) == 2

    # Simulate crashed previous run leaving corrupt .tmp file
    (part_dir / "compacted-2026-12-10.parquet.tmp").write_bytes(b"CORRUPT_PARTIAL")
    res = archiver.compact_partition_date("tiki", "2026-12-10")
    assert res["rows_in"] == 3 and res["rows_out"] == 2 and res["parts_removed"] == 2
    assert list(part_dir.glob("*.tmp")) == []
    assert list(part_dir.glob("part-*.parquet")) == []

    compacted = part_dir / "compacted-2026-12-10.parquet"
    table = pq.read_table(compacted)
    assert table.num_rows == 2
    assert tuple(table.column_names) == BRONZE_SNAPSHOT_COLUMNS

    # Idempotent rerun
    rerun = archiver.compact_partition_date("tiki", "2026-12-10")
    assert rerun["rows_out"] == 2 and rerun["parts_removed"] == 0


def test_bronze_vn_partition_date_with_utc_timestamp_and_crash_after_swap(tmp_path: Path) -> None:
    # 2026-12-10 18:30 UTC == 2026-12-11 01:30 Asia/Ho_Chi_Minh -> partition dt=2026-12-11
    late_utc = datetime(2026, 12, 10, 18, 30, tzinfo=UTC)
    c_late = _make_contract(item_id="202", sku_id="s2", observed_at=late_utc, url="https://tiki.vn/p202.html")

    # 2026-12-09 10:00 UTC -> partition dt=2026-12-09
    old_utc = datetime(2026, 12, 9, 10, 0, tzinfo=UTC)
    c_old = _make_contract(item_id="201", sku_id="s1", observed_at=old_utc, url="https://tiki.vn/p201.html")

    archiver = BronzeSnapshotArchiver(tmp_path, flush_rows=100, flush_interval_sec=300)
    archiver.append(c_late)
    archiver.append(c_old)
    # Non-forced flush before threshold & interval must remain buffered
    assert archiver.flush(force=False) == []

    flushed = archiver.flush(force=True)
    assert len(flushed) == 2

    part_2026_12_11 = tmp_path / "bronze" / "snapshots" / "platform=tiki" / "dt=2026-12-11"
    part_2026_12_09 = tmp_path / "bronze" / "snapshots" / "platform=tiki" / "dt=2026-12-09"
    assert len(list(part_2026_12_11.glob("part-*.parquet"))) == 1
    assert len(list(part_2026_12_09.glob("part-*.parquet"))) == 1

    # Verify Parquet column observed_at remains UTC TIMESTAMPTZ
    part_file = next(part_2026_12_11.glob("part-*.parquet"))
    tbl = pq.read_table(part_file)
    obs_field = tbl.schema.field("observed_at")
    assert pa.types.is_timestamp(obs_field.type) and obs_field.type.tz == "UTC"
    assert tbl.column("observed_at")[0].as_py().astimezone(UTC) == late_utc

    # Compact only dates strictly before 2026-12-10 -> compacts 2026-12-09, skips 2026-12-11
    pending_res = archiver.compact_pending_dates("2026-12-10")
    assert len(pending_res) == 1
    assert pending_res[0]["rows_out"] == 1
    assert (part_2026_12_09 / "compacted-2026-12-09.parquet").exists()
    assert not (part_2026_12_11 / "compacted-2026-12-11.parquet").exists()

    # Simulate crash-after-swap: compacted file exists + leftover old part file with already-merged event_id
    leftover_part = part_2026_12_09 / "part-leftover.parquet"
    pq.write_table(pq.read_table(part_2026_12_09 / "compacted-2026-12-09.parquet"), leftover_part)
    recover_res = archiver.compact_partition_date("tiki", "2026-12-09")
    assert recover_res["rows_out"] == 1
    assert recover_res["parts_removed"] == 1
    assert not leftover_part.exists()

    # Late-arriving new part on already-compacted date must be merged, never dropped
    c_old_2 = _make_contract(
        item_id="203",
        sku_id="s3",
        observed_at=datetime(2026, 12, 9, 12, 0, tzinfo=UTC),
        url="https://tiki.vn/p203.html",
    )
    archiver.append(c_old_2)
    archiver.flush(force=True)
    merged_res = archiver.compact_partition_date("tiki", "2026-12-09")
    assert merged_res["rows_out"] == 2
    assert pq.read_table(part_2026_12_09 / "compacted-2026-12-09.parquet").num_rows == 2

    # Ensure explicit column projection without SELECT wildcard in archiver source
    src_text = Path(archiver_mod.__file__).read_text(encoding="utf-8")
    assert "SELECT *" not in src_text
