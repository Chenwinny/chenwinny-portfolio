# csv-cleaner-ai

A small, zero-dependency Python CLI tool that cleans messy CSV files offline and can optionally explain the dataset and cleaning report using the xAI Grok API.

![csv-cleaner-ai cleaning report](https://mindstudio.is-a.dev/assets/csv-cleaner-ai-demo.png)

## What It Does

`csv_cleaner_ai.py` takes a CSV file, applies deterministic cleanup steps using only the Python standard library (Python 3.10+), writes a clean CSV, and prints a structured cleaning report:

1. **Header normalization** — converts headers to lowercase `snake_case` (handles spaces, `camelCase`, `PascalCase`, punctuation, empty headers, and deduplicates colliding names).
2. **Ragged row handling** — pads short rows with empty strings and extends headers if a row has extra fields.
3. **Empty row removal** — drops rows that contain only empty cells or whitespace.
4. **Whitespace trimming** — trims leading and trailing whitespace from every cell.
5. **Date normalization** — detects date-like columns and converts common date formats (`MM/DD/YYYY`, `DD/MM/YYYY`, `YYYY/MM/DD`, `YYYY.MM.DD`, `Jan 22, 2025`, `3 March 2025`, 2-digit years, etc.) to ISO `YYYY-MM-DD`.
6. **Currency & numeric cleanup** — detects numeric/currency-looking columns and strips currency symbols (`$`, `€`, `£`, `¥`, `₹`, `¢`), adjacent ISO currency codes (`USD`, `EUR`, `GBP`, etc.), and thousand separators (`,`), while converting accounting parentheses such as `($120.00)` to `-120.00`.
7. **Exact duplicate removal** — drops duplicate rows after trimming and normalization, keeping the first occurrence order.
8. **Optional AI explanation** — when `XAI_API_KEY` is set (and `--no-ai` is not passed), sends the cleaning report summary and up to 5 sample rows to xAI's OpenAI-compatible chat completions endpoint for a plain-English summary and follow-up checks.

## Why

Spreadsheet exports and vendor CSVs routinely mix date formats, stray whitespace, duplicate rows, inconsistent headers, and formatted currency strings. Pulling in heavy dataframe dependencies or pasting raw files into a web tool is often overkill. `csv-cleaner-ai` runs anywhere Python 3.10+ is installed, works completely offline by default, and keeps AI explanations strictly opt-in via your own API key.

## Installation

No package installation or third-party dependencies are required. Clone the repository (or copy `csv_cleaner_ai.py`) and run it with Python 3.10+:

```bash
git clone <your-repo-url> csv-cleaner-ai
cd csv-cleaner-ai
python3 --version
```

Only Python standard library modules are used (`argparse`, `csv`, `dataclasses`, `datetime`, `json`, `os`, `pathlib`, `re`, `sys`, `typing`, `urllib`).

## Usage Examples

### Offline Cleaning (Sample Dataset)

```bash
python3 csv_cleaner_ai.py examples/messy_sales.csv -o examples/messy_sales.cleaned.csv --no-ai
```

Actual terminal output from running on `examples/messy_sales.csv`:

```text
CSV Cleaning Report
-------------------
Input:                  examples/messy_sales.csv
Output:                 examples/messy_sales.cleaned.csv
Original rows:          16
Cleaned rows:           12
Empty rows dropped:     2
Duplicate rows dropped: 2
Headers normalized:     7 of 7
Whitespace trimmed:     9 cells
Dates normalized:       12 cells (order=mdy)
Currency cleaned:       28 cells
Date columns:           order_date
Numeric/currency cols:  unit_price, total_amount
Header mapping:
  ' Order ID ' -> 'order_id'
  'Customer Name' -> 'customer_name'
  'OrderDate' -> 'order_date'
  'Product Category' -> 'product_category'
  'Unit Price ($)' -> 'unit_price'
  'Total Amount' -> 'total_amount'
  'Region' -> 'region'

AI explanation skipped (--no-ai).
```

Resulting `examples/messy_sales.cleaned.csv`:

```csv
order_id,customer_name,order_date,product_category,unit_price,total_amount,region
ORD-1001,Acme Supply,2025-01-15,Hardware,250.00,1250.00,West
ORD-1002,Blue Ridge Co,2025-01-18,Software,49.99,149.97,East
ORD-1003,Harbor Tech,2025-01-22,Hardware,1499.00,1499.00,North
ORD-1004,Summit Goods,2025-02-03,Accessories,19.50,97.50,South
ORD-1005,Pinecrest Lab,2025-02-14,Software,300.00,600.00,West
ORD-1006,Clearwater Inc,2025-02-25,Services,89.50,268.50,East
ORD-1007,Metro Retail,2025-03-03,Hardware,-120.00,-120.00,North
ORD-1008,Riverbend Co,2025-03-09,Accessories,14.99,149.90,South
ORD-1009,Oakfield Ltd,2025-03-19,Software,199.00,1194.00,West
ORD-1010,Valley Parts,2025-03-24,Hardware,75.50,2265.00,East
ORD-1011,Beacon Media,2025-04-02,Services,1050.00,1050.00,North
ORD-1012,Cedar Works,2025-04-08,Accessories,29.00,290.00,South
```

### Dry Run with JSON Report

```bash
python3 csv_cleaner_ai.py examples/messy_sales.csv --dry-run --json-report
```

Actual terminal output (without `XAI_API_KEY` set):

```json
{
  "report": {
    "input_path": "examples/messy_sales.csv",
    "output_path": null,
    "original_rows": 16,
    "cleaned_rows": 12,
    "original_headers": [
      " Order ID ",
      "Customer Name",
      "OrderDate",
      "Product Category",
      "Unit Price ($)",
      "Total Amount",
      "Region"
    ],
    "cleaned_headers": [
      "order_id",
      "customer_name",
      "order_date",
      "product_category",
      "unit_price",
      "total_amount",
      "region"
    ],
    "headers_renamed": 7,
    "whitespace_trimmed": 9,
    "empty_rows_dropped": 2,
    "duplicate_rows_dropped": 2,
    "dates_normalized": 12,
    "currency_cells_cleaned": 28,
    "date_columns": [
      "order_date"
    ],
    "currency_columns": [
      "unit_price",
      "total_amount"
    ],
    "date_order": "mdy"
  },
  "ai_note": "AI explanation skipped (set XAI_API_KEY to enable xAI Grok insights)."
}
```

### European Date Order and Stdin/Stdout Piping

```bash
# Prefer DD/MM/YYYY when slash/dash dates are ambiguous (e.g. 04/05/2025 -> 2025-05-04)
python3 csv_cleaner_ai.py input.csv --date-order dmy -o cleaned.csv

# Write cleaned CSV to stdout (the report goes to stderr)
python3 csv_cleaner_ai.py examples/messy_sales.csv -o - --no-ai > cleaned.csv
```

## AI Mode (Bring Your Own `XAI_API_KEY`)

AI explanations are completely optional and read the API key **only** from the `XAI_API_KEY` environment variable (no key is stored in the codebase or config files).

```bash
export XAI_API_KEY="your-key-here"
python3 csv_cleaner_ai.py examples/messy_sales.csv -o cleaned.csv
```

To pick a different xAI model:

```bash
python3 csv_cleaner_ai.py examples/messy_sales.csv --model grok-4
```

How AI mode works:
- Calls the OpenAI-compatible endpoint `https://api.x.ai/v1/chat/completions` using `urllib.request`.
- Sends the JSON cleaning report and the first 5 cleaned rows (not the entire file).
- If `XAI_API_KEY` is unset or `--no-ai` is provided, no network call is made.
- If the API returns an error or times out, the cleaned CSV is still written and the error is printed to `stderr` with a non-zero exit code.

> **Privacy note:** Do not enable AI mode on files containing sensitive personal or regulated data unless your organization permits sending sample rows to the xAI API. Use `--no-ai` to force offline mode even when `XAI_API_KEY` is present in your shell.

## Options

| Option | Default | Description |
| --- | --- | --- |
| `input` | *(required)* | Path to the input CSV file. |
| `-o`, `--output` | `<input>.cleaned.csv` | Output CSV file path. Use `-` to write cleaned CSV to `stdout` (report goes to `stderr`). |
| `--no-ai` | `false` | Skip the xAI Grok explanation even if `XAI_API_KEY` is set. |
| `--model` | `grok-4` | xAI model name used for AI explanations. |
| `--date-order` | `mdy` | Order (`mdy` or `dmy`) used to disambiguate dates like `04/05/2025`. |
| `--delimiter` | `,` | Single-character CSV delimiter for reading and writing. |
| `--json-report` | `false` | Emit the cleaning report (and AI output/note) as JSON. |
| `--dry-run` | `false` | Analyze and print the report without writing an output CSV file. |
| `--timeout` | `60` | HTTP timeout in seconds for xAI API requests. |
| `--version` | — | Print tool version and exit. |

## Running Tests

```bash
python3 -m unittest discover -s tests -v
```

Actual test output:

```text
test_cli_offline_without_key (test_cleaner.TestCsvCleanerAI.test_cli_offline_without_key) ... ok
test_currency_and_thousand_separators (test_cleaner.TestCsvCleanerAI.test_currency_and_thousand_separators) ... ok
test_date_order_disambiguation (test_cleaner.TestCsvCleanerAI.test_date_order_disambiguation) ... ok
test_deduplicate_headers (test_cleaner.TestCsvCleanerAI.test_deduplicate_headers) ... ok
test_drop_empty_rows (test_cleaner.TestCsvCleanerAI.test_drop_empty_rows) ... ok
test_drop_exact_duplicate_rows (test_cleaner.TestCsvCleanerAI.test_drop_exact_duplicate_rows) ... ok
test_explain_with_grok_mocked (test_cleaner.TestCsvCleanerAI.test_explain_with_grok_mocked) ... ok
test_normalize_dates_mixed_formats (test_cleaner.TestCsvCleanerAI.test_normalize_dates_mixed_formats) ... ok
test_normalize_headers_snake_case (test_cleaner.TestCsvCleanerAI.test_normalize_headers_snake_case) ... ok
test_ragged_rows_and_utf8_bom (test_cleaner.TestCsvCleanerAI.test_ragged_rows_and_utf8_bom) ... ok
test_report_counts_end_to_end (test_cleaner.TestCsvCleanerAI.test_report_counts_end_to_end) ... ok
test_trim_whitespace_and_counts (test_cleaner.TestCsvCleanerAI.test_trim_whitespace_and_counts) ... ok

----------------------------------------------------------------------
Ran 12 tests in 0.017s

OK
```

## Limitations

- **Mixed currencies are stripped, not converted:** If a single column contains `$`, `€`, and `£`, all symbols are stripped to plain numeric strings without exchange-rate conversion or adding a currency-code column. Inspect mixed-currency files before aggregating totals.
- **Ambiguous dates:** Values where both day and month are `<= 12` (such as `04/05/2025`) follow `--date-order` (`mdy` by default). Two-digit years follow Python's `%y` pivot (`00–68` → `2000–2068`, `69–99` → `1969–1999`).
- **Date-time timestamps are preserved as-is:** Strings containing a time component (e.g. `2025-01-05 14:30:00`) are intentionally not modified so time data is never silently dropped.
- **European decimal commas:** Comma-as-decimal values such as `12,50` or `1.234,56` are not rewritten; only dot-decimal numbers and standard comma thousand groups (`1,234.56`) are cleaned.
- **Memory usage:** The full CSV is loaded into memory for column type detection and duplicate tracking, so very large files (multi-GB) are better handled by streaming tools.
- **Deduplication order:** Duplicate detection runs after whitespace trimming, date normalization, and currency cleanup, so both literal duplicates and format-equivalent duplicates are removed. Cell normalization counts reflect all cleaned cells before duplicate rows are dropped.
- **UTF-8 input/output:** Files are read as `utf-8-sig` (stripping a UTF-8 BOM if present) and written as `utf-8`. Other encodings (e.g. Latin-1) are not auto-detected.

## License

MIT License — Copyright (c) 2026 Chenwinny. See [LICENSE](LICENSE).
