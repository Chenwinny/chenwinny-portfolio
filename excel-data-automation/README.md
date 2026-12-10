# Excel Data Cleaning — Python Automation Demo

A small, real example of the spreadsheet clean-up work from my Fiverr gig
**"I will automate your Excel and data tasks with Python scripts."**

## What it does

`clean_data.py` takes a messy orders spreadsheet and produces a clean,
analysis-ready workbook:

- Removes exact duplicate rows and duplicate Order IDs
- Normalizes mixed date formats (`Jan 5, 2026`, `5-Jan-2026`, `2026/01/05`, `27.03.2026`, …) to ISO `YYYY-MM-DD` — dotted dates are read day-first (European style)
- Trims stray whitespace, title-cases customer names, lower-cases emails
- Splits full names into First Name / Last Name columns (middle names stay with the first name, e.g. `Mary Jane Watson` → `Mary Jane` / `Watson`)
- Standardizes category labels (`electronics`, `ELECTRONICS`, `Home and Kitchen` → one clean label each)
- Parses prices like `$1,299.00` into real numbers
- Repairs safe gaps (missing quantity → 1, missing price → that product's median price, missing category → the product's known category)
- Adds a `Total` column and a **Summary** sheet: revenue by category and by month

## Files

| File | Description |
|---|---|
| `sample_messy_orders.xlsx` / `.csv` | The messy input (49 rows, with duplicates and format problems) |
| `clean_data.py` | The automation script (pandas + openpyxl) |
| `cleaned_orders.xlsx` | The result: `Clean Data` sheet + formatted `Summary` sheet (44 rows) |
| `cleaned_orders.csv` | The cleaned table as CSV |

## Run it yourself

```bash
pip install pandas openpyxl
python clean_data.py                      # uses the sample files in this folder
python clean_data.py your_file.xlsx out.xlsx   # or point it at your own file
```

Sample run output:

```
Input rows:  49
Output rows: 44  (removed 5 duplicate/invalid)
Completed orders: 27   Total revenue: $1,922.03
```

## Need this done on your data?

The script above is a fixed demo. On Fiverr I adapt the rules to *your*
files — merging many files into one master sheet, recurring reports,
charts, and formatted Excel templates:

- **Basic — Clean-Up ($25):** one spreadsheet cleaned and standardized
- **Standard — Automation Script ($55):** multi-file clean-up + a reusable one-click script like this one, with a plain-English guide
- **Premium — Full Data Pipeline ($110):** multi-source merge + calculations + charts + a formatted Excel report template + script + guide

Seller: **chenwinny** on Fiverr — search the gig title
*"I will automate your Excel and data tasks with Python scripts."*
