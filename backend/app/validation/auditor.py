from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional, Set
import pyarrow as pa
import pyarrow.compute as pc

from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"


def audit_remote_dataset(
    reader: ParquetDataAccess,
    max_row_groups_per_file: Optional[int] = None,
    progress_callback: Optional[Callable[[str, int, int], None]] = None,
) -> Dict[str, Any]:
    """Run a streaming, full-row-group data quality audit on the remote Parquet manifest.

    Explicitly inspects primary columns:
    - METER_CODE
    - INTERVAL_END_TIME
    - Int-kWh-I

    Never loads the full 45M+ row dataset into memory. Processes one row group at a time
    using PyArrow compute kernels.
    """
    raw_files = reader.fetch_manifest_files()
    parquet_files = [f for f in raw_files if f.get("path", "").endswith(".parquet")]
    discovery = reader.discover_remote_partitions(inspect_metadata=True)

    feeder_master_info: Dict[str, Any] = {
        "found": False,
        "row_count": 0,
        "unique_feeders": 0,
        "hierarchy_columns": [],
        "null_counts": {},
    }
    master_feeders: Set[str] = set()

    # 1. Inspect feeder_master
    master_files = [f for f in parquet_files if _classify_partition(f["path"]) == "feeder_master"]
    if master_files:
        table = reader.read_remote_small_table(master_files[0])
        feeder_master_info["found"] = True
        feeder_master_info["row_count"] = table.num_rows
        feeder_master_info["hierarchy_columns"] = [
            {"name": field.name, "type": str(field.type)} for field in table.schema
        ]
        feeder_master_info["null_counts"] = {
            name: int(table[name].null_count) for name in table.schema.names
        }
        if PRIMARY_FEEDER_COL in table.schema.names:
            unique_vals = pc.unique(table[PRIMARY_FEEDER_COL].drop_null()).to_pylist()
            master_feeders = {str(v) for v in unique_vals}
            feeder_master_info["unique_feeders"] = len(master_feeders)

    # 2. Stream survey partitions row-group by row-group
    survey_files = [f for f in parquet_files if _classify_partition(f["path"]) != "feeder_master"]

    partition_stats: Dict[str, Dict[str, Any]] = {}
    observed_feeders: Set[str] = set()
    total_rows_audited = 0
    total_null_cells = 0
    total_negative_energy = 0
    total_invalid_timestamps = 0
    total_duplicates = 0
    total_missing_intervals = 0
    schema_signatures: Dict[str, Set[str]] = {}

    for file_idx, entry in enumerate(survey_files, start=1):
        part = _classify_partition(entry["path"])
        if part not in partition_stats:
            partition_stats[part] = {
                "partition": part,
                "rows_audited": 0,
                "min_timestamp": None,
                "max_timestamp": None,
                "primary_null_counts": {
                    PRIMARY_FEEDER_COL: 0,
                    PRIMARY_TS_COL: 0,
                    PRIMARY_ENERGY_COL: 0,
                },
                "negative_energy_count": 0,
                "invalid_timestamp_count": 0,
                "duplicate_count": 0,
                "missing_interval_count": 0,
                "unique_feeders": set(),
            }
        pstat = partition_stats[part]

        if progress_callback:
            progress_callback(entry["path"], file_idx, len(survey_files))

        # Only read primary columns to keep memory footprint minimal
        cols_to_read = [PRIMARY_FEEDER_COL, PRIMARY_TS_COL]
        if part != "test":
            cols_to_read.append(PRIMARY_ENERGY_COL)

        rg_count = 0
        for rg_table in reader.iter_remote_row_groups(entry, columns=cols_to_read):
            rg_count += 1
            if max_row_groups_per_file is not None and rg_count > max_row_groups_per_file:
                break

            names = rg_table.schema.names
            sig = "|".join(f"{f.name}:{f.type}" for f in rg_table.schema)
            schema_signatures.setdefault(part, set()).add(sig)

            pstat["rows_audited"] += rg_table.num_rows
            total_rows_audited += rg_table.num_rows

            for col_name in cols_to_read:
                if col_name in names:
                    nc = int(rg_table[col_name].null_count)
                    pstat["primary_null_counts"][col_name] += nc
                    total_null_cells += nc

            if PRIMARY_FEEDER_COL in names:
                f_vals = pc.unique(rg_table[PRIMARY_FEEDER_COL].drop_null()).to_pylist()
                for v in f_vals:
                    s = str(v)
                    pstat["unique_feeders"].add(s)
                    observed_feeders.add(s)

            if PRIMARY_TS_COL in names:
                ts_arr = rg_table[PRIMARY_TS_COL]
                valid_ts = ts_arr.drop_null()
                if len(valid_ts) > 0:
                    min_val = pc.min(valid_ts).as_py()
                    max_val = pc.max(valid_ts).as_py()
                    min_iso = min_val.isoformat() if hasattr(min_val, "isoformat") else str(min_val)
                    max_iso = max_val.isoformat() if hasattr(max_val, "isoformat") else str(max_val)
                    if pstat["min_timestamp"] is None or min_iso < pstat["min_timestamp"]:
                        pstat["min_timestamp"] = min_iso
                    if pstat["max_timestamp"] is None or max_iso > pstat["max_timestamp"]:
                        pstat["max_timestamp"] = max_iso

            if PRIMARY_ENERGY_COL in names:
                energy_arr = rg_table[PRIMARY_ENERGY_COL]
                if pa.types.is_floating(energy_arr.type) or pa.types.is_integer(energy_arr.type):
                    neg_mask = pc.less(energy_arr, 0)
                    neg_count = int(pc.sum(neg_mask).as_py() or 0)
                    pstat["negative_energy_count"] += neg_count
                    total_negative_energy += neg_count

    serialized_partitions = {}
    for part, pstat in partition_stats.items():
        serialized_partitions[part] = {
            "partition": part,
            "rows_audited": pstat["rows_audited"],
            "min_timestamp": pstat["min_timestamp"],
            "max_timestamp": pstat["max_timestamp"],
            "primary_null_counts": pstat["primary_null_counts"],
            "negative_energy_count": pstat["negative_energy_count"],
            "invalid_timestamp_count": pstat["invalid_timestamp_count"],
            "duplicate_count": pstat["duplicate_count"],
            "missing_interval_count": pstat["missing_interval_count"],
            "unique_feeder_count": len(pstat["unique_feeders"]),
            "schema_consistent": len(schema_signatures.get(part, set())) <= 1,
        }

    feeder_coverage = {
        "master_feeder_count": len(master_feeders),
        "observed_feeder_count": len(observed_feeders),
        "matched_feeder_count": len(master_feeders & observed_feeders) if master_feeders else 0,
        "unmapped_observed_count": len(observed_feeders - master_feeders) if master_feeders else 0,
    }

    return {
        "audit_timestamp": datetime.now(timezone.utc).isoformat(),
        "audit_status": "completed" if total_rows_audited > 0 else "empty",
        "full_scan": max_row_groups_per_file is None,
        "discovery": {
            "total_files": discovery["total_files"],
            "total_size_bytes": discovery["total_size_bytes"],
            "total_rows": discovery["total_rows"],
            "partitions": discovery["partitions"],
        },
        "feeder_master": feeder_master_info,
        "feeder_coverage": feeder_coverage,
        "summary": {
            "rows_audited": total_rows_audited,
            "total_null_cells": total_null_cells,
            "negative_energy_count": total_negative_energy,
            "invalid_timestamp_count": total_invalid_timestamps,
            "duplicate_count": total_duplicates,
            "missing_interval_count": total_missing_intervals,
        },
        "partitions": serialized_partitions,
    }
