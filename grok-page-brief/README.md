# grok-page-brief

A small, zero-dependency Python 3.10+ CLI that fetches a public web page (or reads a local HTML/text file), extracts readable text using the standard library `html.parser`, and prints an offline brief with title, word count, top keywords, and an extractive summary.

An optional `--ai` mode sends the extracted text (truncated to `--max-chars`, with a clear note when truncation occurs) to the xAI Grok API (`https://api.x.ai/v1/chat/completions`) and returns a structured brief containing a summary, key points, and entities.

## Features

- **Standard library only** — works with Python 3.10+ without installing any third-party packages.
- **Offline by default** — local HTML/text analysis makes no network requests.
- **Clean HTML extraction** — strips `<script>`, `<style>`, `<noscript>`, `<nav>`, `<aside>`, `<footer>`, and other non-content tags, decodes HTML entities, collapses multiline paragraph whitespace, prefers `<article>`/`<main>` when substantial, and falls back from `<title>` to `<h1>`.
- **Extractive summary & keywords** — frequency-based keyword ranking (with stopword filtering) and sentence selection preserving original document order.
- **Optional xAI Grok briefing (`--ai`)** — uses `https://api.x.ai/v1/chat/completions`, defaults to model `grok-4`, reads the API key **only** from the `XAI_API_KEY` environment variable, truncates oversized text with an explicit note, and prints structured `summary`, `key_points`, and `entities`.
- **Plain text or JSON output** — pass `--json` for machine-readable output.

## Requirements

- Python **3.10+** (standard library only; no external dependencies)
- Optional: an `XAI_API_KEY` environment variable if using `--ai` mode

## Installation

No package installation is required. Clone or copy this directory and run the script directly:

```bash
git clone <your-repo-url>
cd grok-page-brief
python3 grok_page_brief.py --help
```

Optionally, make it executable (already set in this repository):

```bash
chmod +x grok_page_brief.py
./grok_page_brief.py examples/sample.html
```

## Usage

### Offline analysis (local HTML or text file)

```bash
python3 grok_page_brief.py examples/sample.html
```

### Public web page

```bash
python3 grok_page_brief.py https://example.com/article
```

### Structured JSON output

```bash
python3 grok_page_brief.py examples/sample.html --json
```

### Optional xAI Grok AI brief (`--ai`)

Export `XAI_API_KEY` in your shell before running `--ai`:

```bash
export XAI_API_KEY="your-xai-api-key"
python3 grok_page_brief.py examples/sample.html --ai
```

Choose a different model or tighter character cap:

```bash
python3 grok_page_brief.py examples/sample.html --ai --model grok-4 --max-chars 6000
```

## Options

| Option | Default | Description |
| --- | --- | --- |
| `source` | *(required)* | Public `http://`/`https://` URL or path to a local HTML/text file. |
| `--top-keywords N` | `8` | Number of top keywords to display. |
| `--sentences N` | `3` | Number of sentences in the offline extractive summary. |
| `--ai` | off | Send extracted text (truncated if needed) to xAI Grok API for a structured brief. Requires `XAI_API_KEY`. |
| `--model MODEL` | `grok-4` | Model name sent to the xAI API when `--ai` is enabled. |
| `--max-chars N` | `12000` | Maximum characters of extracted text sent to the xAI API. |
| `--timeout SECONDS` | `20` | HTTP timeout in seconds for page fetches and API calls. |
| `--json` | off | Output structured JSON instead of formatted text. |
| `--version` | — | Print version (`grok-page-brief 0.1.0`) and exit. |

## Example Output

Actual terminal output from running `python3 grok_page_brief.py examples/sample.html`:

```text
Title:      How Cedarbrook Replaced Legacy Water Meters With Open LoRaWAN Sensors
Source:     examples/sample.html (html-file)
Word Count: 281
Keywords:   cedarbrook (5), water (5), meters (4), open (3), radio (3), sensors (3), works (3), city (2)

Extractive Summary:
- In spring 2025, the municipal utility in Cedarbrook began replacing 4,200 aging mechanical water meters with battery-powered LoRaWAN sensors.
- During the first twelve months of operation, Cedarbrook Water Works identified sixty-three persistent leaks across residential blocks and municipal parks.
- "Open telemetry did not eliminate field work, but it stopped our crews from searching blind for underground leaks," said Marta Alvarez, lead operations engineer for Cedarbrook Water Works.
```

