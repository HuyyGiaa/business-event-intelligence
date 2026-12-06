"""Operational readback for the local ``silver.articles`` Delta table."""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence

from pyspark.sql import SparkSession
from pyspark.sql import functions as F


def main(arguments: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="se363-silver-readback")
    parser.add_argument("--table-path", required=True)
    options = parser.parse_args(arguments)
    spark = (
        SparkSession.builder.appName("se363-silver-readback")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config(
            "spark.sql.catalog.spark_catalog",
            "org.apache.spark.sql.delta.catalog.DeltaCatalog",
        )
        .getOrCreate()
    )
    try:
        table = spark.read.format("delta").load(options.table_path)
        summary = table.agg(
            F.count("*").alias("record_count"),
            F.countDistinct(F.struct("article_id", "article_version")).alias(
                "logical_revision_count"
            ),
        ).first()
        result = {
            "record_count": summary.record_count,
            "logical_revision_count": summary.logical_revision_count,
            "schema": [
                {
                    "name": field.name,
                    "type": field.dataType.simpleString(),
                    "nullable": field.nullable,
                }
                for field in table.schema
            ],
            "rows": [
                row.asDict(recursive=True)
                for row in table.orderBy("article_id", "article_version").collect()
            ],
        }
        print(json.dumps(result, default=str, ensure_ascii=False, sort_keys=True))
    finally:
        spark.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
