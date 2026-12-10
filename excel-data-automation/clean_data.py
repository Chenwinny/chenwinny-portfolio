#!/usr/bin/env python3
"""
clean_data.py — Excel / CSV data-cleaning automation (pandas + openpyxl)

Takes a messy sales-orders spreadsheet and produces:
  * a cleaned, standardized table (deduplicated, dates normalized to ISO,
    names title-cased and split into first/last name, categories standardized,
    prices parsed to numbers, missing values repaired where a safe rule exists)
  * a Summary sheet: revenue by category and by month (Completed orders)
  * a cleaned CSV copy

Usage:
    python clean_data.py [input.xlsx|input.csv] [output.xlsx]

Defaults: input = sample_messy_orders.xlsx, output = cleaned_orders.xlsx
(the CSV is written next to the output file with the same base name).
"""

import re
import sys
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

CATEGORY_FIXES = {
    "home and kitchen": "Home & Kitchen",
    "home & kitchen": "Home & Kitchen",
}


def parse_price(value):
    """'$1,299.00' / ' 45.5 ' / 12 -> float; blank -> NaN."""
    if pd.isna(value):
        return float("nan")
    if isinstance(value, (int, float)):
        return float(value)
    text = re.sub(r"[$,\s]", "", str(value))
    try:
        return float(text)
    except ValueError:
        return float("nan")


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip() for c in df.columns]

    # 1) Trim whitespace in every text cell
    for col in df.select_dtypes(include="object").columns:
        df[col] = df[col].apply(lambda v: v.strip() if isinstance(v, str) else v)

    # 2) Drop exact duplicate rows, then de-duplicate by Order ID (keep first)
    df = df.drop_duplicates()
    df = df.drop_duplicates(subset=["Order ID"], keep="first")

    # 3) Normalize dates from mixed formats to ISO (YYYY-MM-DD).
    #    Dotted dates are read day-first (European style: 27.03.2026 ->
    #    2026-03-27), matching the free online CSV cleaner; pandas on its
    #    own would read 03.04.2026 month-first (2026-03-04). Anything that
    #    is not a dotted date falls through to pandas' mixed parser.
    def _dotted_date(value):
        if not isinstance(value, str):
            return None
        s = value.strip()
        m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$", s)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= d <= 31 and 1 <= mo <= 12:
                try:
                    return pd.Timestamp(year=y, month=mo, day=d)
                except ValueError:
                    pass
            return pd.NaT
        m = re.match(r"^(\d{4})\.(\d{1,2})\.(\d{1,2})$", s)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= mo <= 12 and 1 <= d <= 31:
                try:
                    return pd.Timestamp(year=y, month=mo, day=d)
                except ValueError:
                    pass
            return pd.NaT
        return None

    dotted = df["Order Date"].apply(_dotted_date)
    parsed = pd.to_datetime(df["Order Date"].where(dotted.isna()),
                            format="mixed", dayfirst=False, errors="coerce")
    df["Order Date"] = pd.to_datetime(dotted.fillna(parsed))
    df = df.dropna(subset=["Order Date"])
    df["Order Date"] = df["Order Date"].dt.strftime("%Y-%m-%d")

    # 4) Standardize people fields
    df["Customer"] = df["Customer"].astype(str).str.title()
    df["Email"] = df["Email"].fillna("").astype(str).str.lower()

    # 4b) Split full names into First / Last name (last space wins, so
    #     middle names stay with the first name; a single word keeps an
    #     empty last name). Mirrors the free online CSV cleaner.
    def _split_name(value):
        parts = str(value).strip().rsplit(" ", 1)
        return (parts[0], parts[1]) if len(parts) == 2 else (parts[0], "")
    split = df["Customer"].apply(_split_name)
    df["First Name"] = [p[0] for p in split]
    df["Last Name"] = [p[1] for p in split]
    df = df.drop(columns=["Customer"])

    # 5) Standardize categories (casing + known label variants)
    df["Category"] = (df["Category"].fillna("").astype(str).str.strip().str.title()
                      .replace({k.title(): v for k, v in CATEGORY_FIXES.items()}))
    # Fill a missing category from the same product's known category
    prod_cat = (df[df["Category"] != ""].drop_duplicates("Product")
                .set_index("Product")["Category"].to_dict())
    df["Category"] = df.apply(
        lambda r: prod_cat.get(r["Product"], "Uncategorized")
        if r["Category"] == "" else r["Category"], axis=1)

    # 6) Numeric fields: parse prices, repair safe gaps
    df["Unit Price"] = df["Unit Price"].apply(parse_price)
    price_by_product = df.groupby("Product")["Unit Price"].median()
    df["Unit Price"] = df.apply(
        lambda r: price_by_product.get(r["Product"])
        if pd.isna(r["Unit Price"]) else r["Unit Price"], axis=1)
    df["Qty"] = pd.to_numeric(df["Qty"], errors="coerce").fillna(1).astype(int)
    df["Unit Price"] = df["Unit Price"].round(2)

    # 7) Derived total + tidy ordering
    df["Total"] = (df["Qty"] * df["Unit Price"]).round(2)
    df = df.sort_values(["Order Date", "Order ID"]).reset_index(drop=True)
    return df[["Order ID", "Order Date", "First Name", "Last Name", "Email",
               "Product", "Category", "Qty", "Unit Price", "Total", "Status"]]


