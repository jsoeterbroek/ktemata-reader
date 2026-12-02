"""Small HTML-to-text conversion and ZIM link resolution."""
from __future__ import annotations

import re
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urljoin, urlsplit

from .models import Link

_BLOCK_TAGS = {
    "address", "article", "aside", "blockquote", "br", "dd", "div", "dl", "dt",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6",
    "header", "hr", "li", "main", "nav", "ol", "p", "pre", "section", "table", "td",
    "th", "tr", "ul",
}
_IGNORED_TAGS = {"head", "script", "style", "noscript", "template", "svg"}
_SPACE_RE = re.compile(r"[ \t\f\v]+")


def resolve_link(current_path: str, href: str) -> str | None:
    """Resolve an internal HTML link without interpreting old ZIM namespaces."""
    try:
        link = urlsplit(href.strip())
    except ValueError:
        return None
    if link.scheme or link.netloc or not link.path:
        return None
    base = "/" + quote(current_path, safe="/")
    joined = urlsplit(urljoin(base, link.path)).path
    try:
        return unquote(joined.lstrip("/"), encoding="utf-8", errors="strict")
    except UnicodeDecodeError:
        return None


class _ContentParser(HTMLParser):
    def __init__(self, current_path: str) -> None:
        super().__init__(convert_charrefs=True)
        self.current_path = current_path
        self.parts: list[str] = []
        self.links: list[Link] = []
        self.seen_targets: set[str] = set()
        self.ignored_depth = 0
        self.anchor_href: str | None = None
        self.anchor_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if tag in _IGNORED_TAGS:
            self.ignored_depth += 1
            return
        if self.ignored_depth:
            return
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")
            if self.anchor_href is not None:
                self.anchor_parts.append(" ")
        if tag == "a":
            self.anchor_href = dict(attrs).get("href") or ""
            self.anchor_parts = []

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag.lower() not in {"br", "hr", "img", "input", "meta", "link"}:
            self.handle_endtag(tag)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag in _IGNORED_TAGS:
            self.ignored_depth = max(0, self.ignored_depth - 1)
            return
        if self.ignored_depth:
            return
        if tag == "a" and self.anchor_href is not None:
            target = resolve_link(self.current_path, self.anchor_href)
            label = _clean_text("".join(self.anchor_parts))
            if target and target not in self.seen_targets:
                self.links.append(Link(label=label or target, target=target))
                self.seen_targets.add(target)
            self.anchor_href = None
            self.anchor_parts = []
        if tag in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self.ignored_depth:
            return
        self.parts.append(data)
        if self.anchor_href is not None:
            self.anchor_parts.append(data)


def _clean_text(value: str) -> str:
    lines = [_SPACE_RE.sub(" ", line).strip() for line in value.splitlines()]
    return "\n".join(line for line in lines if line)


def decode_html(data: bytes) -> str:
    """ZIM HTML is normally UTF-8; replace malformed sequences rather than fail."""
    return data.decode("utf-8", errors="replace")


def parse_html(html: str, current_path: str) -> tuple[str, tuple[Link, ...]]:
    parser = _ContentParser(current_path)
    parser.feed(html)
    parser.close()
    return _clean_text("".join(parser.parts)), tuple(parser.links)
