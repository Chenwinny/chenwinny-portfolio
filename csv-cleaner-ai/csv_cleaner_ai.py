#!/usr/bin/env python3
"""Clean messy CSV files and optionally explain the results using xAI Grok.

This tool uses only the Python standard library (Python 3.10+). Without an
``XAI_API_KEY`` environment variable (or with ``--no-ai``), it runs completely
offline and prints a structured cleaning report.
"""

from __future__ import annotations

import argparse
import csv
import dataclasses
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Sequence

XAI_CHAT_COMPLETIONS_URL = "https://api.x.ai/v1/chat/completions"
DEFAULT_MODEL = "grok-4"
DEFAULT_TIMEOUT = 60
VERSION = "1.0.0"

_CAMEL_BOUNDARY_1 = re.compile(r"([a-z0-9])([A-Z])")
_CAMEL_BOUNDARY_2 = re.compile(r"([A-Z]+)([A-Z][a-z])")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")

_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_YMD_SEP_RE = re.compile(r"^(\d{4})([/.])(\d{1,2})\2(\d{1,2})$")
_DMY_MDY_RE = re.compile(r"^(\d{1,2})([/\-.])(\d{1,2})\2(\d{2}|\d{4})$")
_NAMED_DATE_FORMATS = (
    "%b %d, %Y",
    "%B %d, %Y",
    "%b %d %Y",
    "%B %d %Y",
    "%d %b %Y",
    "%d %B %Y",
    "%d %b, %Y",
    "%d %B, %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
    "%b-%d-%Y",
    "%B-%d-%Y",
)

_DATE_HEADER_HINTS = ("date", "dob", "day", "ordered", "created", "updated")

_CURRENCY_SYMBOLS = r"[$€£¥₹¢]"
_CURRENCY_CODES = r"(?:USD|EUR|GBP|JPY|CAD|AUD|CNY|CHF|INR|MXN|BRL|KRW|SGD|HKD)"
_NUMBER_BODY = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?|\.\d+"

# Matches plain numbers, thousand-separated numbers, currency-prefixed/suffixed
# amounts, optional +/- signs, and accounting parentheses such as ($120.00).
_CURRENCY_RE = re.compile(
    rf"""
    ^\s*
    (?P<open_paren>\()?\s*
    (?P<sign1>[+-])?\s*
    (?:(?P<pre_code>{_CURRENCY_CODES})\s+)?
    (?P<pre_sym>{_CURRENCY_SYMBOLS})?\s*
    (?P<sign2>[+-])?\s*
    (?P<num>{_NUMBER_BODY})\s*
    (?P<post_sym>{_CURRENCY_SYMBOLS})?\s*
    (?:\s+(?P<post_code>{_CURRENCY_CODES}))?\s*
    (?P<close_paren>\))?
    \s*$
    """,
    re.VERBOSE | re.IGNORECASE,
)


@dataclasses.dataclass
class CleaningReport:
    """Summary statistics produced by cleaning a CSV dataset."""

    input_path: str
    output_path: str | None
    original_rows: int
    cleaned_rows: int
    original_headers: list[str]
    cleaned_headers: list[str]
    headers_renamed: int
    whitespace_trimmed: int
    empty_rows_dropped: int
    duplicate_rows_dropped: int
    dates_normalized: int
    currency_cells_cleaned: int
    date_columns: list[str]
    currency_columns: list[str]
    date_order: str

    def to_dict(self) -> dict[str, Any]:
        """Return a JSON-serializable dictionary representation."""
        return dataclasses.asdict(self)

    def format_text(self) -> str:
        """Render a human-readable cleaning summary."""
        lines = [
            "CSV Cleaning Report",
            "-------------------",
            f"Input:                  {self.input_path}",
            f"Output:                 {self.output_path or '(dry run - not written)'}",
            f"Original rows:          {self.original_rows}",
            f"Cleaned rows:           {self.cleaned_rows}",
            f"Empty rows dropped:     {self.empty_rows_dropped}",
            f"Duplicate rows dropped: {self.duplicate_rows_dropped}",
            f"Headers normalized:     {self.headers_renamed} of {len(self.cleaned_headers)}",
            f"Whitespace trimmed:     {self.whitespace_trimmed} cells",
            f"Dates normalized:       {self.dates_normalized} cells (order={self.date_order})",
            f"Currency cleaned:       {self.currency_cells_cleaned} cells",
        ]
        if self.date_columns:
            lines.append(f"Date columns:           {', '.join(self.date_columns)}")
        if self.currency_columns:
            lines.append(f"Numeric/currency cols:  {', '.join(self.currency_columns)}")
        if self.headers_renamed:
            lines.append("Header mapping:")
            for old, new in zip(self.original_headers, self.cleaned_headers):
                if old != new:
                    lines.append(f"  {old!r} -> {new!r}")
        return "\n".join(lines)