def summarize(df: pd.DataFrame) -> dict:
    done = df[df["Status"] == "Completed"]
    by_cat = (done.groupby("Category")
              .agg(Orders=("Order ID", "count"), Revenue=("Total", "sum"))
              .sort_values("Revenue", ascending=False).reset_index())
    by_month = (done.assign(Month=done["Order Date"].str[:7])
                .groupby("Month")
                .agg(Orders=("Order ID", "count"), Revenue=("Total", "sum"))
                .reset_index())
    return {"by_category": by_cat, "by_month": by_month,
            "total_orders": len(df), "completed_orders": len(done),
            "total_revenue": round(done["Total"].sum(), 2)}


def write_workbook(df: pd.DataFrame, summary: dict, out_path: Path) -> None:
    header_fill = PatternFill("solid", fgColor="1F4E79")
    header_font = Font(bold=True, color="FFFFFF")
    title_font = Font(bold=True, size=13, color="1F4E79")

    with pd.ExcelWriter(out_path, engine="openpyxl") as writer:
        df.to_excel(writer, sheet_name="Clean Data", index=False)
        ws = writer.sheets["Clean Data"]
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        ws.freeze_panes = "A2"
        widths = [10, 12, 12, 12, 26, 22, 16, 6, 12, 12, 11]
        for i, w in enumerate(widths, start=1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for row in ws.iter_rows(min_row=2, min_col=9, max_col=10):
            for cell in row:
                cell.number_format = '"$"#,##0.00'

        # Summary sheet, written manually for titles + two tables
        sws = writer.book.create_sheet("Summary")
        sws["A1"] = "Sales Summary (Completed orders only)"
        sws["A1"].font = title_font
        sws["A3"] = f"Total orders (cleaned): {summary['total_orders']}"
        sws["A4"] = f"Completed orders: {summary['completed_orders']}"
        sws["A5"] = f"Total revenue: ${summary['total_revenue']:,.2f}"

        def put_table(start_row, title, table):
            sws.cell(row=start_row, column=1, value=title).font = Font(bold=True, size=11)
            for j, col in enumerate(table.columns, start=1):
                c = sws.cell(row=start_row + 1, column=j, value=col)
                c.fill = header_fill
                c.font = header_font
            for i, (_, r) in enumerate(table.iterrows()):
                for j, col in enumerate(table.columns, start=1):
                    c = sws.cell(row=start_row + 2 + i, column=j, value=r[col])
                    if col == "Revenue":
                        c.number_format = '"$"#,##0.00'
            return start_row + 2 + len(table) + 1

        nxt = put_table(7, "Revenue by Category", summary["by_category"])
        put_table(nxt + 1, "Revenue by Month", summary["by_month"])
        for col, w in zip("ABC", (22, 12, 14)):
            sws.column_dimensions[col].width = w


def main() -> int:
    base = Path(__file__).resolve().parent
    in_path = Path(sys.argv[1]) if len(sys.argv) > 1 else base / "sample_messy_orders.xlsx"
    out_path = Path(sys.argv[2]) if len(sys.argv) > 2 else base / "cleaned_orders.xlsx"

    raw = (pd.read_csv(in_path) if in_path.suffix.lower() == ".csv"
           else pd.read_excel(in_path))
    n_in = len(raw)
    cleaned = clean(raw)
    summary = summarize(cleaned)

    write_workbook(cleaned, summary, out_path)
    cleaned.to_csv(out_path.with_suffix(".csv"), index=False)

    print(f"Input rows:  {n_in}")
    print(f"Output rows: {len(cleaned)}  (removed {n_in - len(cleaned)} duplicate/invalid)")
    print(f"Completed orders: {summary['completed_orders']}   "
          f"Total revenue: ${summary['total_revenue']:,.2f}")
    print(f"Wrote: {out_path}  +  {out_path.with_suffix('.csv')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
