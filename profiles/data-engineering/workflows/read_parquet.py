#!/usr/bin/env python3
"""Workflow 1: write and read a small Parquet fixture with PyArrow (optional Polars/Pandas)."""

from __future__ import annotations

import argparse
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.csv as pacsv
import pyarrow.parquet as pq


def expected_total(sales_csv: Path) -> tuple[int, Decimal]:
    with sales_csv.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    total = sum(Decimal(row["quantity"]) * Decimal(row["unit_price"]) for row in rows)
    return len(rows), total


def main(argv: list[str] | None = None) -> int:
    base = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sales", type=Path, default=base / "fixtures" / "sales.csv")
    parser.add_argument("--out-dir", type=Path, default=base / "output" / "parquet")
    args = parser.parse_args(argv)
    args.out_dir.mkdir(parents=True, exist_ok=True)

    table = pacsv.read_csv(args.sales)
    revenue = pc.cast(
        pc.multiply(
            pc.cast(table["quantity"], pa.decimal128(19, 0)),
            pc.cast(table["unit_price"], pa.decimal128(12, 2)),
        ),
        pa.decimal128(24, 2),
    )
    table = table.append_column("revenue", revenue)
    parquet_path = args.out_dir / "sales.parquet"
    pq.write_table(table, parquet_path)

    read_back = pq.read_table(parquet_path)
    row_count, total = expected_total(args.sales)
    assert read_back.num_rows == row_count, (read_back.num_rows, row_count)
    assert read_back.column_names == [
        "order_id", "order_date", "customer_id", "product", "region",
        "quantity", "unit_price", "revenue",
    ]
    arrow_total = sum(read_back["revenue"].to_pylist(), Decimal("0"))
    assert arrow_total == total, (arrow_total, total)

    readers = ["pyarrow"]
    summary = {
        "pyarrow_version": pa.__version__,
        "parquet_bytes": parquet_path.stat().st_size,
        "rows": row_count,
        "total_revenue": str(total),
    }
    try:
        import polars as pl

        pl_df = pl.read_parquet(parquet_path)
        assert pl_df.height == row_count
        readers.append("polars")
        summary["polars_version"] = pl.__version__
    except ImportError:
        pass
    try:
        import pandas as pd

        pd_df = pd.read_parquet(parquet_path)
        assert len(pd_df) == row_count
        readers.append("pandas")
        summary["pandas_version"] = pd.__version__
    except ImportError:
        pass

    summary["readers"] = readers
    summary["output"] = str(parquet_path)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