def normalize_header(raw_header: str) -> str:
    """Convert an arbitrary column header into lowercase ``snake_case``.

    Handles camelCase/PascalCase boundaries, whitespace, and punctuation.
    Falls back to ``"column"`` if no alphanumeric characters remain.
    """
    text = raw_header.strip()
    text = _CAMEL_BOUNDARY_2.sub(r"\1_\2", text)
    text = _CAMEL_BOUNDARY_1.sub(r"\1_\2", text)
    text = text.lower()
    text = _NON_ALNUM.sub("_", text)
    text = text.strip("_")
    return text or "column"


def deduplicate_headers(headers: Sequence[str]) -> list[str]:
    """Ensure normalized header names are unique by appending numeric suffixes."""
    seen: dict[str, int] = {}
    unique: list[str] = []
    for name in headers:
        count = seen.get(name, 0) + 1
        seen[name] = count
        if count == 1:
            unique.append(name)
        else:
            unique.append(f"{name}_{count}")
    return unique


def _build_date(year: int, month: int, day: int) -> dt.date | None:
    """Construct a date safely, returning ``None`` for invalid calendar values."""
    try:
        return dt.date(year, month, day)
    except ValueError:
        return None


def _expand_two_digit_year(year: int) -> int:
    """Match Python's ``%y`` pivot: 00-68 -> 2000-2068, 69-99 -> 1969-1999."""
    if year < 100:
        return 2000 + year if year <= 68 else 1900 + year
    return year


def try_parse_date(value: str, date_order: str = "mdy") -> tuple[str | None, bool]:
    """Parse common date strings and return ``(iso_date, was_already_iso)``.

    Returns ``(None, False)`` when ``value`` is not a recognized date format.
    Datetime strings containing a time component are intentionally left alone.
    """
    text = value.strip()
    if not text:
        return None, False

    iso_match = _ISO_DATE_RE.match(text)
    if iso_match:
        year, month, day = map(int, iso_match.groups())
        parsed = _build_date(year, month, day)
        return (parsed.isoformat(), True) if parsed else (None, False)

    ymd_match = _YMD_SEP_RE.match(text)
    if ymd_match:
        year = int(ymd_match.group(1))
        month = int(ymd_match.group(3))
        day = int(ymd_match.group(4))
        parsed = _build_date(year, month, day)
        return (parsed.isoformat(), False) if parsed else (None, False)

    dmy_mdy_match = _DMY_MDY_RE.match(text)
    if dmy_mdy_match:
        first = int(dmy_mdy_match.group(1))
        second = int(dmy_mdy_match.group(3))
        raw_year = dmy_mdy_match.group(4)
        year = _expand_two_digit_year(int(raw_year))

        if first > 12 and second <= 12:
            day, month = first, second
        elif second > 12 and first <= 12:
            month, day = first, second
        elif date_order == "dmy":
            day, month = first, second
        else:
            month, day = first, second

        parsed = _build_date(year, month, day)
        return (parsed.isoformat(), False) if parsed else (None, False)

    # Collapse internal whitespace before checking month-name formats.
    compact = re.sub(r"\s+", " ", text)
    for fmt in _NAMED_DATE_FORMATS:
        try:
            parsed = dt.datetime.strptime(compact, fmt).date()
            return parsed.isoformat(), False
        except ValueError:
            continue

    return None, False


def parse_currency_number(value: str) -> str | None:
    """Strip currency symbols and thousand separators from a numeric value.

    Returns the normalized numeric string (e.g., ``"$1,250.00"`` -> ``"1250.00"``,
    ``"($120.00)"`` -> ``"-120.00"``) or ``None`` if ``value`` does not match a
    supported numeric or currency pattern.
    """
    text = value.strip()
    if not text:
        return None

    match = _CURRENCY_RE.match(text)
    if not match:
        return None

    open_paren = bool(match.group("open_paren"))
    close_paren = bool(match.group("close_paren"))
    if open_paren != close_paren:
        return None

    sign1 = match.group("sign1")
    sign2 = match.group("sign2")
    if sign1 and sign2:
        return None

    if match.group("pre_sym") and match.group("post_sym"):
        return None
    if match.group("pre_code") and match.group("post_code"):
        return None

    sign = sign1 or sign2 or ""
    if open_paren:
        # Accounting parentheses indicate negative unless already negated.
        sign = "" if sign == "-" else "-"
    elif sign == "+":
        sign = ""

    raw_number = match.group("num").replace(",", "")
    if raw_number.startswith("."):
        raw_number = "0" + raw_number

    return f"{sign}{raw_number}"


