#!/usr/bin/env python3
"""Workflow 4: small local pipeline (validate CSV, write raw Parquet, DuckDB marts, report)."""

from __future__ import annotations

import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from data_quality_checks import load_csv, validate_sales

SALES_SCHEMA = pa.schema(
    [
        ("order_id", pa.string()),
        ("order_date", pa.date32()),
        ("customer_id", pa.string()),
        ("product", pa.string()),
        ("region", pa.string()),
        ("quantity", pa.int64()),
        ("unit_price", pa.decimal128(12, 2)),
    ]
)


def args_csv_bytes(rows: list[dict[str, str]]) -> pa.BufferReader:
    header = ",".join(SALES_SCHEMA.names)
    lines = [header]
    for row in rows:
        lines.append(",".join(row[name] for name in SALES_SCHEMA.names))
    return pa.BufferReader(("\n".join(lines) + "\n").encode("utf-8"))


def build_table(rows: list[dict[str, str]]) -> pa.Table:
    import pyarrow.csv as pacsv

    raw = pacsv.read_csv(
        args_csv_bytes(rows),
        convert_options=pacsv.ConvertOptions(
            column_types={
                "quantity": pa.int64(),
                "unit_price": pa.decimal128(12, 2),
                "order_date": pa.date32(),
            }
        ),
    )
    return raw.select(SALES_SCHEMA.names).cast(SALES_SCHEMA)


def main(argv: list[str] | None = None) -> int:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sales", type=Path, default=base / "fixtures" / "sales.csv")
    parser.add_argument("--customers", type=Path, default=base / "fixtures" / "customers.csv")
    parser.add_argument("--out-dir", type=Path, default=base / "output" / "pipeline")
    args = parser.parse_args(argv)

    customer_columns, customer_rows = load_csv(args.customers)
    if "customer_id" not in customer_columns:
        print(json.dumps({"ok": False, "stage": "extract", "errors": ["customers: missing customer_id"]}))
        return 1
    customer_ids = {(row.get("customer_id") or "").strip() for row in customer_rows}
    columns, rows = load_csv(args.sales)
    errors, normalized = validate_sales(columns, rows, customer_ids)
    if errors:
        print(json.dumps({"ok": False, "stage": "quality", "errors": errors}, sort_keys=True))
        return 1

    raw_dir = args.out_dir / "raw"
    marts_dir = args.out_dir / "marts"
    raw_dir.mkdir(parents=True, exist_ok=True)
    marts_dir.mkdir(parents=True, exist_ok=True)

    sales_table = build_table(normalized)
    sales_parquet = raw_dir / "sales.parquet"
    pq.write_table(sales_table, sales_parquet)

    customer_rows_clean = [
        {key: (row.get(key) or "").strip() for key in ("customer_id", "customer_name", "segment")}
        for row in customer_rows
    ]
    customers_table = pa.Table.from_pylist(
        customer_rows_clean,
        schema=pa.schema(
            [
                ("customer_id", pa.string()),
                ("customer_name", pa.string()),
                ("segment", pa.string()),
            ]
        ),
    )
    customers_parquet = raw_dir / "customers.parquet"
    pq.write_table(customers_table, customers_parquet)

    con = duckdb.connect(":memory:")
    sales_sql = str(sales_parquet).replace("'", "''")
    customers_sql = str(customers_parquet).replace("'", "''")
    con.execute(f"CREATE VIEW raw_sales AS SELECT * FROM read_parquet('{sales_sql}')")
    con.execute(f"CREATE VIEW raw_customers AS SELECT * FROM read_parquet('{customers_sql}')")
    row_count, total_row = con.execute(
        "SELECT COUNT(*), CAST(SUM(quantity * unit_price) AS DECIMAL(12, 2)) FROM raw_sales"
    ).fetchone()
    expected_total = sum(
        Decimal(row["quantity"]) * Decimal(row["unit_price"]) for row in normalized
    )
    assert row_count == len(normalized)
    assert total_row == expected_total, (total_row, expected_total)

    daily_parquet = marts_dir / "daily_region_revenue.parquet"
    con.execute(
        """
        COPY (
            SELECT s.order_date, s.region, c.segment,
                   SUM(s.quantity) AS units,
                   CAST(SUM(s.quantity * s.unit_price) AS DECIMAL(12, 2)) AS revenue
            FROM raw_sales s
            JOIN raw_customers c USING (customer_id)
            GROUP BY s.order_date, s.region, c.segment
            ORDER BY s.order_date, s.region, c.segment
        ) TO ? (FORMAT PARQUET)
        """,
        [str(daily_parquet)],
    )
    customer_parquet = marts_dir / "customer_revenue.parquet"
    con.execute(
        """
        COPY (
            SELECT s.customer_id, c.customer_name, c.segment,
                   COUNT(*) AS orders,
                   CAST(SUM(s.quantity * s.unit_price) AS DECIMAL(12, 2)) AS revenue
            FROM raw_sales s
            JOIN raw_customers c USING (customer_id)
            GROUP BY s.customer_id, c.customer_name, c.segment
            ORDER BY revenue DESC, s.customer_id
        ) TO ? (FORMAT PARQUET)
        """,
        [str(customer_parquet)],
    )
    daily_rows = con.execute(
        "SELECT COUNT(*), CAST(SUM(revenue) AS DECIMAL(12, 2)) FROM read_parquet(?)",
        [str(daily_parquet)],
    ).fetchone()
    assert daily_rows[1] == expected_total
    customer_total = con.execute(
        "SELECT CAST(SUM(revenue) AS DECIMAL(12, 2)) FROM read_parquet(?)",
        [str(customer_parquet)],
    ).fetchone()[0]
    assert customer_total == expected_total
    con.close()

    report = {
        "ok": True,
        "stages": ["extract", "quality", "raw_parquet", "duckdb_marts", "report"],
        "rows": len(normalized),
        "customers": len(customer_rows_clean),
        "total_revenue": str(expected_total),
        "marts": {
            "daily_region_revenue": {"path": str(daily_parquet), "rows": daily_rows[0]},
            "customer_revenue": {"path": str(customer_parquet), "rows": len(customer_rows_clean)},
        },
    }
    report_path = args.out_dir / "report.json"
    report_path.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({**report, "report": str(report_path)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
