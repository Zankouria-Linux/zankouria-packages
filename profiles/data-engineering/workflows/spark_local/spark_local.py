#!/usr/bin/env python3
"""Workflow 6: Apache Spark local mode (upstream optional, PySpark + JRE 17/21/25).

This script is intentionally optional: Apache Spark is not packaged in Arch/Zankouria.
Install the upstream Spark 4.3.0 tarball in /opt/apache-spark or provide pyspark in an
isolated venv, with a compatible JRE (17/21/25) installed separately from Python.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path


def expected_total(sales_csv: Path) -> tuple[int, Decimal]:
    with sales_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    total = sum(Decimal(row["quantity"]) * Decimal(row["unit_price"]) for row in rows)
    return len(rows), total


def main(argv: list[str] | None = None) -> int:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sales", type=Path, default=base.parent / "fixtures" / "sales.csv")
    parser.add_argument("--out-dir", type=Path, default=base / "output")
    parser.add_argument("--master", default="local[2]")
    args = parser.parse_args(argv)

    try:
        from pyspark.sql import SparkSession
        from pyspark.sql import functions as F
    except ImportError:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "pyspark not available; install upstream Spark or isolated venv",
                },
                sort_keys=True,
            )
        )
        return 2

    args.out_dir.mkdir(parents=True, exist_ok=True)
    spark = (
        SparkSession.builder.master(args.master)
        .appName("zk-data-engineering-spark-local")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .getOrCreate()
    )
    try:
        df = (
            spark.read.option("header", "true")
            .option("inferSchema", "true")
            .csv(str(args.sales))
            .withColumn("revenue", F.col("quantity") * F.col("unit_price"))
        )
        df.createOrReplaceTempView("sales")
        summary = spark.sql(
            """
            SELECT region, SUM(quantity) AS units,
                   CAST(SUM(quantity * unit_price) AS DECIMAL(12, 2)) AS revenue
            FROM sales
            GROUP BY region
            ORDER BY region
            """
        )
        rows = summary.collect()
        region_revenue = {row["region"]: row["revenue"] for row in rows}
        row_count, total = expected_total(args.sales)
        assert df.count() == row_count
        assert sum(region_revenue.values(), Decimal("0")) == total, region_revenue
        out_dir = args.out_dir / "region_revenue.parquet"
        summary.write.mode("overwrite").parquet(str(out_dir))
        print(
            json.dumps(
                {
                    "ok": True,
                    "spark_version": spark.version,
                    "master": args.master,
                    "rows": row_count,
                    "total_revenue": str(total),
                    "regions": {key: str(value) for key, value in sorted(region_revenue.items())},
                    "output": str(out_dir),
                },
                sort_keys=True,
            )
        )
        return 0
    finally:
        spark.stop()


if __name__ == "__main__":
    sys.exit(main())