def _detect_date_columns(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    date_order: str,
) -> list[int]:
    """Identify column indexes where values predominantly look like dates."""
    date_cols: list[int] = []
    for col_idx, header in enumerate(headers):
        values = [row[col_idx] for row in rows if row[col_idx] != ""]
        if not values:
            continue
        parsed_count = sum(1 for v in values if try_parse_date(v, date_order)[0] is not None)
        ratio = parsed_count / len(values)
        has_hint = any(hint in header for hint in _DATE_HEADER_HINTS)
        threshold = 0.5 if has_hint else 0.6
        if parsed_count >= 1 and ratio >= threshold:
            date_cols.append(col_idx)
    return date_cols


def _detect_currency_columns(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    excluded_cols: set[int],
) -> list[int]:
    """Identify column indexes that predominantly contain numbers or currency."""
    numeric_cols: list[int] = []
    for col_idx in range(len(headers)):
        if col_idx in excluded_cols:
            continue
        values = [row[col_idx] for row in rows if row[col_idx] != ""]
        if not values:
            continue
        matched = sum(1 for v in values if parse_currency_number(v) is not None)
        if matched >= 1 and (matched / len(values)) >= 0.6:
            numeric_cols.append(col_idx)
    return numeric_cols


def clean_rows(
    raw_headers: Sequence[str],
    raw_rows: Sequence[Sequence[str]],
    *,
    input_path: str = "<memory>",
    output_path: str | None = None,
    date_order: str = "mdy",
) -> tuple[list[str], list[list[str]], CleaningReport]:
    """Clean CSV headers and rows in memory and return data plus a report.

    Processing order:
    1. Normalize and deduplicate headers to ``snake_case``.
    2. Normalize row widths (pad short rows, extend headers for wide rows).
    3. Drop fully-empty rows.
    4. Trim leading/trailing whitespace from all remaining cells.
    5. Detect date columns and normalize common date formats to ISO ``YYYY-MM-DD``.
    6. Detect numeric/currency columns and strip symbols/thousand separators.
    7. Drop exact duplicate rows (preserving first occurrence order).
    """
    if date_order not in ("mdy", "dmy"):
        raise ValueError(f"Unsupported date_order: {date_order!r}. Use 'mdy' or 'dmy'.")

    original_headers = list(raw_headers)
    max_width = len(original_headers)
    for row in raw_rows:
        if len(row) > max_width:
            max_width = len(row)

    while len(original_headers) < max_width:
        original_headers.append(f"extra_column_{len(original_headers) + 1}")

    normalized = [normalize_header(h) for h in original_headers]
    cleaned_headers = deduplicate_headers(normalized)
    headers_renamed = sum(1 for old, new in zip(original_headers, cleaned_headers) if old != new)

    original_row_count = len(raw_rows)
    empty_rows_dropped = 0
    whitespace_trimmed = 0
    trimmed_rows: list[list[str]] = []

    for row in raw_rows:
        padded = list(row) + [""] * (max_width - len(row))
        if all(cell.strip() == "" for cell in padded):
            empty_rows_dropped += 1
            continue
        cleaned_row: list[str] = []
        for cell in padded:
            stripped = cell.strip()
            if stripped != cell:
                whitespace_trimmed += 1
            cleaned_row.append(stripped)
        trimmed_rows.append(cleaned_row)

    date_col_indexes = _detect_date_columns(cleaned_headers, trimmed_rows, date_order)
    date_col_set = set(date_col_indexes)
    currency_col_indexes = _detect_currency_columns(cleaned_headers, trimmed_rows, date_col_set)

    dates_normalized = 0
    for col_idx in date_col_indexes:
        for row in trimmed_rows:
            value = row[col_idx]
            if not value:
                continue
            iso_value, already_iso = try_parse_date(value, date_order)
            if iso_value is not None and not already_iso:
                row[col_idx] = iso_value
                dates_normalized += 1

    currency_cells_cleaned = 0
    for col_idx in currency_col_indexes:
        for row in trimmed_rows:
            value = row[col_idx]
            if not value:
                continue
            cleaned_num = parse_currency_number(value)
            if cleaned_num is not None and cleaned_num != value:
                row[col_idx] = cleaned_num
                currency_cells_cleaned += 1

    seen_rows: set[tuple[str, ...]] = set()
    deduped_rows: list[list[str]] = []
    duplicate_rows_dropped = 0
    for row in trimmed_rows:
        key = tuple(row)
        if key in seen_rows:
            duplicate_rows_dropped += 1
            continue
        seen_rows.add(key)
        deduped_rows.append(row)

    report = CleaningReport(
        input_path=input_path,
        output_path=output_path,
        original_rows=original_row_count,
        cleaned_rows=len(deduped_rows),
        original_headers=original_headers,
        cleaned_headers=cleaned_headers,
        headers_renamed=headers_renamed,
        whitespace_trimmed=whitespace_trimmed,
        empty_rows_dropped=empty_rows_dropped,
        duplicate_rows_dropped=duplicate_rows_dropped,
        dates_normalized=dates_normalized,
        currency_cells_cleaned=currency_cells_cleaned,
        date_columns=[cleaned_headers[i] for i in date_col_indexes],
        currency_columns=[cleaned_headers[i] for i in currency_col_indexes],
        date_order=date_order,
    )
    return cleaned_headers, deduped_rows, report


