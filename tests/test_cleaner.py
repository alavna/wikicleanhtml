"""Unit tests for the HTML cleaner."""

import sys
from pathlib import Path

# Ensure backend package is importable
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest
from cleaner import CleanOptions, clean_html


# --- Fixtures: synthetic Wikipedia-like HTML fragments ---

BASIC_ARTICLE = """
<html><body>
<h1>Insulin</h1>
<p>Insulin is a peptide hormone.<sup class="reference"><a href="#cite_note-1">[1]</a></sup></p>
<p>It regulates metabolism.<sup class="reference"><a href="#cite_note-2">[2]</a></sup></p>
<h2>History<span class="mw-editsection">[edit]</span></h2>
<p>Frederick Banting discovered insulin in 1921.</p>
<div class="hatnote">Main article: <a href="/wiki/History_of_insulin">History of insulin</a></div>
<ul><li>Item one</li><li>Item two</li></ul>
</body></html>
"""

ARTICLE_WITH_INFOBOX = """
<html><body>
<table class="infobox"><tr><td>Infobox content</td></tr></table>
<h1>Diabetes</h1>
<p>Diabetes mellitus is a group of metabolic diseases.</p>
<table class="navbox"><tr><td>Nav content</td></tr></table>
</body></html>
"""

ARTICLE_WITH_TOC_AND_IMAGES = """
<html><body>
<div id="toc"><h2>Contents</h2><ul><li>Section 1</li></ul></div>
<h1>Istanbul</h1>
<p>Istanbul is the most populous city in Turkey.</p>
<figure class="thumb"><img src="/static/images/istanbul.jpg" alt="Istanbul"/></figure>
<p>It straddles the Bosphorus strait.</p>
</body></html>
"""

ARTICLE_WITH_SCRIPTS = """
<html><body>
<h1>Test</h1>
<p onclick="alert('xss')">Safe paragraph.</p>
<script>alert('bad')</script>
<iframe src="evil.com"></iframe>
<p style="color:red">Styled text</p>
<a href="/wiki/Link" onmouseover="hack()">Good link</a>
</body></html>
"""

ARTICLE_WITH_TABLES = """
<html><body>
<h1>Data</h1>
<table class="wikitable"><tr><th>Col</th></tr><tr><td>Val</td></tr></table>
<p>After table.</p>
</body></html>
"""

ARTICLE_WITH_RELATIVE_LINKS = """
<html><body>
<h1>Links</h1>
<p><a href="/wiki/Insulin">Insulin</a> and <a href="https://example.com">External</a>.</p>
</body></html>
"""


class TestReferenceRemoval:
    def test_removes_citation_markers(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert "[1]" not in result.clean_html
        assert "[2]" not in result.clean_html
        assert "sup" not in result.clean_html

    def test_counts_removed_references(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert result.removed_counts.get("references", 0) >= 2


class TestEditSectionRemoval:
    def test_removes_edit_sections(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert "[edit]" not in result.clean_html
        assert "mw-editsection" not in result.clean_html


class TestHatnoteRemoval:
    def test_removes_hatnotes(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert "hatnote" not in result.clean_html
        assert "Main article:" not in result.clean_html


class TestInfoboxAndNavbox:
    def test_removes_infobox(self) -> None:
        result = clean_html(ARTICLE_WITH_INFOBOX)
        assert "Infobox content" not in result.clean_html
        assert result.removed_counts.get("infoboxes", 0) >= 1

    def test_removes_navbox(self) -> None:
        result = clean_html(ARTICLE_WITH_INFOBOX)
        assert "Nav content" not in result.clean_html
        assert result.removed_counts.get("navboxes", 0) >= 1


class TestTOCRemoval:
    def test_removes_toc(self) -> None:
        result = clean_html(ARTICLE_WITH_TOC_AND_IMAGES)
        assert "Contents" not in result.clean_html
        assert result.removed_counts.get("toc", 0) >= 1


class TestImageHandling:
    def test_removes_images_by_default(self) -> None:
        result = clean_html(ARTICLE_WITH_TOC_AND_IMAGES, CleanOptions(keep_images=False))
        assert "<img" not in result.clean_html

    def test_keeps_images_when_requested(self) -> None:
        result = clean_html(ARTICLE_WITH_TOC_AND_IMAGES, CleanOptions(keep_images=True))
        assert "<img" in result.clean_html


class TestTableHandling:
    def test_removes_tables_by_default(self) -> None:
        result = clean_html(ARTICLE_WITH_TABLES, CleanOptions(keep_tables=False))
        assert "<table" not in result.clean_html

    def test_keeps_tables_when_requested(self) -> None:
        result = clean_html(ARTICLE_WITH_TABLES, CleanOptions(keep_tables=True))
        assert "<table" in result.clean_html


class TestSanitization:
    def test_removes_scripts(self) -> None:
        result = clean_html(ARTICLE_WITH_SCRIPTS)
        assert "<script" not in result.clean_html
        assert "alert" not in result.clean_html

    def test_removes_event_handlers(self) -> None:
        result = clean_html(ARTICLE_WITH_SCRIPTS)
        assert "onclick" not in result.clean_html
        assert "onmouseover" not in result.clean_html

    def test_removes_inline_styles(self) -> None:
        result = clean_html(ARTICLE_WITH_SCRIPTS)
        assert "style=" not in result.clean_html

    def test_removes_iframes(self) -> None:
        result = clean_html(ARTICLE_WITH_SCRIPTS)
        assert "<iframe" not in result.clean_html


class TestLinkNormalization:
    def test_converts_relative_to_absolute(self) -> None:
        result = clean_html(ARTICLE_WITH_RELATIVE_LINKS)
        assert "https://en.wikipedia.org/wiki/Insulin" in result.clean_html

    def test_external_links_get_nofollow(self) -> None:
        result = clean_html(ARTICLE_WITH_RELATIVE_LINKS)
        assert 'rel="nofollow noopener"' in result.clean_html

    def test_removes_links_when_option_off(self) -> None:
        result = clean_html(ARTICLE_WITH_RELATIVE_LINKS, CleanOptions(keep_links=False))
        assert "<a" not in result.clean_html
        # But text content is preserved
        assert "Insulin" in result.text


class TestPreservesStructure:
    def test_preserves_headings(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert "<h1>" in result.clean_html or "<h1" in result.clean_html
        assert "Insulin" in result.clean_html

    def test_preserves_paragraphs(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert "<p>" in result.clean_html
        assert "peptide hormone" in result.clean_html

    def test_preserves_lists(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert "<ul>" in result.clean_html
        assert "<li>" in result.clean_html
        assert "Item one" in result.clean_html


class TestPlainText:
    def test_returns_plain_text(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert "Insulin" in result.text
        assert "peptide hormone" in result.text
        assert "<" not in result.text  # no HTML tags in text

    def test_no_citation_in_text(self) -> None:
        result = clean_html(BASIC_ARTICLE)
        assert "[1]" not in result.text
        assert "[2]" not in result.text
