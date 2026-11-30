# Books to Scrape — Sample Web Scraper

A small, reliable Python scraper that turns a public book catalogue into a
clean, ready-to-use spreadsheet. This is a worked sample of the kind of
extraction delivered in my Fiverr Gig *"I will scrape website data and
deliver clean CSV or Excel files"*.

**Author:** chenwinny · **Fiverr:** [fiverr.com/zwinchen](https://www.fiverr.com/zwinchen)

**Target:** [books.toscrape.com](https://books.toscrape.com) — a public
practice website built specifically for scraping exercises.
Only publicly available data is collected: no login walls, no personal data.

## What it collects

| Column | Example |
|---|---|
| `title` | A Light in the Attic |
| `price_gbp` | 51.77 |
| `rating` | 3 (1–5 stars) |
| `availability` | In stock |
| `product_url` | https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html |

Output is deduplicated on the product URL and written to both CSV and Excel
(header row bold, filters on, frozen header in the `.xlsx`).

## Requirements

- Python 3.9+
- Recommended: `requests`, `beautifulsoup4` (parsing), `openpyxl` (Excel output)

```bash
pip install requests beautifulsoup4 openpyxl
```

If `requests` / `beautifulsoup4` are missing, the script automatically falls
back to the Python standard library (`urllib` + `html.parser`) — only the
Excel output is skipped when `openpyxl` is absent.

## Run

```bash
python3 books_scraper.py                 # 4 catalogue pages = 80 books
python3 books_scraper.py --pages 10      # 200 books
python3 books_scraper.py --pages 4 --out my_books
```

Produces `books_clean.csv` and `books_clean.xlsx` in the current folder.
A verified sample output (80 rows, scraped 2026-11-30) is included in this
folder as `books_clean.csv` / `books_clean.xlsx`.

## Notes

- The scraper pauses briefly between pages and sends a plain user-agent —
  be polite to the sites you scrape.
- Always check a site's terms and robots rules before scraping it, and only
  collect data that is publicly available.
