#!/usr/bin/env python3
"""Workflow 3: Polars join, aggregation, validation and Parquet output on the fixture."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

import polars as pl


def expected_total(sales_csv: Path) -> tuple[int, Decimal]:
    with sales_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    total = sum(Decimal(row["quantity"]) * Decimal(row["unit_price"]) for row in rows)
    return len(rows), total


def main(argv: list[str] | None = None) -> int:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sales", type=Path, default=base / "fixtures" / "sales.csv")
    parser.add_argument("--customers", type=Path, default=base / "fixtures" / "customers.csv")
    parser.add_argument("--out-dir", type=Path, default=base / "output" / "polars")
    args = parser.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    sales = pl.read_csv(args.sales).with_columns(
        pl.col("order_date").str.strptime(pl.Date, "%Y-%m-%d"),
        pl.col("quantity").cast(pl.Int64),
        pl.col("unit_price").cast(pl.Decimal(12, 2)),
    )
    customers = pl.read_csv(args.customers)
    enriched = (
        sales.join(customers, on="customer_id", how="left", validate="m:1")
        .with_columns(
            (pl.col("quantity") * pl.col("unit_price")).cast(pl.Decimal(12, 2)).alias("revenue")
        )
    )
    assert enriched.null_count().to_dicts()[0].get("customer_name", 0) == 0
    row_count, total = expected_total(args.sales)
    assert enriched.height == row_count
    polars_total = enriched["revenue"].sum()
    assert Decimal(str(polars_total)) == total, (polars_total, total)

    by_segment_product = (
        enriched.group_by(["segment", "product"])
        .agg(
            pl.col("quantity").sum().alias("units"),
            pl.col("revenue").sum().alias("revenue"),
            pl.col("order_id").n_unique().alias("orders"),
        )
        .sort(["segment", "product"])
    )
    out_parquet = args.out_dir / "segment_product_revenue.parquet"
    by_segment_product.write_parquet(out_parquet)
    reloaded = pl.read_parquet(out_parquet)
    assert reloaded.height == by_segment_product.height
    assert reloaded["revenue"].sum() == polars_total

    print(
        json.dumps(
            {
                "polars_version": pl.__version__,
                "rows": row_count,
                "total_revenue": str(total),
                "groups": reloaded.height,
                "top_group": reloaded.sort("revenue", descending=True).head(1).to_dicts()[0],
                "output": str(out_parquet),
            },
            sort_keys=True,
            default=str,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
