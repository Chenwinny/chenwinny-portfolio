"""Unit tests for grok_page_brief (stdlib unittest only)."""

from __future__ import annotations

import contextlib
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

import grok_page_brief as gpb


class _FakeHTTPResponse:
    """Minimal context-manager mock for urllib.request.urlopen responses."""

    def __init__(self, body: bytes, content_type: str = "text/html; charset=utf-8") -> None:
        self._body = body
        self.headers = {"Content-Type": content_type}

    def read(self, n: int = -1) -> bytes:
        if n < 0:
            return self._body
        return self._body[:n]

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        return False


class TestExtraction(unittest.TestCase):
    def test_extract_html_strips_noise_and_decodes_entities(self) -> None:
        raw = """
        <!doctype html>
        <html>
          <head>
            <title>Sensors &amp; Telemetry Guide</title>
            <style>body { color: red; }</style>
            <script>var secret = "ignore_me";</script>
          </head>
          <body>
            <nav><a href="/">NavigationMenu</a></nav>
            <article>
              <h1>Sensors &amp; Telemetry Guide</h1>
              <p>Open sensors deliver reliable telemetry across rural water networks.</p>
              <p>Operators review hourly readings &mdash; catching leaks earlier than quarterly checks.</p>
            </article>
            <aside>SidebarNoise</aside>
            <footer>FooterCopyright</footer>
          </body>
        </html>
        """
        title, text = gpb.extract_html(raw)
        self.assertEqual(title, "Sensors & Telemetry Guide")
        self.assertIn("Open sensors deliver reliable telemetry", text)
        self.assertIn("—", text)
        for noisy in ("ignore_me", "color: red", "NavigationMenu", "SidebarNoise", "FooterCopyright"):
            self.assertNotIn(noisy, text)

    def test_extract_html_falls_back_to_h1_title(self) -> None:
        raw = "<html><body><h1>Fallback Heading</h1><p>Short body text here.</p></body></html>"
        title, text = gpb.extract_html(raw)
        self.assertEqual(title, "Fallback Heading")
        self.assertIn("Short body text here.", text)

    def test_extract_html_prefers_article_over_surrounding_div(self) -> None:
        raw = """
        <html>
          <body>
            <div>Boilerplate banner text that should not dominate the extracted article output.</div>
            <article>
              <p>Municipal transit feeds publish live bus arrival estimates every fifteen seconds
              using an open schedule format that independent apps can consume reliably without keys.</p>
            </article>
          </body>
        </html>
        """
        _, text = gpb.extract_html(raw)
        self.assertIn("Municipal transit feeds publish live bus arrival estimates", text)
        self.assertNotIn("Boilerplate banner text", text)

    def test_extract_html_collapses_multiline_paragraph_whitespace(self) -> None:
        raw = """
        <html><body><article>
          <h1>Sample Heading</h1>
          <p>
            First line wraps cleanly
            onto a second line with
            extra indentation.
          </p>
          <p>Second paragraph starts fresh.</p>
        </article></body></html>
        """
        _, text = gpb.extract_html(raw)
        sentences = gpb.split_sentences(text)
        self.assertIn(
            "First line wraps cleanly onto a second line with extra indentation.",
            sentences,
        )
        self.assertIn("Second paragraph starts fresh.", sentences)


class TestKeywordsAndSummary(unittest.TestCase):
    def test_extract_keywords_filters_stopwords_and_ranks(self) -> None:
        sample = (
            "The sensor network sends sensor readings from each sensor. "
            "Water telemetry improves water maintenance and telemetry alerts."
        )
        keywords = gpb.extract_keywords(sample, top_n=4)
        self.assertEqual(
            keywords,
            [("sensor", 3), ("telemetry", 2), ("water", 2), ("alerts", 1)],
        )

    def test_word_count_and_extractive_summary_preserve_order(self) -> None:
        text = (
            "Opening note introduces the transit study. "
            "Electric buses reduced depot emissions significantly while maintaining reliable winter schedules. "
            "Maintenance crews tracked battery health closely across electric buses each morning. "
            "The report closes with procurement suggestions for electric buses and depot chargers."
        )
        self.assertGreater(gpb.count_words(text), 30)
        summary = gpb.extractive_summary(text, max_sentences=2)
        self.assertEqual(len(summary), 2)
        positions = [text.index(sentence) for sentence in summary]
        self.assertEqual(positions, sorted(positions))


