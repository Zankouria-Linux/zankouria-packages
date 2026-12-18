#!/usr/bin/env python3
"""Workflow 2: local DuckDB SQL query over the small CSV fixture (no server)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

import duckdb


def expected_rows(sales_csv: Path) -> tuple[int, Decimal, dict[str, Decimal]]:
    with sales_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    by_region: dict[str, Decimal] = {}
    total = Decimal("0")
    for row in rows:
        revenue = Decimal(row["quantity"]) * Decimal(row["unit_price"])
        total += revenue
        by_region[row["region"]] = by_region.get(row["region"], Decimal("0")) + revenue
    return len(rows), total, by_region


def main(argv: list[str] | None = None) -> int:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sales", type=Path, default=base / "fixtures" / "sales.csv")
    parser.add_argument("--out-dir", type=Path, default=base / "output" / "duckdb")
    args = parser.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    con = duckdb.connect(":memory:")
    con.execute(
        """
        CREATE TABLE sales AS
        SELECT *
        FROM read_csv_auto(?, header=true)
        """,
        [str(args.sales)],
    )
    total_row = con.execute(
        "SELECT COUNT(*), CAST(SUM(quantity * unit_price) AS DECIMAL(12, 2)) FROM sales"
    ).fetchone()
    row_count, total, expected_regions = expected_rows(args.sales)
    assert total_row[0] == row_count, total_row
    assert total_row[1] == total, (total_row[1], total)

    region_rows = con.execute(
        """
        SELECT region, SUM(quantity) AS units,
               CAST(SUM(quantity * unit_price) AS DECIMAL(12, 2)) AS revenue
        FROM sales
        GROUP BY region
        ORDER BY region
        """
    ).fetchall()
    actual_regions = {region: revenue for region, _, revenue in region_rows}
    assert actual_regions == expected_regions, (actual_regions, expected_regions)

    daily_parquet = args.out_dir / "daily_region_revenue.parquet"
    con.execute(
        """
        COPY (
            SELECT order_date, region,
                   SUM(quantity) AS units,
                   CAST(SUM(quantity * unit_price) AS DECIMAL(12, 2)) AS revenue
            FROM sales
            GROUP BY order_date, region
            ORDER BY order_date, region
        ) TO ? (FORMAT PARQUET)
        """,
        [str(daily_parquet)],
    )
    daily_count = con.execute(
        "SELECT COUNT(*) FROM read_parquet(?)", [str(daily_parquet)]
    ).fetchone()[0]
    assert daily_count == 9, daily_count
    con.close()

    print(
        json.dumps(
            {
                "duckdb_version": duckdb.__version__,
                "rows": row_count,
                "total_revenue": str(total),
                "regions": {key: str(value) for key, value in sorted(actual_regions.items())},
                "daily_parquet": str(daily_parquet),
                "daily_rows": daily_count,
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
