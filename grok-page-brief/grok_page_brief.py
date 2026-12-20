#!/usr/bin/env python3
"""grok-page-brief: Offline page text extraction and optional xAI Grok briefing CLI.

Uses only the Python 3.10+ standard library.
"""

from __future__ import annotations

import argparse
import collections
import dataclasses
import html.parser
import json
import os
import pathlib
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

__version__ = "0.1.0"

XAI_API_URL = "https://api.x.ai/v1/chat/completions"
DEFAULT_MODEL = "grok-4"
DEFAULT_TOP_KEYWORDS = 8
DEFAULT_SENTENCES = 3
DEFAULT_MAX_CHARS = 12000
DEFAULT_TIMEOUT = 20
MAX_FETCH_BYTES = 2 * 1024 * 1024  # 2 MiB

SKIP_TAGS = frozenset(
    {
        "script",
        "style",
        "noscript",
        "svg",
        "canvas",
        "template",
        "iframe",
        "object",
        "embed",
        "nav",
        "footer",
        "aside",
        "form",
        "button",
        "select",
    }
)

BLOCK_TAGS = frozenset(
    {
        "address",
        "article",
        "blockquote",
        "br",
        "dd",
        "div",
        "dl",
        "dt",
        "figcaption",
        "figure",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "header",
        "hr",
        "li",
        "main",
        "ol",
        "p",
        "pre",
        "section",
        "table",
        "td",
        "th",
        "tr",
        "ul",
    }
)

STOPWORDS = frozenset(
    {
        "a",
        "about",
        "above",
        "across",
        "after",
        "again",
        "against",
        "all",
        "almost",
        "along",
        "also",
        "although",
        "always",
        "am",
        "among",
        "an",
        "and",
        "another",
        "any",
        "are",
        "around",
        "as",
        "at",
        "be",
        "became",
        "because",
        "become",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "cannot",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "done",
        "down",
        "during",
        "each",
        "either",
        "else",
        "even",
        "ever",
        "every",
        "few",
        "for",
        "from",
        "further",
        "get",
        "got",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "herself",
        "him",
        "himself",
        "his",
        "how",
        "however",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "keep",
        "kept",
        "less",
        "like",
        "likely",
        "made",
        "make",
        "makes",
        "many",
        "may",
        "me",
        "might",
        "more",
        "most",
        "much",
        "must",
        "my",
        "myself",
        "near",
        "need",
        "needs",
        "neither",
        "never",
        "new",
        "next",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "often",
        "on",
        "once",
        "one",
        "only",
        "onto",
        "or",
        "other",
        "others",
        "our",
        "ours",
        "ourselves",
        "out",
        "over",
        "own",
        "part",
        "per",
        "put",
        "rather",
        "same",
        "saw",
        "say",
        "says",
        "see",
        "she",
        "should",
        "since",
        "so",
        "some",
        "still",
        "such",
        "take",
        "taken",
        "than",
        "that",
        "the",
        "their",
        "theirs",
        "them",
        "themselves",
        "then",
        "there",
        "therefore",
        "these",
        "they",
        "thing",
        "things",
        "this",
        "those",
        "though",
        "through",
        "thus",
        "to",
        "together",
        "too",
        "toward",
        "towards",
        "under",
        "until",
        "up",
        "upon",
        "us",
        "use",
        "used",
        "using",
        "very",
        "via",
        "want",
        "was",
        "way",
        "we",
        "well",
        "were",
        "what",
        "when",
        "where",
        "whether",
        "which",
        "while",
        "who",
        "whom",
        "whose",
        "why",
        "will",
        "with",
        "within",
        "without",
        "would",
        "yet",
        "you",
        "your",
        "yours",
        "yourself",
    }
)

WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’-][A-Za-z0-9]+)*")
HTML_SNIFF_RE = re.compile(
    r"<!doctype\s+html|<html\b|<head\b|<body\b|<article\b|<main\b|<p\b|<div\b|<h1\b",
    re.IGNORECASE,
)
ABBREV_RE = re.compile(
    r"\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|vs|etc|e\.g|i\.e|Fig|No|Inc|Ltd|Corp|U\.S|U\.K)\.$",
    re.IGNORECASE,
)


class BriefError(Exception):
    """Domain error with a user-facing message."""


@dataclasses.dataclass
class ExtractedPage:
    title: str
    text: str
    source: str
    source_type: str  # "url", "html-file", or "text-file"


@dataclasses.dataclass
class TruncationInfo:
    text: str
    truncated: bool
    original_chars: int
    sent_chars: int

    @property
    def note(self) -> str | None:
        if not self.truncated:
            return None
        return (
            f"Text truncated from {self.original_chars:,} to {self.sent_chars:,} "
            f"characters before sending to xAI API."
        )


@dataclasses.dataclass
class AiBrief:
    model: str
    summary: str
    key_points: list[str]
    entities: list[str]
    truncation: TruncationInfo


class ReadableTextParser(html.parser.HTMLParser):
    """Stdlib HTML parser extracting title and readable body text."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_head = False
        self._in_title = False
        self._in_h1 = False
        self._primary_depth = 0  # inside <article> or <main>
        self._pre_depth = 0
        self._title_parts: list[str] = []
        self._h1_parts: list[str] = []
        self._body_chunks: list[str] = []
        self._primary_chunks: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag == "head":
            self._in_head = True
            return
        if tag == "title":
            self._in_title = True
            return
        if tag in SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0 or self._in_head:
            return
        if tag in ("article", "main"):
            self._primary_depth += 1
        if tag == "pre":
            self._pre_depth += 1
        if tag == "h1" and not self._h1_parts:
            self._in_h1 = True
        if tag in BLOCK_TAGS:
            self._append_break()

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "head":
            self._in_head = False
            return
        if tag == "title":
            self._in_title = False
            return
        if tag in SKIP_TAGS:
            if self._skip_depth > 0:
                self._skip_depth -= 1
            return
        if self._skip_depth > 0 or self._in_head:
            return
        if tag == "pre" and self._pre_depth > 0:
            self._pre_depth -= 1
        if tag == "h1" and self._in_h1:
            self._in_h1 = False
        if tag in BLOCK_TAGS:
            self._append_break()
        if tag in ("article", "main") and self._primary_depth > 0:
            self._primary_depth -= 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self._skip_depth == 0 and not self._in_head and tag in ("br", "hr"):
            self._append_break()

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self._title_parts.append(data)
            return
        if self._skip_depth > 0 or self._in_head:
            return
        if self._in_h1:
            self._h1_parts.append(data)
        chunk = data if self._pre_depth > 0 else re.sub(r"\s+", " ", data)
        self._body_chunks.append(chunk)
        if self._primary_depth > 0:
            self._primary_chunks.append(chunk)

    def _append_break(self) -> None:
        self._body_chunks.append("\n")
        if self._primary_depth > 0:
            self._primary_chunks.append("\n")

    def get_title(self) -> str:
        raw_title = _collapse_inline("".join(self._title_parts))
        if raw_title:
            return raw_title
        return _collapse_inline("".join(self._h1_parts))

    def get_text(self) -> str:
        primary_text = _normalize_text("".join(self._primary_chunks))
        if count_words(primary_text) >= 20:
            return primary_text
        return _normalize_text("".join(self._body_chunks))


def _collapse_inline(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _normalize_text(text: str) -> str:
    lines: list[str] = []
    for raw_line in text.splitlines():
        cleaned = re.sub(r"[ \t\r\f\v]+", " ", raw_line).strip()
        if cleaned:
            lines.append(cleaned)
    return "\n\n".join(lines)


def extract_html(raw_html: str) -> tuple[str, str]:
    """Return (title, readable_text) extracted from an HTML string."""
    parser = ReadableTextParser()
    parser.feed(raw_html)
    parser.close()
    return parser.get_title(), parser.get_text()


def tokenize_words(text: str) -> list[str]:
    """Return word tokens extracted from text."""
    return WORD_RE.findall(text)


def count_words(text: str) -> int:
    return len(tokenize_words(text))


def extract_keywords(text: str, top_n: int = DEFAULT_TOP_KEYWORDS) -> list[tuple[str, int]]:
    """Return top_n (keyword, count) pairs sorted by frequency then alphabetically."""
    if top_n <= 0:
        return []
    counts: collections.Counter[str] = collections.Counter()
    for token in tokenize_words(text):
        word = token.lower().strip("'-’")
        if len(word) < 3 or word.isdigit() or word in STOPWORDS:
            continue
        counts[word] += 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return ranked[:top_n]


def split_sentences(text: str) -> list[str]:
    """Split normalized paragraphs into sentences using lightweight heuristics."""
    sentences: list[str] = []
    for paragraph in text.splitlines():
        paragraph = _collapse_inline(paragraph)
        if not paragraph:
            continue
        parts = re.split(r"(?<=[.!?])\s+", paragraph)
        buffer = ""
        for part in parts:
            part = part.strip()
            if not part:
                continue
            if buffer:
                candidate = f"{buffer} {part}"
            else:
                candidate = part
            if ABBREV_RE.search(candidate):
                buffer = candidate
            else:
                sentences.append(candidate)
                buffer = ""
        if buffer:
            sentences.append(buffer)
    return sentences


def extractive_summary(text: str, max_sentences: int = DEFAULT_SENTENCES) -> list[str]:
    """Select the highest-scoring sentences in their original order."""
    if max_sentences <= 0:
        return []
    sentences = split_sentences(text)
    if not sentences:
        return []
    if len(sentences) <= max_sentences:
        return sentences

    freq: collections.Counter[str] = collections.Counter()
    sentence_words: list[list[str]] = []
    for sentence in sentences:
        words = [
            tok.lower().strip("'-’")
            for tok in tokenize_words(sentence)
            if len(tok) >= 3 and not tok.isdigit() and tok.lower().strip("'-’") not in STOPWORDS
        ]
        sentence_words.append(words)
        freq.update(words)

    if not freq:
        return sentences[:max_sentences]

    scored: list[tuple[float, int, str]] = []
    for idx, (sentence, words) in enumerate(zip(sentences, sentence_words)):
        total_words = count_words(sentence)
        if not words:
            score = 0.0
        else:
            score = sum(freq[w] for w in words) / (max(total_words, 1) ** 0.35)
        # Prefer complete prose sentences over short heading fragments/bylines.
        if total_words < 5:
            score *= 0.25
        elif not sentence.endswith((".", "!", "?", '"', "”", "'", "’")):
            score *= 0.35
        scored.append((score, idx, sentence))

    top = sorted(scored, key=lambda item: (-item[0], item[1]))[:max_sentences]
    top_in_order = sorted(top, key=lambda item: item[1])
    return [sentence for _, _, sentence in top_in_order]


def truncate_text(text: str, max_chars: int = DEFAULT_MAX_CHARS) -> TruncationInfo:
    """Truncate extracted text to at most max_chars on a clean word boundary when possible."""
    if max_chars <= 0:
        raise BriefError("--max-chars must be a positive integer.")
    original_len = len(text)
    if original_len <= max_chars:
        return TruncationInfo(
            text=text,
            truncated=False,
            original_chars=original_len,
            sent_chars=original_len,
        )
    window = text[:max_chars]
    # Prefer cutting at a paragraph or whitespace boundary near the end of the window.
    split_pos = max(window.rfind("\n"), window.rfind(" "))
    if split_pos >= int(max_chars * 0.8):
        window = window[:split_pos]
    trimmed = window.rstrip()
    return TruncationInfo(
        text=trimmed,
        truncated=True,
        original_chars=original_len,
        sent_chars=len(trimmed),
    )


def _is_url_like(source: str) -> bool:
    parsed = urllib.parse.urlparse(source)
    return bool(parsed.scheme) and ("://" in source or parsed.scheme.lower() in ("file", "data", "javascript"))


def _charset_from_header(content_type: str | None) -> str:
    if not content_type:
        return "utf-8"
    match = re.search(r"charset=([^\s;\"']+)", content_type, re.IGNORECASE)
    if not match:
        return "utf-8"
    return match.group(1).strip()


def fetch_url(url: str, timeout: int = DEFAULT_TIMEOUT) -> tuple[str, str]:
    """Fetch a public HTTP(S) page and return (decoded_body, content_type)."""
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        raise BriefError(f"Only http:// and https:// URLs are supported: {url}")

    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"grok-page-brief/{__version__} (+https://github.com/Chenwinny/grok-page-brief)",
            "Accept": "text/html,text/plain;q=0.9,*/*;q=0.1",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            content_type = response.headers.get("Content-Type", "")
            raw = response.read(MAX_FETCH_BYTES + 1)
            if len(raw) > MAX_FETCH_BYTES:
                raise BriefError(f"Response exceeds {MAX_FETCH_BYTES:,} byte limit: {url}")
    except urllib.error.HTTPError as exc:
        raise BriefError(f"HTTP error {exc.code} while fetching {url}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise BriefError(f"Network error while fetching {url}: {exc.reason}") from exc
    except TimeoutError as exc:
        raise BriefError(f"Timed out after {timeout}s while fetching {url}.") from exc

    charset = _charset_from_header(content_type)
    try:
        decoded = raw.decode(charset, errors="replace")
    except LookupError:
        decoded = raw.decode("utf-8", errors="replace")
    return decoded, content_type


def load_source(source: str, timeout: int = DEFAULT_TIMEOUT) -> ExtractedPage:
    """Load and extract readable text from a public URL or local HTML/text file."""
    if _is_url_like(source):
        body, content_type = fetch_url(source, timeout=timeout)
        is_html = "html" in content_type.lower() or bool(HTML_SNIFF_RE.search(body))
        if is_html:
            title, text = extract_html(body)
        else:
            title, text = source, _normalize_text(body)
        if not title:
            title = source
        return ExtractedPage(title=title, text=text, source=source, source_type="url")

    path = pathlib.Path(source).expanduser()
    if not path.exists():
        raise BriefError(f"File not found: {source}")
    if path.is_dir():
        raise BriefError(f"Expected a file, got a directory: {source}")
    try:
        raw_content = path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise BriefError(f"Unable to read file {source}: {exc}") from exc

    suffix = path.suffix.lower()
    is_html = suffix in (".html", ".htm", ".xhtml") or (
        suffix not in (".txt", ".md", ".log") and bool(HTML_SNIFF_RE.search(raw_content))
    )
    if is_html:
        title, text = extract_html(raw_content)
        source_type = "html-file"
    else:
        title = path.stem.replace("_", " ").replace("-", " ").strip() or path.name
        text = _normalize_text(raw_content)
        source_type = "text-file"
    if not title:
        title = path.name
    return ExtractedPage(title=title, text=text, source=str(path), source_type=source_type)


def _strip_code_fences(content: str) -> str:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    return text.strip()


def _parse_ai_payload(content: str) -> tuple[str, list[str], list[str]]:
    cleaned = _strip_code_fences(content)
    try:
        parsed = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise BriefError(f"xAI API returned non-JSON brief content: {exc.msg}") from exc

    if not isinstance(parsed, dict):
        raise BriefError("xAI API brief JSON must be an object.")

    summary = parsed.get("summary", "")
    if not isinstance(summary, str):
        summary = str(summary)
    summary = summary.strip()

    def _to_str_list(value: Any) -> list[str]:
        if isinstance(value, list):
            return [str(item).strip() for item in value if str(item).strip()]
        if isinstance(value, str) and value.strip():
            return [value.strip()]
        return []

    key_points = _to_str_list(parsed.get("key_points"))
    entities = _to_str_list(parsed.get("entities"))
    return summary, key_points, entities


def call_grok_api(
    page: ExtractedPage,
    *,
    model: str = DEFAULT_MODEL,
    max_chars: int = DEFAULT_MAX_CHARS,
    timeout: int = DEFAULT_TIMEOUT,
) -> AiBrief:
    """Send truncated extracted text to xAI Grok API using XAI_API_KEY env var only."""
    api_key = os.environ.get("XAI_API_KEY", "").strip()
    if not api_key:
        raise BriefError(
            "XAI_API_KEY environment variable is not set. "
            "Export XAI_API_KEY to use --ai mode."
        )

    truncation = truncate_text(page.text, max_chars=max_chars)
    user_parts = [f"Title: {page.title}", f"Source: {page.source}"]
    if truncation.note:
        user_parts.append(f"Note: {truncation.note}")
    user_parts.append("")
    user_parts.append(truncation.text)

    payload = {
        "model": model,
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a concise research analyst. Read the provided extracted page text "
                    "and return strictly a JSON object with keys: "
                    '"summary" (string, 2-4 sentences), '
                    '"key_points" (array of 3-6 concise strings), and '
                    '"entities" (array of notable people, organizations, products, places, or dates). '
                    "Rely only on the provided text."
                ),
            },
            {
                "role": "user",
                "content": "\n".join(user_parts),
            },
        ],
    }

    body = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        XAI_API_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"grok-page-brief/{__version__}",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw_resp = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        raise BriefError(f"xAI API returned HTTP {exc.code}: {exc.reason}") from exc
    except urllib.error.URLError as exc:
        raise BriefError(f"Network error contacting xAI API: {exc.reason}") from exc
    except TimeoutError as exc:
        raise BriefError(f"Timed out after {timeout}s contacting xAI API.") from exc

    try:
        data = json.loads(raw_resp)
        content = data["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise BriefError("Unexpected response structure from xAI API.") from exc

    if not isinstance(content, str) or not content.strip():
        raise BriefError("xAI API returned an empty message.")

    summary, key_points, entities = _parse_ai_payload(content)
    return AiBrief(
        model=model,
        summary=summary,
        key_points=key_points,
        entities=entities,
        truncation=truncation,
    )


def build_report(
    page: ExtractedPage,
    *,
    top_keywords: int = DEFAULT_TOP_KEYWORDS,
    sentences: int = DEFAULT_SENTENCES,
    ai_brief: AiBrief | None = None,
) -> dict[str, Any]:
    """Assemble the offline analysis and optional AI brief into a dictionary."""
    keywords = extract_keywords(page.text, top_n=top_keywords)
    summary_sentences = extractive_summary(page.text, max_sentences=sentences)
    report: dict[str, Any] = {
        "title": page.title,
        "source": page.source,
        "source_type": page.source_type,
        "word_count": count_words(page.text),
        "char_count": len(page.text),
        "top_keywords": [{"keyword": k, "count": c} for k, c in keywords],
        "extractive_summary": summary_sentences,
    }
    if ai_brief is not None:
        report["ai_brief"] = {
            "model": ai_brief.model,
            "summary": ai_brief.summary,
            "key_points": ai_brief.key_points,
            "entities": ai_brief.entities,
            "truncated": ai_brief.truncation.truncated,
            "original_chars": ai_brief.truncation.original_chars,
            "sent_chars": ai_brief.truncation.sent_chars,
            "note": ai_brief.truncation.note,
        }
    return report


def format_report(report: dict[str, Any]) -> str:
    """Format a report dict as clean human-readable terminal text."""
    lines = [
        f"Title:      {report['title']}",
        f"Source:     {report['source']} ({report['source_type']})",
        f"Word Count: {report['word_count']:,}",
    ]
    keywords = report["top_keywords"]
    if keywords:
        kw_str = ", ".join(f"{item['keyword']} ({item['count']})" for item in keywords)
    else:
        kw_str = "(none)"
    lines.append(f"Keywords:   {kw_str}")
    lines.append("")
    lines.append("Extractive Summary:")
    if report["extractive_summary"]:
        for sentence in report["extractive_summary"]:
            lines.append(f"- {sentence}")
    else:
        lines.append("- (no readable sentences extracted)")

    ai_brief = report.get("ai_brief")
    if ai_brief is not None:
        lines.append("")
        lines.append(f"AI Brief ({ai_brief['model']}):")
        if ai_brief["note"]:
            lines.append(f"Note: {ai_brief['note']}")
        lines.append(f"Summary: {ai_brief['summary'] or '(empty)'}")
        lines.append("Key Points:")
        if ai_brief["key_points"]:
            for point in ai_brief["key_points"]:
                lines.append(f"- {point}")
        else:
            lines.append("- (none)")
        entities = ", ".join(ai_brief["entities"]) if ai_brief["entities"] else "(none)"
        lines.append(f"Entities: {entities}")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="grok-page-brief",
        description=(
            "Extract readable text from a public web page or local HTML/text file "
            "and print an offline summary, with optional xAI Grok API briefing."
        ),
    )
    parser.add_argument(
        "source",
        help="Public http(s) URL or path to a local HTML/text file.",
    )
    parser.add_argument(
        "--top-keywords",
        type=int,
        default=DEFAULT_TOP_KEYWORDS,
        metavar="N",
        help=f"Number of top keywords to print (default: {DEFAULT_TOP_KEYWORDS}).",
    )
    parser.add_argument(
        "--sentences",
        type=int,
        default=DEFAULT_SENTENCES,
        metavar="N",
        help=f"Number of sentences in the extractive summary (default: {DEFAULT_SENTENCES}).",
    )
    parser.add_argument(
        "--ai",
        action="store_true",
        help=(
            "Send extracted text (truncated if needed) to the xAI Grok API. "
            "Reads API key ONLY from the XAI_API_KEY environment variable."
        ),
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"xAI model to use with --ai (default: {DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--max-chars",
        type=int,
        default=DEFAULT_MAX_CHARS,
        metavar="N",
        help=f"Maximum characters sent to xAI API in --ai mode (default: {DEFAULT_MAX_CHARS}).",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=DEFAULT_TIMEOUT,
        metavar="SECONDS",
        help=f"HTTP timeout in seconds (default: {DEFAULT_TIMEOUT}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print structured JSON output.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.top_keywords < 0:
            raise BriefError("--top-keywords must be 0 or greater.")
        if args.sentences < 0:
            raise BriefError("--sentences must be 0 or greater.")
        if args.max_chars <= 0:
            raise BriefError("--max-chars must be a positive integer.")
        if args.timeout <= 0:
            raise BriefError("--timeout must be a positive integer.")

        if args.ai and not os.environ.get("XAI_API_KEY", "").strip():
            raise BriefError(
                "XAI_API_KEY environment variable is not set. "
                "Export XAI_API_KEY to use --ai mode."
            )

        page = load_source(args.source, timeout=args.timeout)
        if not page.text:
            raise BriefError(f"No readable text extracted from: {args.source}")

        ai_brief: AiBrief | None = None
        if args.ai:
            ai_brief = call_grok_api(
                page,
                model=args.model,
                max_chars=args.max_chars,
                timeout=args.timeout,
            )

        report = build_report(
            page,
            top_keywords=args.top_keywords,
            sentences=args.sentences,
            ai_brief=ai_brief,
        )
    except BriefError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(format_report(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
