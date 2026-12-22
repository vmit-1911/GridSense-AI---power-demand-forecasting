from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional
import fsspec
import pyarrow as pa
import pyarrow.parquet as pq
import requests

from app.core.config import get_settings


def _classify_partition(path: str) -> str:
    lower = path.lower()
    if "feeder_master" in lower or "master" in lower:
        return "feeder_master"
    if "/train/" in lower or "train" in lower:
        return "train"
    if "/val/" in lower or "validation" in lower or "/valid/" in lower:
        return "validation"
    if "/test/" in lower or "test" in lower:
        return "test"
    return "other"


class ParquetDataAccess:
    """Selective Parquet data access layer using PyArrow and fsspec.

    Original challenge Parquet files remain outside PostgreSQL and are never
    loaded in full into memory. Signed URLs and manifest credentials are
    stripped before returning metadata to callers.
    """

    def __init__(
        self,
        dataset_dir: Optional[Path] = None,
        manifest_url: Optional[str] = None,
    ) -> None:
        settings = get_settings()
        self.dataset_dir = dataset_dir or settings.dataset_path
        self.manifest_url = manifest_url or settings.DATASET_MANIFEST_URL
        self._http = None

    @property
    def http(self):
        if self._http is None:
            self._http = fsspec.filesystem("https")
        return self._http

    def list_parquet_files(self) -> List[Dict[str, Any]]:
        if not self.dataset_dir.exists() or not self.dataset_dir.is_dir():
            return []
        files = []
        for path in sorted(self.dataset_dir.rglob("*.parquet")):
            try:
                meta = pq.read_metadata(path)
                files.append(
                    {
                        "name": path.name,
                        "relative_path": str(path.relative_to(self.dataset_dir)),
                        "size_bytes": path.stat().st_size,
                        "num_rows": meta.num_rows,
                        "num_row_groups": meta.num_row_groups,
                    }
                )
            except Exception as exc:
                files.append(
                    {
                        "name": path.name,
                        "relative_path": str(path.relative_to(self.dataset_dir)),
                        "size_bytes": path.stat().st_size,
                        "error": str(exc),
                    }
                )
        return files

    def fetch_manifest_files(self) -> List[Dict[str, Any]]:
        """Retrieve raw manifest entries (contains signed URLs — internal use only)."""
        if not self.manifest_url:
            raise ValueError("DATASET_MANIFEST_URL is not configured.")
        resp = requests.get(self.manifest_url, timeout=60)
        resp.raise_for_status()
        payload = resp.json()
        return payload.get("files", [])

    def discover_remote_partitions(self, inspect_metadata: bool = True) -> Dict[str, Any]:
        """Discover remote Parquet partitions and schemas without loading row data."""
        raw_files = self.fetch_manifest_files()
        parquet_files = [f for f in raw_files if f.get("path", "").endswith(".parquet")]

        partitions: Dict[str, Dict[str, Any]] = {}
        sanitized_files: List[Dict[str, Any]] = []
        total_rows = 0
        total_size_bytes = 0

        for entry in parquet_files:
            rel_path = entry["path"]
            size_bytes = int(entry.get("size", 0))
            partition = _classify_partition(rel_path)
            total_size_bytes += size_bytes

            file_info: Dict[str, Any] = {
                "path": rel_path,
                "partition": partition,
                "size_bytes": size_bytes,
                "num_rows": None,
                "num_row_groups": None,
                "columns": None,
            }

            if inspect_metadata:
                try:
                    with self.http.open(entry["url"], "rb", block_size=8 * 2**20) as fh:
                        pf = pq.ParquetFile(fh)
                        meta = pf.metadata
                        schema = pf.schema_arrow
                        file_info["num_rows"] = meta.num_rows
                        file_info["num_row_groups"] = meta.num_row_groups
                        file_info["columns"] = [
                            {"name": field.name, "type": str(field.type)} for field in schema
                        ]
                        total_rows += meta.num_rows
                except Exception as exc:
                    file_info["metadata_error"] = str(exc)

            sanitized_files.append(file_info)

            if partition not in partitions:
                partitions[partition] = {
                    "partition": partition,
                    "file_count": 0,
                    "total_size_bytes": 0,
                    "total_rows": 0,
                    "columns": file_info["columns"],
                }
            partitions[partition]["file_count"] += 1
            partitions[partition]["total_size_bytes"] += size_bytes
            if file_info["num_rows"] is not None:
                partitions[partition]["total_rows"] += file_info["num_rows"]
            if partitions[partition]["columns"] is None and file_info["columns"] is not None:
                partitions[partition]["columns"] = file_info["columns"]

        return {
            "source": "ideascore_public_manifest",
            "total_files": len(sanitized_files),
            "total_size_bytes": total_size_bytes,
            "total_rows": total_rows,
            "partitions": list(partitions.values()),
            "files": sanitized_files,
        }

    def iter_remote_row_groups(
        self,
        file_entry: Dict[str, Any],
        columns: Optional[List[str]] = None,
    ) -> Iterator[pa.Table]:
        """Stream one row group at a time from remote Parquet without full RAM load."""
        with self.http.open(file_entry["url"], "rb", block_size=8 * 2**20) as fh:
            pf = pq.ParquetFile(fh)
            for rg_idx in range(pf.num_row_groups):
                yield pf.read_row_group(rg_idx, columns=columns)

    def read_remote_small_table(
        self,
        file_entry: Dict[str, Any],
        columns: Optional[List[str]] = None,
    ) -> pa.Table:
        """Read a small metadata Parquet file (e.g. feeder_master)."""
        with self.http.open(file_entry["url"], "rb", block_size=8 * 2**20) as fh:
            return pq.read_table(fh, columns=columns)
