# chenwinny — Showcase Tools & Samples

Hi, I'm **chenwinny** (Chen Zhiwei), an industrial engineering student and
freelance developer building data-automation tools and AI-assisted workflows.
I offer Excel/CSV cleanup, PDF to Excel, Shopify/WooCommerce CSV fixes and web scraping on Fiverr,
and publish the small tools behind that work here as open source. This repository collects small, real,
working samples of what I deliver: a Python data-cleaning script, a web
scraper, and data-cleaning samples.

Everything here is runnable or inspectable as-is — the sample inputs and the
verified sample outputs are included side by side, so you can check the
before/after yourself before ordering.

**Free template pack:** grab the [free Excel & PPT template pack](https://chenwinny.gumroad.com/l/free-excel-ppt-template-pack) — ready-made templates from the same workflow, free on Gumroad (email signup, no payment).

**Author:** chenwinny · [mindstudio.is-a.dev](https://mindstudio.is-a.dev) · [Fiverr](https://www.fiverr.com/zwinchen) · [X @chenwinnygo](https://x.com/chenwinnygo)

---

## Contents

| Folder | What it is |
|---|---|
| [`csv-cleaner-ai/`](./csv-cleaner-ai/) | Zero-dependency CSV cleaning CLI, optional xAI Grok API dataset explanations (12 tests) |
| [`grok-page-brief/`](./grok-page-brief/) | Web page to structured brief CLI, offline extractive summary + optional Grok API mode (17 tests) |
| [`excel-data-automation/`](./excel-data-automation/) | Python script that cleans a messy Excel/CSV orders file |
| [`web-scraping-template/`](./web-scraping-template/) | Python scraper that turns a public catalogue into clean CSV/Excel |

Python dependencies for the tools in this repo are listed in
[`requirements.txt`](./requirements.txt):

```bash
pip install -r requirements.txt
```

---

## 1. Excel & Data Automation — `excel-data-automation/`

**What it does:** `clean_data.py` (pandas + openpyxl) takes a messy orders
spreadsheet and produces a clean, analysis-ready workbook. It removes exact
duplicate rows and duplicate Order IDs, normalizes mixed date formats to ISO
`YYYY-MM-DD` (including European dotted dates like `27.03.2026`, read
day-first), trims whitespace, title-cases customer names and splits them
into First Name / Last Name columns, lower-cases
emails, standardizes category labels, parses prices like `$1,299.00` into
real numbers, repairs safe gaps (missing quantity, price or category), and
adds a `Total` column plus a **Summary** sheet with revenue by category and
by month.

**How to run it:**

```bash
cd excel-data-automation
python clean_data.py                               # uses the included sample files
python clean_data.py your_file.xlsx out.xlsx       # or point it at your own file
```

**Verified sample output:** the included messy input
(`sample_messy_orders.xlsx` / `.csv`, **49 rows**) cleans down to
**44 clean rows** in `cleaned_orders.xlsx` (with `Clean Data` + `Summary`
sheets) and `cleaned_orders.csv` — 5 duplicate/invalid rows removed,
27 completed orders, $1,922.03 total revenue.

See [`excel-data-automation/README.md`](./excel-data-automation/README.md)
for full details.

Prefer no install? Grab the [free Excel & PPT template pack](https://chenwinny.gumroad.com/l/free-excel-ppt-template-pack) on Gumroad — ready-made templates from the same workflow, free with email signup.

## 2. Web Scraping Template — `web-scraping-template/`

**What it does:** `books_scraper.py` scrapes
[books.toscrape.com](https://books.toscrape.com) — a public practice website
built specifically for scraping exercises — and collects each book's title,
price (GBP), star rating, availability and product URL. Output is
deduplicated on the product URL and written to both CSV and Excel (bold
header, filters on, frozen header row). Only publicly available data is
collected: no login walls, no personal data. If `requests` /
`beautifulsoup4` are missing, the script falls back to the Python standard
library; only the Excel output is skipped when `openpyxl` is absent.

**How to run it:**

```bash
cd web-scraping-template
python3 books_scraper.py                 # 4 catalogue pages = 80 books
python3 books_scraper.py --pages 10      # 200 books
python3 books_scraper.py --pages 4 --out my_books
```

**Verified sample output:** **80 books** scraped from books.toscrape.com
into the included clean files `books_clean.csv` and `books_clean.xlsx`.

See [`web-scraping-template/README.md`](./web-scraping-template/README.md)
for full details.

## Services on Fiverr

By **chenwinny** — available for order on Fiverr:

- **Excel & CSV cleanup ($5):** https://www.fiverr.com/zwinchen/automate-your-excel-and-data-tasks-with-python-scripts
- **PDF to Excel & CSV ($5):** https://www.fiverr.com/zwinchen/convert-pdf-invoices-bank-statements-and-tables-to-clean-excel-csv
- **Shopify & WooCommerce CSV Fix ($5):** https://www.fiverr.com/zwinchen/fix-shopify-and-woocommerce-product-csv-import-errors-variants-and-skus
- **Web scraping to clean CSV / Excel:** https://www.fiverr.com/zwinchen/scrape-website-data-and-deliver-clean-csv-or-excel-files

Have a file to clean, a PDF table to convert, a broken product CSV, or a site to scrape? Message me on Fiverr with a sample of your data or a link to your
site, and I'll confirm exactly what's possible before you order.

---

*All samples in this repository were created by chenwinny. Sample data is
fictional or drawn from public practice websites, and contains no real
client data.*
