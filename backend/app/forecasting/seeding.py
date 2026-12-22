from datetime import datetime
from typing import Dict, List, Tuple
import pyarrow.compute as pc

from app.ingestion.parquet_reader import ParquetDataAccess

PRIMARY_FEEDER_COL = "METER_CODE"
PRIMARY_TS_COL = "INTERVAL_END_TIME"
PRIMARY_ENERGY_COL = "Int-kWh-I"


def build_pre_horizon_seed(
    reader: ParquetDataAccess,
    source_entries: List[Dict],
    cutoff_ts: datetime,
) -> Dict[Tuple[str, datetime], float]:
    """Build historical actuals dictionary strictly before `cutoff_ts`."""
    seed: Dict[Tuple[str, datetime], float] = {}
    for entry in source_entries:
        for rg_table in reader.iter_remote_row_groups(
            entry, columns=[PRIMARY_FEEDER_COL, PRIMARY_TS_COL, PRIMARY_ENERGY_COL]
        ):
            valid_mask = pc.and_(
                pc.is_valid(rg_table[PRIMARY_FEEDER_COL]),
                pc.and_(
                    pc.is_valid(rg_table[PRIMARY_TS_COL]),
                    pc.is_valid(rg_table[PRIMARY_ENERGY_COL]),
                ),
            )
            filtered = rg_table.filter(valid_mask)
            for m, ts, e in zip(
                filtered[PRIMARY_FEEDER_COL].to_pylist(),
                filtered[PRIMARY_TS_COL].to_pylist(),
                filtered[PRIMARY_ENERGY_COL].to_pylist(),
            ):
                if e < 0 or ts >= cutoff_ts:
                    continue
                seed[(str(m), ts)] = float(e)
    return seed
