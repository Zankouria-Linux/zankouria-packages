#!/usr/bin/env python3
"""Local data quality checks for the small sales fixture (stdlib only)."""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

REQUIRED_COLUMNS = (
    "order_id",
    "order_date",
    "customer_id",
    "product",
    "region",
    "quantity",
    "unit_price",
)
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _parse_date(value: str) -> str:
    if not DATE_RE.fullmatch(value):
        raise ValueError(f"invalid date format: {value!r}")
    date.fromisoformat(value)
    return value


def _parse_decimal(row: dict[str, str], field: str) -> Decimal:
    raw = row.get(field, "")
    if raw is None or raw.strip() == "":
        raise ValueError(f"{field} is empty")
    try:
        return Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{field} is not numeric: {raw!r}") from exc


def load_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        columns = tuple(reader.fieldnames or ())
        rows = [dict(row) for row in reader]
    return list(columns), rows


def validate_sales(
    columns: list[str],
    rows: list[dict[str, str]],
    customers: set[str] | None = None,
) -> tuple[list[str], list[dict[str, str]]]:
    """Return (errors, normalized_rows); never raises on bad fixture data."""
    errors: list[str] = []
    missing = [col for col in REQUIRED_COLUMNS if col not in columns]
    if missing:
        return [f"missing columns: {', '.join(missing)}"], []
    if not rows:
        return ["fixture has no rows"], []
    normalized: list[dict[str, str]] = []
    seen_orders: set[str] = set()
    for index, row in enumerate(rows, start=2):
        order_id = (row.get("order_id") or "").strip()
        if not order_id:
            errors.append(f"line {index}: empty order_id")
        elif order_id in seen_orders:
            errors.append(f"line {index}: duplicate order_id {order_id}")
        else:
            seen_orders.add(order_id)
        try:
            _parse_date((row.get("order_date") or "").strip())
        except ValueError as exc:
            errors.append(f"line {index}: {exc}")
        customer_id = (row.get("customer_id") or "").strip()
        if not customer_id:
            errors.append(f"line {index}: empty customer_id")
        elif customers is not None and customer_id not in customers:
            errors.append(f"line {index}: unknown customer_id {customer_id}")
        for field in ("product", "region"):
            if not (row.get(field) or "").strip():
                errors.append(f"line {index}: empty {field}")
        try:
            quantity = _parse_decimal(row, "quantity")
            if quantity <= 0 or quantity != quantity.to_integral_value():
                errors.append(f"line {index}: quantity must be a positive integer, got {quantity}")
        except ValueError as exc:
            errors.append(f"line {index}: {exc}")
        try:
            unit_price = _parse_decimal(row, "unit_price")
            if unit_price < 0:
                errors.append(f"line {index}: unit_price must be >= 0, got {unit_price}")
        except ValueError as exc:
            errors.append(f"line {index}: {exc}")
        normalized.append({key: (row.get(key) or "").strip() for key in REQUIRED_COLUMNS})
    return errors, normalized


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path(__file__).resolve().parent / "fixtures"
    parser.add_argument("--sales", type=Path, default=base / "sales.csv")
    parser.add_argument("--customers", type=Path, default=base / "customers.csv")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)

    customer_columns, customer_rows = load_csv(args.customers)
    if "customer_id" not in customer_columns:
        print(json.dumps({"ok": False, "errors": ["customers: missing customer_id"]}))
        return 1
    customer_ids = {(row.get("customer_id") or "").strip() for row in customer_rows}
    columns, rows = load_csv(args.sales)
    errors, normalized = validate_sales(columns, rows, customer_ids)
    payload = {
        "ok": not errors,
        "rows": len(rows),
        "customers": len(customer_ids),
        "errors": errors,
        "sales_fixture": str(args.sales),
    }
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(payload, sort_keys=True))
    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
