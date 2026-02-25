"""HTML cleaner: strips Wikipedia Parsoid clutter, sanitizes output."""

import re
from dataclasses import dataclass, field

from bs4 import BeautifulSoup, Comment, Tag


# --- Configuration ---

WIKI_BASE_URL = "https://en.wikipedia.org"

ALLOWED_TAGS: frozenset[str] = frozenset({
    "h1", "h2", "h3", "h4",
    "p", "ul", "ol", "li",
    "a", "strong", "em", "b", "i",
    "code", "pre", "blockquote",
    "br", "hr",
    "img",
    "table", "thead", "tbody", "tr", "th", "td", "caption",
    "dl", "dt", "dd",
    "sup", "sub",
})

ALLOWED_ATTRS: dict[str, list[str]] = {
    "a": ["href", "title", "rel", "target"],
    "img": ["src", "alt", "title"],
}


# --- Types ---

@dataclass
class CleanOptions:
    keep_images: bool = False
    keep_tables: bool = False
    keep_links: bool = True


@dataclass
class CleanResult:
    clean_html: str
    text: str
    removed_counts: dict[str, int] = field(default_factory=dict)


# --- Clutter selectors ---

_CLUTTER_SELECTORS: list[tuple[str, str]] = [
    ("sup.reference", "references"),
    ("sup.noprint", "references"),
    (".mw-editsection", "edit_sections"),
    (".hatnote", "hatnotes"),
    (".navbox", "navboxes"),
    (".navbox-styles", "navboxes"),
    (".sistersitebox", "sistersiteboxes"),
    (".sidebar", "sidebars"),
    (".mw-empty-elt", "empty_elements"),
    (".noprint", "noprint"),
    (".mw-cite-backlink", "references"),
    (".reflist", "reference_lists"),
    (".refbegin", "reference_lists"),
    (".references", "reference_lists"),
    ("#catlinks", "categories"),
    (".catlinks", "categories"),
    (".mw-authority-control", "authority_control"),
    (".portal", "portals"),
    (".mbox-small", "message_boxes"),
    (".ambox", "message_boxes"),
    (".tmbox", "message_boxes"),
    (".ombox", "message_boxes"),
    (".cmbox", "message_boxes"),
    (".dmbox", "message_boxes"),
    (".imbox", "message_boxes"),
    (".mw-indicators", "indicators"),
    (".mw-jump-link", "jump_links"),
    (".printfooter", "footers"),
    (".mw-footer", "footers"),
    ("#mw-navigation", "navigation"),
    (".mw-headline-anchor", "anchors"),
    ("link", "link_tags"),
    ("meta", "meta_tags"),
    ("style", "style_tags"),
    ("script", "scripts"),
]

_TOC_SELECTORS = ["#toc", ".toc", ".mw-table-of-contents", '[role="navigation"]', "nav"]
_INFOBOX_SELECTORS = [".infobox", ".infobox-above", ".infobox-data", ".wikitable.infobox"]
_IMAGE_SELECTORS = [".thumb", ".mw-file-element", ".mw-file-description", "figure", ".gallerybox", ".gallery"]
_TABLE_SELECTORS = ["table.wikitable", "table.sortable", "table"]


# --- Internal helpers ---

def _count_remove(soup: BeautifulSoup, selector: str, counts: dict[str, int], key: str) -> None:
    elements = soup.select(selector)
    if elements:
        counts[key] = counts.get(key, 0) + len(elements)
        for el in elements:
            el.decompose()


def _strip_attributes(tag: Tag, options: CleanOptions) -> None:
    allowed = set(ALLOWED_ATTRS.get(tag.name, []))
    if tag.name == "img" and not options.keep_images:
        allowed = set()

    for attr in [a for a in tag.attrs if a not in allowed]:
        del tag[attr]

    # Scrub Parsoid-specific rel values, keep only our nofollow
    if tag.name == "a" and "rel" in tag.attrs:
        rel_val = tag.get("rel", "")
        if isinstance(rel_val, list):
            rel_val = " ".join(rel_val)
        if "nofollow" not in rel_val:
            del tag["rel"]


