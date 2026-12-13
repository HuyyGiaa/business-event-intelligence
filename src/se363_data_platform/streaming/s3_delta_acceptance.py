"""Live, bounded Delta transaction acceptance against the SeaweedFS S3 endpoint."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from delta.tables import DeltaTable
from pyspark.sql import SparkSession

ACCEPTANCE_ROOT = "s3a://se363-lakehouse/acceptance/phase2"
_RUN_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,62}$")


@dataclass(frozen=True)
class DeltaAcceptanceConfig:
    """Validated, disposable paths for one Delta safety run."""

    run_id: str
    endpoint: str
    table_path: str
    evidence_path: str

    def __post_init__(self) -> None:
        if not _RUN_ID.fullmatch(self.run_id):
            raise ValueError("run_id must be 3-63 lowercase letters, digits or hyphens")
        endpoint = urlparse(self.endpoint)
        if (
            endpoint.scheme != "http"
            or endpoint.port != 8333
            or not endpoint.hostname
            or not endpoint.hostname.endswith(".se363-storage")
        ):
            raise ValueError("endpoint must be the internal HTTP SeaweedFS service on port 8333")
        run_root = f"{ACCEPTANCE_ROOT}/{self.run_id}/"
        for name, value in (
            ("table_path", self.table_path),
            ("evidence_path", self.evidence_path),
        ):
            if not value.startswith(run_root):
                raise ValueError(f"{name} must be under the acceptance/phase2 run_id prefix")
        if self.table_path == self.evidence_path:
            raise ValueError("table_path and evidence_path must be different")


def snapshot_summary(
    rows: Sequence[Mapping[str, Any]], *, key_fields: tuple[str, ...]
) -> dict[str, Any]:
    """Return a row-order-independent count and hash for an exact snapshot."""

    materialized = [dict(row) for row in rows]
    for row in materialized:
        missing = [field for field in key_fields if field not in row]
        if missing:
            raise ValueError("snapshot row is missing key field(s): " + ", ".join(missing))
    ordered = sorted(materialized, key=lambda row: tuple(str(row[field]) for field in key_fields))
    payload = "".join(
        json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        for row in ordered
    ).encode()
    return {"count": len(ordered), "sha256": hashlib.sha256(payload).hexdigest()}


def run(config: DeltaAcceptanceConfig, *, mode: str) -> dict[str, Any]:
    """Create/append/merge, replay, or restart-read one disposable Delta table."""

    if mode not in {"write", "replay", "readback"}:
        raise ValueError("mode must be write, replay or readback")
    spark = _spark_session(config.endpoint)
    try:
        if mode == "write":
            if DeltaTable.isDeltaTable(spark, config.table_path):
                raise RuntimeError("refusing to replace an existing acceptance Delta table")
            spark.createDataFrame([(1, "alpha")], "id long, value string").write.format(
                "delta"
            ).mode("errorifexists").save(config.table_path)
            spark.createDataFrame([(2, "beta")], "id long, value string").write.format(
                "delta"
            ).mode("append").save(config.table_path)
            _merge_final_rows(spark, config.table_path)
        elif not DeltaTable.isDeltaTable(spark, config.table_path):
            raise RuntimeError("acceptance Delta table does not exist")

        before_version = _latest_version(spark, config.table_path)
        if mode == "replay":
            _merge_final_rows_if_needed(spark, config.table_path)
        rows = [row.asDict(recursive=True) for row in spark.read.format("delta").load(
            config.table_path
        ).select("id", "value").collect()]
        summary = snapshot_summary(rows, key_fields=("id",))
        log_files = _delta_json_logs(spark, config.table_path)
        result = {
            "mode": mode,
            "run_id": config.run_id,
            "snapshot": summary,
            "delta_version": _latest_version(spark, config.table_path),
            "version_before_operation": before_version,
            "delta_json_logs": log_files,
        }
        if mode == "write":
            if summary["count"] != 3 or len(log_files) < 3:
                raise RuntimeError("CREATE/APPEND/MERGE did not produce the expected snapshot/logs")
            _write_text(spark, config.evidence_path, json.dumps(result, sort_keys=True) + "\n")
        else:
            expected = json.loads(_read_text(spark, config.evidence_path))
            if summary != expected["snapshot"]:
                raise RuntimeError("snapshot differs from the committed write evidence")
            if not set(expected["delta_json_logs"]).issubset(log_files):
                raise RuntimeError("a previously committed Delta JSON log is missing")
            if mode == "replay" and result["delta_version"] != before_version:
                raise RuntimeError("replay created an unexpected Delta transaction")
        return result
    finally:
        spark.stop()


def _merge_final_rows(spark: SparkSession, table_path: str) -> None:
    source = spark.createDataFrame([(2, "beta-updated"), (3, "gamma")], "id long, value string")
    (
        DeltaTable.forPath(spark, table_path)
        .alias("target")
        .merge(source.alias("incoming"), "target.id = incoming.id")
        .whenMatchedUpdate(
            condition="NOT (target.value <=> incoming.value)",
            set={"value": "incoming.value"},
        )
        .whenNotMatchedInsertAll()
        .execute()
    )


def _merge_final_rows_if_needed(spark: SparkSession, table_path: str) -> None:
    current = {
        (int(row.id), str(row.value))
        for row in spark.read.format("delta").load(table_path).select("id", "value").collect()
    }
    if current == {(1, "alpha"), (2, "beta-updated"), (3, "gamma")}:
        return
    _merge_final_rows(spark, table_path)


def _latest_version(spark: SparkSession, table_path: str) -> int:
    return int(DeltaTable.forPath(spark, table_path).history(1).select("version").first().version)


def _delta_json_logs(spark: SparkSession, table_path: str) -> list[str]:
    statuses = _filesystem(spark, table_path).listStatus(
        spark._jvm.org.apache.hadoop.fs.Path(f"{table_path}/_delta_log")
    )
    return sorted(
        status.getPath().getName()
        for status in statuses
        if status.getPath().getName().endswith(".json")
    )


def _filesystem(spark: SparkSession, path: str) -> Any:
    java_path = spark._jvm.org.apache.hadoop.fs.Path(path)
    return java_path.getFileSystem(spark._jsc.hadoopConfiguration())


def _write_text(spark: SparkSession, path: str, value: str) -> None:
    java_path = spark._jvm.org.apache.hadoop.fs.Path(path)
    stream = _filesystem(spark, path).create(java_path, False)
    try:
        stream.write(bytearray(value.encode()))
    finally:
        stream.close()


def _read_text(spark: SparkSession, path: str) -> str:
    java_path = spark._jvm.org.apache.hadoop.fs.Path(path)
    stream = _filesystem(spark, path).open(java_path)
    scanner = spark._jvm.java.util.Scanner(stream, "UTF-8").useDelimiter("\\A")
    try:
        return scanner.next() if scanner.hasNext() else ""
    finally:
        scanner.close()
        stream.close()


def _spark_session(endpoint: str) -> SparkSession:
    return (
        SparkSession.builder.appName("se363-delta-s3-acceptance")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.hadoop.fs.s3a.endpoint", endpoint)
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
        .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
        .config(
            "spark.hadoop.fs.s3a.aws.credentials.provider",
            "com.amazonaws.auth.EnvironmentVariableCredentialsProvider",
        )
        .config(
            "spark.delta.logStore.class",
            "org.apache.spark.sql.delta.storage.S3SingleDriverLogStore",
        )
        .getOrCreate()
    )


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="se363-delta-s3-acceptance")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--table-path", required=True)
    parser.add_argument("--evidence-path", required=True)
    parser.add_argument("--mode", required=True, choices=("write", "replay", "readback"))
    options = parser.parse_args(arguments)
    result = run(
        DeltaAcceptanceConfig(
            run_id=options.run_id,
            endpoint=options.endpoint,
            table_path=options.table_path,
            evidence_path=options.evidence_path,
        ),
        mode=options.mode,
    )
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