## Running Tests

Tests use only Python's built-in `unittest` module and make no live network or API calls (HTTP and xAI API requests are mocked).

```bash
python3 -m unittest discover -s tests -v
```

Actual test output:

```text
test_extract_html_collapses_multiline_paragraph_whitespace (test_brief.TestExtraction.test_extract_html_collapses_multiline_paragraph_whitespace) ... ok
test_extract_html_falls_back_to_h1_title (test_brief.TestExtraction.test_extract_html_falls_back_to_h1_title) ... ok
test_extract_html_prefers_article_over_surrounding_div (test_brief.TestExtraction.test_extract_html_prefers_article_over_surrounding_div) ... ok
test_extract_html_strips_noise_and_decodes_entities (test_brief.TestExtraction.test_extract_html_strips_noise_and_decodes_entities) ... ok
test_fetch_url_respects_content_type_charset (test_brief.TestFileAndUrlInput.test_fetch_url_respects_content_type_charset) ... ok
test_local_html_sample_file_via_cli_json (test_brief.TestFileAndUrlInput.test_local_html_sample_file_via_cli_json) ... ok
test_local_text_file_input_via_cli (test_brief.TestFileAndUrlInput.test_local_text_file_input_via_cli) ... ok
test_missing_file_returns_nonzero (test_brief.TestFileAndUrlInput.test_missing_file_returns_nonzero) ... ok
test_rejects_non_http_url_scheme (test_brief.TestFileAndUrlInput.test_rejects_non_http_url_scheme) ... ok
test_ai_mode_without_api_key_fails_cleanly (test_brief.TestGrokApi.test_ai_mode_without_api_key_fails_cleanly) ... ok
test_call_grok_api_mocked_sends_key_model_and_truncation_note (test_brief.TestGrokApi.test_call_grok_api_mocked_sends_key_model_and_truncation_note) ... ok
test_call_grok_api_parses_markdown_fenced_json_and_custom_model (test_brief.TestGrokApi.test_call_grok_api_parses_markdown_fenced_json_and_custom_model) ... ok
test_extract_keywords_filters_stopwords_and_ranks (test_brief.TestKeywordsAndSummary.test_extract_keywords_filters_stopwords_and_ranks) ... ok
test_word_count_and_extractive_summary_preserve_order (test_brief.TestKeywordsAndSummary.test_word_count_and_extractive_summary_preserve_order) ... ok
test_truncate_text_cuts_at_word_boundary_with_note (test_brief.TestTruncation.test_truncate_text_cuts_at_word_boundary_with_note) ... ok
test_truncate_text_no_op_when_within_limit (test_brief.TestTruncation.test_truncate_text_no_op_when_within_limit) ... ok
test_truncate_text_rejects_non_positive_limit (test_brief.TestTruncation.test_truncate_text_rejects_non_positive_limit) ... ok

----------------------------------------------------------------------
Ran 17 tests in 0.014s

OK
```

## Privacy Note

- By default, local file analysis runs entirely offline and sends no data anywhere.
- When you pass `--ai`, the extracted page text (truncated to `--max-chars`) along with its title and source identifier is sent to xAI at `https://api.x.ai/v1/chat/completions`. Do not pass sensitive or confidential documents with `--ai` unless you intend to send them to xAI.
- The API key is read **exclusively** from the `XAI_API_KEY` environment variable. It is never accepted via command-line flags, written to disk, or logged in error messages.

## Limitations

- **No JavaScript execution** — fetches raw HTTP responses only; client-side rendered SPAs may yield little or no text.
- **Heuristic extraction** — `html.parser` rules handle common article layouts well but may include captions, metadata lines, or miss content inside unusual markup.
- **Basic offline summarization** — keyword ranking uses simple English stopword filtering and term counts; it does not perform stemming, lemmatization, or semantic understanding.
- **Response size limit** — remote page downloads are capped at 2 MiB (`2,097,152` bytes).
- **URL trust boundary** — only `http://` and `https://` schemes are allowed, but the CLI does not block redirects or private-network IP ranges; pass only trusted public URLs.
- **AI mode** — requires an active `XAI_API_KEY` and network access; long articles are truncated at `--max-chars` before being sent, so later sections may be omitted from the AI brief.

## License

MIT License — Copyright (c) 2026 Chenwinny. See [LICENSE](LICENSE).