class TestTruncation(unittest.TestCase):
    def test_truncate_text_no_op_when_within_limit(self) -> None:
        info = gpb.truncate_text("Short sample text.", max_chars=50)
        self.assertFalse(info.truncated)
        self.assertEqual(info.text, "Short sample text.")
        self.assertEqual(info.original_chars, len("Short sample text."))
        self.assertEqual(info.sent_chars, len("Short sample text."))
        self.assertIsNone(info.note)

    def test_truncate_text_cuts_at_word_boundary_with_note(self) -> None:
        long_text = " ".join(["telemetry"] * 20)
        info = gpb.truncate_text(long_text, max_chars=45)
        self.assertTrue(info.truncated)
        self.assertLessEqual(len(info.text), 45)
        self.assertFalse(info.text.endswith(" "))
        self.assertEqual(info.original_chars, len(long_text))
        self.assertEqual(info.sent_chars, len(info.text))
        assert info.note is not None
        self.assertIn("truncated", info.note.lower())

    def test_truncate_text_rejects_non_positive_limit(self) -> None:
        with self.assertRaises(gpb.BriefError):
            gpb.truncate_text("hello", max_chars=0)


class TestFileAndUrlInput(unittest.TestCase):
    def test_local_text_file_input_via_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            path = pathlib.Path(tmpdir) / "field_notes.txt"
            path.write_text(
                "Community solar gardens expand local renewable power. "
                "Local solar gardens lower energy bills for participating households.",
                encoding="utf-8",
            )
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = gpb.main([str(path), "--top-keywords", "3", "--sentences", "1"])

        self.assertEqual(code, 0)
        self.assertEqual(stderr.getvalue(), "")
        out = stdout.getvalue()
        self.assertIn("Title:      field notes", out)
        self.assertIn("text-file", out)
        self.assertIn("Word Count:", out)
        self.assertIn("Keywords:", out)
        self.assertIn("Extractive Summary:", out)

    def test_local_html_sample_file_via_cli_json(self) -> None:
        sample_path = pathlib.Path(__file__).resolve().parent.parent / "examples" / "sample.html"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = gpb.main([str(sample_path), "--json"])
        self.assertEqual(code, 0)
        data = json.loads(stdout.getvalue())
        self.assertIn("Cedarbrook", data["title"])
        self.assertEqual(data["source_type"], "html-file")
        self.assertGreater(data["word_count"], 150)
        self.assertTrue(data["top_keywords"])
        self.assertEqual(len(data["extractive_summary"]), 3)

    def test_missing_file_returns_nonzero(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = gpb.main(["/nonexistent/path/to/article.html"])
        self.assertEqual(code, 1)
        self.assertIn("File not found", stderr.getvalue())

    def test_rejects_non_http_url_scheme(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = gpb.main(["file:///etc/passwd"])
        self.assertEqual(code, 1)
        self.assertIn("http:// and https://", stderr.getvalue())

    def test_fetch_url_respects_content_type_charset(self) -> None:
        html_bytes = "<html><title>Café</title><body><p>Fresh café telemetry.</p></body></html>".encode(
            "latin-1"
        )
        fake_resp = _FakeHTTPResponse(html_bytes, content_type="text/html; charset=latin-1")
        with mock.patch("grok_page_brief.urllib.request.urlopen", return_value=fake_resp) as mocked:
            body, content_type = gpb.fetch_url("https://example.org/cafe")
        mocked.assert_called_once()
        self.assertIn("Café", body)
        self.assertIn("latin-1", content_type)


class TestGrokApi(unittest.TestCase):
    def test_ai_mode_without_api_key_fails_cleanly(self) -> None:
        sample_path = pathlib.Path(__file__).resolve().parent.parent / "examples" / "sample.html"
        stderr = io.StringIO()
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("grok_page_brief.urllib.request.urlopen") as mocked:
                with contextlib.redirect_stderr(stderr):
                    code = gpb.main([str(sample_path), "--ai"])
        self.assertEqual(code, 1)
        self.assertIn("XAI_API_KEY", stderr.getvalue())
        mocked.assert_not_called()

    def test_call_grok_api_mocked_sends_key_model_and_truncation_note(self) -> None:
        page = gpb.ExtractedPage(
            title="Cedarbrook Sensors",
            text=" ".join(["LoRaWAN water meters report hourly flow."] * 10),
            source="examples/sample.html",
            source_type="html-file",
        )
        api_payload = {
            "choices": [
                {
                    "message": {
                        "content": json.dumps(
                            {
                                "summary": "Cedarbrook upgraded legacy water meters to open LoRaWAN sensors.",
                                "key_points": [
                                    "Hourly telemetry speeds leak detection.",
                                    "Open payload formats avoid vendor lock-in.",
                                ],
                                "entities": ["Cedarbrook", "LoRaWAN"],
                            }
                        )
                    }
                }
            ]
        }
        fake_resp = _FakeHTTPResponse(
            json.dumps(api_payload).encode("utf-8"),
            content_type="application/json",
        )

        with mock.patch.dict(os.environ, {"XAI_API_KEY": "test-dummy-key"}, clear=True):
            with mock.patch("grok_page_brief.urllib.request.urlopen", return_value=fake_resp) as mocked:
                brief = gpb.call_grok_api(page, max_chars=80)

        self.assertEqual(brief.model, "grok-4")
        self.assertEqual(
            brief.summary,
            "Cedarbrook upgraded legacy water meters to open LoRaWAN sensors.",
        )
        self.assertEqual(len(brief.key_points), 2)
        self.assertEqual(brief.entities, ["Cedarbrook", "LoRaWAN"])
        self.assertTrue(brief.truncation.truncated)
        self.assertIsNotNone(brief.truncation.note)

        req = mocked.call_args.args[0]
        self.assertEqual(req.full_url, "https://api.x.ai/v1/chat/completions")
        self.assertEqual(req.get_header("Authorization"), "Bearer test-dummy-key")
        sent_body = json.loads(req.data.decode("utf-8"))
        self.assertEqual(sent_body["model"], "grok-4")
        self.assertIn("Note: Text truncated", sent_body["messages"][1]["content"])

    def test_call_grok_api_parses_markdown_fenced_json_and_custom_model(self) -> None:
        page = gpb.ExtractedPage(
            title="Transit Notes",
            text="Short transit article about open schedules.",
            source="notes.txt",
            source_type="text-file",
        )
        fenced = (
            "```json\n"
            + json.dumps(
                {
                    "summary": "Brief summary.",
                    "key_points": ["Point one"],
                    "entities": ["Open Transit"],
                }
            )
            + "\n```"
        )
        api_payload = {"choices": [{"message": {"content": fenced}}]}
        fake_resp = _FakeHTTPResponse(
            json.dumps(api_payload).encode("utf-8"),
            content_type="application/json",
        )
        with mock.patch.dict(os.environ, {"XAI_API_KEY": "test-dummy-key"}, clear=True):
            with mock.patch("grok_page_brief.urllib.request.urlopen", return_value=fake_resp) as mocked:
                brief = gpb.call_grok_api(page, model="grok-4-fast", max_chars=500)

        self.assertEqual(brief.model, "grok-4-fast")
        self.assertEqual(brief.summary, "Brief summary.")
        self.assertEqual(brief.key_points, ["Point one"])
        self.assertEqual(brief.entities, ["Open Transit"])
        self.assertFalse(brief.truncation.truncated)
        sent_body = json.loads(mocked.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(sent_body["model"], "grok-4-fast")


if __name__ == "__main__":
    unittest.main()
