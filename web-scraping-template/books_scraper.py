#!/usr/bin/env python3
"""
books_scraper.py — Sample web scraper: Books to Scrape -> clean CSV / Excel
Author: chenwinny (Fiverr: zwinchen)

Target: https://books.toscrape.com — a public practice website built
specifically for scraping exercises. No login, no personal data.

Collects, for each book listing:
    title, price_gbp, rating (1-5), availability, product_url

Usage:
    pip install requests beautifulsoup4 openpyxl   # openpyxl only for .xlsx
    python3 books_scraper.py [--pages 4] [--out books]

Outputs: <out>.csv and (if openpyxl is available) <out>.xlsx
Falls back to the Python standard library (urllib + html.parser)
if requests / beautifulsoup4 are not installed.
"""

import argparse
import csv
import re
import sys
import time
from urllib.parse import urljoin

BASE = "https://books.toscrape.com/"
RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; sample-scraper/1.0)"}


# ---------------------------------------------------------------- fetch ----
def fetch(url: str) -> str:
    """GET a page as text. Uses requests if present, else urllib."""
    try:
        import requests

        resp = requests.get(url, headers=HEADERS, timeout=30)
        resp.raise_for_status()
        resp.encoding = "utf-8"
        return resp.text
    except ImportError:
        from urllib.request import Request, urlopen

        req = Request(url, headers=HEADERS)
        with urlopen(req, timeout=30) as r:
            return r.read().decode("utf-8", errors="replace")


# ---------------------------------------------------------------- parse ----
def parse_with_bs4(html: str, page_url: str):
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(html, "html.parser")
    rows = []
    for pod in soup.select("article.product_pod"):
        a = pod.h3.a
        title = a.get("title", "").strip()
        price_text = pod.select_one(".price_color").get_text(strip=True)
        price = float(re.sub(r"[^0-9.]", "", price_text))
        rating_cls = pod.select_one(".star-rating")["class"]
        rating = next((RATING_WORDS[c] for c in rating_cls if c in RATING_WORDS), "")
        avail = pod.select_one(".availability").get_text(" ", strip=True)
        avail = "In stock" if "In stock" in avail else "Out of stock"
        rows.append(
            {
                "title": title,
                "price_gbp": f"{price:.2f}",
                "rating": rating,
                "availability": avail,
                "product_url": urljoin(page_url, a.get("href", "")),
            }
        )
    return rows


def parse_with_stdlib(html: str, page_url: str):
    """Fallback parser built on html.parser — no third-party packages."""
    from html.parser import HTMLParser

    class PodParser(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.rows, self.cur, self.capture = [], None, None

        def handle_starttag(self, tag, attrs):
            d = dict(attrs)
            cls = d.get("class", "")
            if tag == "article" and "product_pod" in cls:
                self.cur = {"title": "", "price_gbp": "", "rating": "",
                            "availability": "", "product_url": ""}
            if self.cur is None:
                return
            if tag == "a" and d.get("title"):
                self.cur["title"] = d["title"].strip()
                self.cur["product_url"] = urljoin(page_url, d.get("href", ""))
            if "star-rating" in cls:
                for c in cls.split():
                    if c in RATING_WORDS:
                        self.cur["rating"] = RATING_WORDS[c]
            if "price_color" in cls or "availability" in cls:
                self.capture = "price_gbp" if "price_color" in cls else "availability"
                self._buf = ""

        def handle_data(self, data):
            if self.capture and self.cur is not None:
                self._buf += data

        def handle_endtag(self, tag):
            if self.capture and tag in ("p",):
                txt = " ".join(self._buf.split())
                if self.capture == "price_gbp":
                    self.cur["price_gbp"] = f"{float(re.sub(r'[^0-9.]', '', txt)):.2f}"
                else:
                    self.cur["availability"] = (
                        "In stock" if "In stock" in txt else "Out of stock"
                    )
                self.capture = None
            if tag == "article" and self.cur is not None:
                if self.cur["title"]:
                    self.rows.append(self.cur)
                self.cur = None

    p = PodParser()
    p.feed(html)
    return p.rows


def parse_page(html: str, page_url: str):
    try:
        import bs4  # noqa: F401

        return parse_with_bs4(html, page_url)
    except ImportError:
        return parse_with_stdlib(html, page_url)


# ----------------------------------------------------------------- main ----
def main() -> int:
    ap = argparse.ArgumentParser(description="Scrape books.toscrape.com to CSV/Excel")
    ap.add_argument("--pages", type=int, default=4, help="catalogue pages to scrape (20 books each)")
    ap.add_argument("--out", default="books_clean", help="output file stem (no extension)")
    args = ap.parse_args()

    all_rows, seen = [], set()
    for page in range(1, args.pages + 1):
        url = BASE if page == 1 else urljoin(BASE, f"catalogue/page-{page}.html")
        print(f"[{page}/{args.pages}] {url}")
        rows = parse_page(fetch(url), url)
        for r in rows:  # deduplicate on product URL
            if r["product_url"] not in seen:
                seen.add(r["product_url"])
                all_rows.append(r)
        print(f"    -> {len(rows)} books (total so far: {len(all_rows)})")
        if page < args.pages:
            time.sleep(0.5)  # be polite to the practice site

    fields = ["title", "price_gbp", "rating", "availability", "product_url"]
    csv_path = f"{args.out}.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(all_rows)
    print(f"Wrote {csv_path}: {len(all_rows)} rows")

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font
        from openpyxl.utils import get_column_letter

        wb = Workbook()
        ws = wb.active
        ws.title = "Books"
        ws.append([f.replace("_", " ").title() for f in fields])
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for r in all_rows:
            ws.append([r["title"], float(r["price_gbp"]), r["rating"],
                       r["availability"], r["product_url"]])
        for i, width in enumerate([52, 11, 8, 14, 60], start=1):
            ws.column_dimensions[get_column_letter(i)].width = width
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        xlsx_path = f"{args.out}.xlsx"
        wb.save(xlsx_path)
        print(f"Wrote {xlsx_path}: {len(all_rows)} rows")
    except ImportError:
        print("openpyxl not installed — skipped .xlsx output")

    return 0


if __name__ == "__main__":
    sys.exit(main())