def _normalize_links(soup: BeautifulSoup, base_url: str, keep_links: bool) -> None:
    for a_tag in soup.find_all("a"):
        href = a_tag.get("href", "")

        if not keep_links:
            a_tag.replace_with(a_tag.get_text())
            continue

        if href.startswith("./"):
            a_tag["href"] = base_url + "/wiki/" + href[2:]
        elif href.startswith("/"):
            a_tag["href"] = base_url + href
        elif href.startswith("#"):
            pass
        elif href.startswith("//"):
            a_tag["href"] = "https:" + href

        resolved = a_tag.get("href", "")
        if resolved.startswith("http") and "wikipedia.org" not in resolved:
            a_tag["rel"] = "nofollow noopener"
            a_tag["target"] = "_blank"


def _sanitize_tags(soup: BeautifulSoup, options: CleanOptions) -> None:
    allowed = set(ALLOWED_TAGS)
    if not options.keep_images:
        allowed.discard("img")
    if not options.keep_tables:
        allowed -= {"table", "thead", "tbody", "tr", "th", "td", "caption"}

    for tag in list(soup.find_all(True)):
        if tag.name not in allowed:
            tag.unwrap()


# --- Public API ---

def clean_html(raw_html: str, options: CleanOptions | None = None) -> CleanResult:
    """Clean Wikipedia Parsoid HTML into readable, sanitized output."""
    if options is None:
        options = CleanOptions()

    soup = BeautifulSoup(raw_html, "lxml")
    counts: dict[str, int] = {}

    # Phase 1: Remove clutter
    for comment in soup.find_all(string=lambda t: isinstance(t, Comment)):
        comment.extract()

    for selector, key in _CLUTTER_SELECTORS:
        _count_remove(soup, selector, counts, key)

    for sel in _TOC_SELECTORS:
        _count_remove(soup, sel, counts, "toc")

    for sel in _INFOBOX_SELECTORS:
        _count_remove(soup, sel, counts, "infoboxes")

    if not options.keep_images:
        for sel in _IMAGE_SELECTORS:
            _count_remove(soup, sel, counts, "images")

    if not options.keep_tables:
        for sel in _TABLE_SELECTORS:
            _count_remove(soup, sel, counts, "tables")

    # Phase 2: Normalize links
    _normalize_links(soup, WIKI_BASE_URL, options.keep_links)

    # Phase 3: Sanitize tags and attributes
    _sanitize_tags(soup, options)
    for tag in soup.find_all(True):
        if isinstance(tag, Tag):
            _strip_attributes(tag, options)

    # Remove empty tags
    for tag in list(soup.find_all(True)):
        if tag.name not in ("br", "hr", "img") and not tag.get_text(strip=True) and not tag.find("img"):
            tag.decompose()

    # Phase 4: Extract
    body = soup.find("body")
    content = body if body else soup

    clean = str(content)
    clean = re.sub(r"^<body[^>]*>", "", clean)
    clean = re.sub(r"</body>$", "", clean)
    clean = re.sub(r"<!DOCTYPE[^>]*>", "", clean)
    clean = re.sub(r"<html[^>]*>", "", clean)
    clean = re.sub(r"</html>", "", clean)
    clean = re.sub(r"<head[^>]*>.*?</head>", "", clean, flags=re.DOTALL)
    clean = re.sub(r"\n{3,}", "\n\n", clean)
    clean = clean.strip()

    plain_text = re.sub(r"\n{3,}", "\n\n", content.get_text(separator="\n")).strip()
    counts = {k: v for k, v in counts.items() if v > 0}

    return CleanResult(clean_html=clean, text=plain_text, removed_counts=counts)