def read_csv_file(path: Path, delimiter: str = ",") -> tuple[list[str], list[list[str]]]:
    """Read a CSV file (stripping UTF-8 BOM if present) into headers and rows."""
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter)
        try:
            headers = next(reader)
        except StopIteration as exc:
            raise ValueError(f"Input CSV file is empty: {path}") from exc
        rows = [row for row in reader]
    return headers, rows


def write_csv_file(
    path: Path,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    delimiter: str = ",",
) -> None:
    """Write cleaned headers and rows to a UTF-8 CSV file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow(headers)
        writer.writerows(rows)


def build_ai_prompt(
    report: CleaningReport,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    sample_size: int = 5,
) -> str:
    """Create a concise prompt summarizing the cleaning report and sample rows."""
    sample_rows = [dict(zip(headers, row)) for row in rows[:sample_size]]
    payload = {
        "report": report.to_dict(),
        "sample_rows": sample_rows,
    }
    return (
        "You are a concise data engineering assistant. Explain this CSV dataset and "
        "its automated cleaning report in plain English.\n"
        "Include:\n"
        "1. A brief overview of what the dataset contains.\n"
        "2. Key data quality issues that were cleaned (citing counts).\n"
        "3. 2-3 practical follow-up checks (for example: mixed currencies, outliers, "
        "ambiguous dates, or missing keys).\n\n"
        "Cleaning report and first sample rows (JSON):\n"
        f"{json.dumps(payload, indent=2)}"
    )


def explain_with_grok(
    report: CleaningReport,
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    model: str = DEFAULT_MODEL,
    timeout: int = DEFAULT_TIMEOUT,
    api_key: str | None = None,
) -> tuple[str | None, str | None]:
    """Request an explanation from the xAI Grok API.

    The API key is read exclusively from the ``XAI_API_KEY`` environment variable
    when ``api_key`` is not explicitly passed (for example, in unit tests).
    Returns ``(explanation, error_message)``.
    """
    key = (api_key if api_key is not None else os.environ.get("XAI_API_KEY", "")).strip()
    if not key:
        return None, "XAI_API_KEY is not set."

    body = json.dumps(
        {
            "model": model,
            "temperature": 0.2,
            "messages": [
                {
                    "role": "system",
                    "content": "You explain CSV cleaning reports clearly and concisely.",
                },
                {
                    "role": "user",
                    "content": build_ai_prompt(report, headers, rows),
                },
            ],
        }
    ).encode("utf-8")

    request = urllib.request.Request(
        XAI_CHAT_COMPLETIONS_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {key}",
            "Content-Type": "application/json",
            "User-Agent": f"csv-cleaner-ai/{VERSION}",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_text = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace").strip()
        except OSError:
            detail = ""
        snippet = f": {detail[:200]}" if detail else ""
        return None, f"xAI API returned HTTP {exc.code}{snippet}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return None, f"xAI API request failed: {exc}"

    try:
        data = json.loads(raw_text)
        content = data["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        return None, f"Unexpected xAI API response format: {exc}"

    if not isinstance(content, str) or not content.strip():
        return None, "xAI API returned an empty explanation."

    return content.strip(), None


def default_output_path(input_path: Path) -> Path:
    """Derive the default output filename next to the input CSV."""
    suffix = input_path.suffix or ".csv"
    return input_path.with_name(f"{input_path.stem}.cleaned{suffix}")


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(
        prog="csv-cleaner-ai",
        description=(
            "Clean messy CSV files offline using only the Python standard library, "
            "with optional dataset/report explanations via the xAI Grok API."
        ),
    )
    parser.add_argument("input", help="Path to the input CSV file.")
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Path for the cleaned CSV output (default: <input>.cleaned.csv). Use '-' for stdout.",
    )
    parser.add_argument(
        "--no-ai",
        action="store_true",
        help="Skip the xAI Grok explanation even if XAI_API_KEY is set.",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"xAI model name for AI explanations (default: {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--date-order",
        choices=("mdy", "dmy"),
        default="mdy",
        help="Order used to disambiguate slash/dash dates like 04/05/2025 (default: mdy).",
    )
    parser.add_argument(
        "--delimiter",
        default=",",
        help="Field delimiter for input and output CSV files (default: ',').",
    )
    parser.add_argument(
        "--json-report",
        action="store_true",
        help="Print the cleaning report as JSON instead of plain text.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Analyze and print the report without writing an output CSV file.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        help=f"HTTP timeout in seconds for xAI API requests (default: {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {VERSION}",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point."""
    args = parse_args(argv)

    if len(args.delimiter) != 1:
        print("Error: --delimiter must be a single character.", file=sys.stderr)
        return 2

    input_path = Path(args.input)
    if not input_path.is_file():
        print(f"Error: input file not found: {input_path}", file=sys.stderr)
        return 2

    write_to_stdout = args.output == "-" and not args.dry_run
    output_path_str: str | None
    output_path: Path | None = None
    if args.dry_run:
        output_path_str = None
    elif write_to_stdout:
        output_path_str = "-"
    else:
        output_path = Path(args.output) if args.output else default_output_path(input_path)
        output_path_str = str(output_path)

    try:
        raw_headers, raw_rows = read_csv_file(input_path, delimiter=args.delimiter)
    except (OSError, csv.Error, UnicodeDecodeError, ValueError) as exc:
        print(f"Error reading CSV: {exc}", file=sys.stderr)
        return 1

    cleaned_headers, cleaned_rows, report = clean_rows(
        raw_headers,
        raw_rows,
        input_path=str(input_path),
        output_path=output_path_str,
        date_order=args.date_order,
    )

    if write_to_stdout:
        writer = csv.writer(sys.stdout, delimiter=args.delimiter, lineterminator="\n")
        writer.writerow(cleaned_headers)
        writer.writerows(cleaned_rows)
        report_stream = sys.stderr
    else:
        if output_path is not None:
            try:
                write_csv_file(output_path, cleaned_headers, cleaned_rows, delimiter=args.delimiter)
            except OSError as exc:
                print(f"Error writing CSV: {exc}", file=sys.stderr)
                return 1
        report_stream = sys.stdout

    has_api_key = bool(os.environ.get("XAI_API_KEY", "").strip())
    ai_explanation: str | None = None
    ai_error: str | None = None
    ai_note: str | None = None

    if args.no_ai:
        ai_note = "AI explanation skipped (--no-ai)."
    elif not has_api_key:
        ai_note = "AI explanation skipped (set XAI_API_KEY to enable xAI Grok insights)."
    else:
        ai_explanation, ai_error = explain_with_grok(
            report,
            cleaned_headers,
            cleaned_rows,
            model=args.model,
            timeout=args.timeout,
        )

    if args.json_report:
        payload: dict[str, Any] = {"report": report.to_dict()}
        if ai_explanation is not None:
            payload["ai_explanation"] = ai_explanation
            payload["ai_model"] = args.model
        if ai_error is not None:
            payload["ai_error"] = ai_error
        if ai_note is not None:
            payload["ai_note"] = ai_note
        print(json.dumps(payload, indent=2), file=report_stream)
    else:
        print(report.format_text(), file=report_stream)
        if ai_explanation is not None:
            print(f"\nAI Explanation ({args.model})\n" + "-" * (18 + len(args.model)), file=report_stream)
            print(ai_explanation, file=report_stream)
        elif ai_error is not None:
            print(f"\nAI Explanation error: {ai_error}", file=sys.stderr)
        elif ai_note is not None:
            print(f"\n{ai_note}", file=report_stream)

    return 1 if ai_error is not None else 0


if __name__ == "__main__":
    raise SystemExit(main())
