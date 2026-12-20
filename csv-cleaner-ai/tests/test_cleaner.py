"""Unit tests for csv_cleaner_ai."""

from __future__ import annotations

import csv
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import csv_cleaner_ai as cleaner


class _FakeHTTPResponse:
    """Minimal context-manager mock for urllib.request.urlopen."""

    def __init__(self, payload: dict[str, object]) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> bool:
        return False


class TestCsvCleanerAI(unittest.TestCase):
    """Tests covering CSV cleaning rules, report counts, CLI, and AI mode."""

    def test_normalize_headers_snake_case(self) -> None:
        cases = {
            " Order ID ": "order_id",
            "OrderDate": "order_date",
            "Unit Price ($)": "unit_price",
            "APIKeyValue": "api_key_value",
            "gross-revenue / USD": "gross_revenue_usd",
            "   ": "column",
            "already_snake_case": "already_snake_case",
        }
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(cleaner.normalize_header(raw), expected)

    def test_deduplicate_headers(self) -> None:
        raw = ["Price", "price ", "PRICE", "Date", ""]
        normalized = [cleaner.normalize_header(h) for h in raw]
        self.assertEqual(
            cleaner.deduplicate_headers(normalized),
            ["price", "price_2", "price_3", "date", "column"],
        )

    def test_drop_empty_rows(self) -> None:
        headers = ["Name", "Amount"]
        rows = [
            ["Acme", "$10.00"],
            ["", ""],
            ["   ", "\t "],
            [],
            ["Beta", "$20.00"],
        ]
        cleaned_headers, cleaned_rows, report = cleaner.clean_rows(headers, rows)
        self.assertEqual(cleaned_headers, ["name", "amount"])
        self.assertEqual(cleaned_rows, [["Acme", "10.00"], ["Beta", "20.00"]])
        self.assertEqual(report.original_rows, 5)
        self.assertEqual(report.cleaned_rows, 2)
        self.assertEqual(report.empty_rows_dropped, 3)

    def test_trim_whitespace_and_counts(self) -> None:
        headers = [" Name ", "City"]
        rows = [
            ["  Acme  ", "Austin "],
            ["Beta", " Boston"],
        ]
        _, cleaned_rows, report = cleaner.clean_rows(headers, rows)
        self.assertEqual(cleaned_rows, [["Acme", "Austin"], ["Beta", "Boston"]])
        self.assertEqual(report.whitespace_trimmed, 3)
        self.assertEqual(report.headers_renamed, 2)

    def test_drop_exact_duplicate_rows(self) -> None:
        headers = ["Order ID", "Order Date", "Total"]
        rows = [
            ["ORD-1", "01/15/2025", "$1,000.00"],
            ["ORD-2", "2025-01-16", "$20.00"],
            ["ORD-1", "01/15/2025", "$1,000.00"],
            [" ORD-1 ", "2025-01-15", "1000.00"],
            ["ORD-3", "2025-01-17", "$30.00"],
        ]
        _, cleaned_rows, report = cleaner.clean_rows(headers, rows)
        self.assertEqual(
            cleaned_rows,
            [
                ["ORD-1", "2025-01-15", "1000.00"],
                ["ORD-2", "2025-01-16", "20.00"],
                ["ORD-3", "2025-01-17", "30.00"],
            ],
        )
        self.assertEqual(report.duplicate_rows_dropped, 2)
        self.assertEqual(report.cleaned_rows, 3)

    def test_normalize_dates_mixed_formats(self) -> None:
        samples = [
            ("2025-01-05", ("2025-01-05", True)),
            ("2025/01/18", ("2025-01-18", False)),
            ("2025.03.24", ("2025-03-24", False)),
            ("01/15/2025", ("2025-01-15", False)),
            ("25/02/2025", ("2025-02-25", False)),
            ("Jan 22, 2025", ("2025-01-22", False)),
            ("3 March 2025", ("2025-03-03", False)),
            ("03/09/25", ("2025-03-09", False)),
            ("2025-01-05 14:30:00", (None, False)),
            ("2025-02-30", (None, False)),
        ]
        for raw, expected in samples:
            with self.subTest(raw=raw):
                self.assertEqual(cleaner.try_parse_date(raw, date_order="mdy"), expected)

    def test_date_order_disambiguation(self) -> None:
        self.assertEqual(
            cleaner.try_parse_date("04/05/2025", date_order="mdy"),
            ("2025-04-05", False),
        )
        self.assertEqual(
            cleaner.try_parse_date("04/05/2025", date_order="dmy"),
            ("2025-05-04", False),
        )

    def test_currency_and_thousand_separators(self) -> None:
        valid_cases = {
            "$1,250.00": "1250.00",
            "€ 49.99": "49.99",
            "£89.50": "89.50",
            "USD 2,100": "2100",
            "($120.00)": "-120.00",
            "-$12.50": "-12.50",
            "+$50": "50",
            "1,499.00": "1499.00",
            "12,345,678": "12345678",
            "250.00": "250.00",
            ".75": "0.75",
            "100.00 EUR": "100.00",
        }
        for raw, expected in valid_cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(cleaner.parse_currency_number(raw), expected)

        non_matches = ["ORD-1001", "2025-01-15", "12,50", "N/A", "($12.00", "--$5"]
        for raw in non_matches:
            with self.subTest(raw=raw):
                self.assertIsNone(cleaner.parse_currency_number(raw))

    def test_report_counts_end_to_end(self) -> None:
        headers = ["Order ID", "OrderDate", "Amount ($)"]
        rows = [
            ["ORD-1", "2025-01-01", "100.00"],
            ["ORD-2", "01/15/2025", "$1,250.00"],
            ["  ", "", "  "],
            ["ORD-2", "01/15/2025", "$1,250.00"],
            ["ORD-3 ", "Jan 22, 2025", "($50.00)"],
        ]
        cleaned_headers, cleaned_rows, report = cleaner.clean_rows(
            headers, rows, input_path="in.csv", output_path="out.csv"
        )
        self.assertEqual(cleaned_headers, ["order_id", "order_date", "amount"])
        self.assertEqual(len(cleaned_rows), 3)
        self.assertEqual(report.original_rows, 5)
        self.assertEqual(report.cleaned_rows, 3)
        self.assertEqual(report.empty_rows_dropped, 1)
        self.assertEqual(report.duplicate_rows_dropped, 1)
        self.assertEqual(report.headers_renamed, 3)
        self.assertEqual(report.whitespace_trimmed, 1)
        self.assertEqual(report.dates_normalized, 3)
        self.assertEqual(report.currency_cells_cleaned, 3)
        self.assertEqual(report.date_columns, ["order_date"])
        self.assertEqual(report.currency_columns, ["amount"])

    def test_ragged_rows_and_utf8_bom(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = Path(tmpdir) / "bom.csv"
            csv_path.write_text(
                "\ufeffName,Value\nAcme,$10\nBeta,$20,extra\n",
                encoding="utf-8",
            )
            raw_headers, raw_rows = cleaner.read_csv_file(csv_path)
            cleaned_headers, cleaned_rows, report = cleaner.clean_rows(raw_headers, raw_rows)
            self.assertEqual(cleaned_headers, ["name", "value", "extra_column_3"])
            self.assertEqual(cleaned_rows, [["Acme", "10", ""], ["Beta", "20", "extra"]])
            self.assertEqual(report.headers_renamed, 2)

    def test_cli_offline_without_key(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            src = Path(tmpdir) / "input.csv"
            dst = Path(tmpdir) / "output.csv"
            src.write_text(
                " Item ,Price ($),Order Date\nWidget,$12.50,02/14/2025\n,,\n",
                encoding="utf-8",
            )
            buf = io.StringIO()
            env = {k: v for k, v in os.environ.items() if k != "XAI_API_KEY"}
            with mock.patch.dict(os.environ, env, clear=True), redirect_stdout(buf):
                exit_code = cleaner.main([str(src), "-o", str(dst), "--no-ai"])
            self.assertEqual(exit_code, 0)
            self.assertTrue(dst.is_file())
            with dst.open("r", encoding="utf-8", newline="") as handle:
                rows = list(csv.reader(handle))
            self.assertEqual(rows, [["item", "price", "order_date"], ["Widget", "12.50", "2025-02-14"]])
            output = buf.getvalue()
            self.assertIn("CSV Cleaning Report", output)
            self.assertIn("AI explanation skipped (--no-ai).", output)

    def test_explain_with_grok_mocked(self) -> None:
        headers, rows, report = cleaner.clean_rows(
            ["Item", "Price"], [["Widget", "$12.50"]]
        )
        fake_response = _FakeHTTPResponse(
            {"choices": [{"message": {"content": "Clean dataset with 1 row."}}]}
        )
        captured: dict[str, object] = {}

        def fake_urlopen(request: object, timeout: int = 60) -> _FakeHTTPResponse:
            captured["url"] = request.full_url  # type: ignore[attr-defined]
            captured["auth"] = request.get_header("Authorization")  # type: ignore[attr-defined]
            captured["body"] = json.loads(request.data.decode("utf-8"))  # type: ignore[attr-defined]
            captured["timeout"] = timeout
            return fake_response

        with mock.patch.dict(os.environ, {"XAI_API_KEY": "test-key-from-env"}, clear=False):
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                explanation, error = cleaner.explain_with_grok(
                    report, headers, rows, model="grok-4"
                )

        self.assertIsNone(error)
        self.assertEqual(explanation, "Clean dataset with 1 row.")
        self.assertEqual(captured["url"], "https://api.x.ai/v1/chat/completions")
        self.assertEqual(captured["auth"], "Bearer test-key-from-env")
        self.assertEqual(captured["body"]["model"], "grok-4")  # type: ignore[index]


if __name__ == "__main__":
    unittest.main()
