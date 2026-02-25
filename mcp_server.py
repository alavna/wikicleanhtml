"""WikiCleanHTML MCP Server — fetch and clean Wikipedia articles for Claude Code."""

import json
import logging
import re
from pathlib import Path

import httpx
from mcp.server.fastmcp import FastMCP

from cleaner import CleanOptions, clean_html

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("wikicleanhtml")

# --- Config ---

USER_AGENT = "WikiCleanHTML-MCP/1.0 (Claude Code tool; educational)"
WIKI_HTML_URL = "https://en.wikipedia.org/api/rest_v1/page/html/{title}"
WIKI_RANDOM_URL = (
    "https://en.wikipedia.org/w/api.php"
    "?action=query&list=random&rnnamespace=0&rnlimit=1&format=json"
)
OUTPUT_DIR = Path.home() / ".wikicleanhtml" / "articles"

mcp = FastMCP("WikiCleanHTML")


# --- Helpers ---

def _get_client() -> httpx.Client:
    return httpx.Client(
        headers={"User-Agent": USER_AGENT},
        timeout=20.0,
        follow_redirects=True,
    )


def _safe_filename(title: str) -> str:
    """Convert article title to a safe filename."""
    name = re.sub(r'[<>:"/\\|?*]', "_", title)
    name = re.sub(r"\s+", "_", name)
    return name[:200]


def _fetch_and_clean(
    title: str,
    keep_images: bool = False,
    keep_tables: bool = False,
    keep_links: bool = True,
) -> tuple[Path, dict]:
    """Fetch article HTML from Wikipedia, clean it, save to file. Returns (path, metadata)."""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    with _get_client() as client:
        encoded_title = title.replace(" ", "_")
        url = WIKI_HTML_URL.format(title=encoded_title)
        resp = client.get(url)
        resp.raise_for_status()
        raw_html = resp.text

    opts = CleanOptions(
        keep_images=keep_images,
        keep_tables=keep_tables,
        keep_links=keep_links,
    )
    result = clean_html(raw_html, opts)

    # Save cleaned HTML file
    filename = _safe_filename(title)
    html_path = OUTPUT_DIR / f"{filename}.html"
    html_path.write_text(result.clean_html, encoding="utf-8")

    # Save plain text alongside
    txt_path = OUTPUT_DIR / f"{filename}.txt"
    txt_path.write_text(result.text, encoding="utf-8")

    metadata = {
        "title": title,
        "source_url": f"https://en.wikipedia.org/wiki/{encoded_title}",
        "html_file": str(html_path),
        "text_file": str(txt_path),
        "html_length": len(result.clean_html),
        "text_length": len(result.text),
        "removed": result.removed_counts,
    }

    return html_path, metadata


# --- MCP Tools ---

@mcp.tool()
def wiki_fetch_article(
    title: str,
    keep_images: bool = False,
    keep_tables: bool = False,
    keep_links: bool = True,
) -> str:
    """Fetch a Wikipedia article by title, clean it, and save to a local file.

    Returns the file path and metadata. The cleaned HTML is saved at the path —
    read it with the Read tool if you need the content.

    Args:
        title: Wikipedia article title (e.g. "Insulin", "Istanbul")
        keep_images: Whether to preserve images in the output
        keep_tables: Whether to preserve tables in the output
        keep_links: Whether to preserve hyperlinks (text is always kept)
    """
    try:
        html_path, metadata = _fetch_and_clean(title, keep_images, keep_tables, keep_links)
        logger.info("Saved article '%s' to %s", title, html_path)
        return json.dumps(metadata, indent=2)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code == 404:
            return json.dumps({"error": f"Article not found: {title}"})
        return json.dumps({"error": f"Wikipedia API error: {exc.response.status_code}"})
    except httpx.RequestError as exc:
        return json.dumps({"error": f"Failed to reach Wikipedia: {exc}"})


@mcp.tool()
def wiki_fetch_random(
    keep_images: bool = False,
    keep_tables: bool = False,
    keep_links: bool = True,
) -> str:
    """Fetch a random Wikipedia article, clean it, and save to a local file.

    Returns the file path and metadata.

    Args:
        keep_images: Whether to preserve images in the output
        keep_tables: Whether to preserve tables in the output
        keep_links: Whether to preserve hyperlinks (text is always kept)
    """
    try:
        with _get_client() as client:
            resp = client.get(WIKI_RANDOM_URL)
            resp.raise_for_status()
            title = resp.json()["query"]["random"][0]["title"]
            logger.info("Random title: %s", title)

        html_path, metadata = _fetch_and_clean(title, keep_images, keep_tables, keep_links)
        logger.info("Saved random article '%s' to %s", title, html_path)
        return json.dumps(metadata, indent=2)
    except httpx.RequestError as exc:
        return json.dumps({"error": f"Failed to reach Wikipedia: {exc}"})


if __name__ == "__main__":
    mcp.run()
