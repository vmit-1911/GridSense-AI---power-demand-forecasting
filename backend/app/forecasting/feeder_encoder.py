from typing import Any, Dict, List, Optional, Tuple
import pyarrow.compute as pc

from app.ingestion.parquet_reader import ParquetDataAccess, _classify_partition

UNKNOWN_IDX = -1


class CanonicalFeederEncoder:
    """Deterministic encoder built from feeder_master.

    Guarantees identical integer IDs for METER_CODE, circle, division, and substation
    across training, holdout validation, and October inference.
    """

    def __init__(
        self,
        meter_to_idx: Dict[str, int],
        circle_to_idx: Dict[str, int],
        division_to_idx: Dict[str, int],
        substation_to_idx: Dict[str, int],
        feeder_hierarchy: Dict[str, Tuple[int, int, int, float]],
    ) -> None:
        self.meter_to_idx = meter_to_idx
        self.circle_to_idx = circle_to_idx
        self.division_to_idx = division_to_idx
        self.substation_to_idx = substation_to_idx
        self.feeder_hierarchy = feeder_hierarchy

    @classmethod
    def from_manifest(cls, reader: ParquetDataAccess) -> "CanonicalFeederEncoder":
        raw_files = reader.fetch_manifest_files()
        master_files = [
            f
            for f in raw_files
            if f.get("path", "").endswith(".parquet")
            and _classify_partition(f["path"]) == "feeder_master"
        ]
        if not master_files:
            raise FileNotFoundError("feeder_master parquet not found in manifest.")

        table = reader.read_remote_small_table(master_files[0])
        meters = table["METER_CODE"].to_pylist()
        circles = table["circle"].to_pylist() if "circle" in table.schema.names else [None] * len(meters)
        divisions = table["division"].to_pylist() if "division" in table.schema.names else [None] * len(meters)
        substations = table["substation"].to_pylist() if "substation" in table.schema.names else [None] * len(meters)
        mfs = table["multiplying_factor"].to_pylist() if "multiplying_factor" in table.schema.names else [1.0] * len(meters)

        unique_meters = sorted({str(m) for m in meters if m is not None})
        unique_circles = sorted({str(c) for c in circles if c is not None})
        unique_divisions = sorted({str(d) for d in divisions if d is not None})
        unique_substations = sorted({str(s) for s in substations if s is not None})

        meter_to_idx = {m: i for i, m in enumerate(unique_meters)}
        circle_to_idx = {c: i for i, c in enumerate(unique_circles)}
        division_to_idx = {d: i for i, d in enumerate(unique_divisions)}
        substation_to_idx = {s: i for i, s in enumerate(unique_substations)}

        feeder_hierarchy: Dict[str, Tuple[int, int, int, float]] = {}
        for m, c, d, s, mf in zip(meters, circles, divisions, substations, mfs):
            if m is None:
                continue
            m_str = str(m)
            c_idx = circle_to_idx.get(str(c), UNKNOWN_IDX) if c is not None else UNKNOWN_IDX
            d_idx = division_to_idx.get(str(d), UNKNOWN_IDX) if d is not None else UNKNOWN_IDX
            s_idx = substation_to_idx.get(str(s), UNKNOWN_IDX) if s is not None else UNKNOWN_IDX
            mf_val = float(mf) if mf is not None else 1.0
            feeder_hierarchy[m_str] = (c_idx, d_idx, s_idx, mf_val)

        return cls(
            meter_to_idx=meter_to_idx,
            circle_to_idx=circle_to_idx,
            division_to_idx=division_to_idx,
            substation_to_idx=substation_to_idx,
            feeder_hierarchy=feeder_hierarchy,
        )

    def encode_meter(self, meter_code: str) -> int:
        return self.meter_to_idx.get(meter_code, UNKNOWN_IDX)

    def get_hierarchy(self, meter_code: str) -> Tuple[int, int, int, float, bool]:
        """Return (circle_idx, division_idx, substation_idx, multiplying_factor, found_in_master)."""
        if meter_code in self.feeder_hierarchy:
            c_idx, d_idx, s_idx, mf = self.feeder_hierarchy[meter_code]
            return c_idx, d_idx, s_idx, mf, True
        return UNKNOWN_IDX, UNKNOWN_IDX, UNKNOWN_IDX, 1.0, False

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "num_meters": len(self.meter_to_idx),
            "num_circles": len(self.circle_to_idx),
            "num_divisions": len(self.division_to_idx),
            "num_substations": len(self.substation_to_idx),
        }
