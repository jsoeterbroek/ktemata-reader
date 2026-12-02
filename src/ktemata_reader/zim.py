"""Read-only ZIM library backend using python-libzim 3.x."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from libzim.reader import Archive

from .content import decode_html, parse_html
from .models import Article, Book

MAX_CONTENT_BYTES = 16 * 1024 * 1024
_HTML_TYPES = {"text/html", "application/xhtml+xml"}


class UnsupportedContent(RuntimeError):
    """The selected ZIM entry is not reader-compatible text."""


class ZimReader:
    def __init__(self, book: Book) -> None:
        self.book = book
        self.archive = Archive(str(book.path))

    def main_article(self) -> Article:
        if not self.archive.has_main_entry:
            raise RuntimeError(f"{self.book.title} has no main page")
        return self._article(self.archive.main_entry)

    def read_article(self, target: str) -> Article:
        return self._article(self.archive.get_entry_by_path(target))

    def _article(self, entry) -> Article:
        item = entry.get_item()  # Follows the complete redirect chain.
        mimetype = item.mimetype.split(";", 1)[0].strip().lower()
        if mimetype not in _HTML_TYPES | {"text/plain"}:
            raise UnsupportedContent(f"Cannot display {item.title or item.path}: {mimetype}")
        if item.size > MAX_CONTENT_BYTES:
            raise UnsupportedContent(f"{item.title or item.path} is too large to display")
        data = bytes(item.content)
        if mimetype == "text/plain":
            title = item.title or item.path
            text = decode_html(data)
            links = ()
        else:
            title = item.title or item.path
            text, links = parse_html(decode_html(data), item.path)
        return Article(title=title, path=item.path, text=text, links=links)


def filter_books(books: Iterable[Book], query: str) -> list[Book]:
    """Filter displayed titles and archive filenames like the admin archive filter."""
    items = list(books)
    needle = query.strip().casefold()
    if not needle:
        return items
    return [
        book for book in items
        if needle in book.title.casefold() or needle in book.path.name.casefold()
    ]


def open_book(book: Book) -> ZimReader:
    return ZimReader(book)


def _title(path: Path) -> str:
    try:
        value = Archive(str(path)).get_metadata("Title")
        return value.decode("utf-8", errors="replace").strip() or path.stem
    except (KeyError, OSError, RuntimeError):
        return path.stem


def discover_books(paths: Iterable[str | Path]) -> list[Book]:
    candidates: set[Path] = set()
    for value in paths:
        path = Path(value).expanduser()
        if path.is_dir():
            candidates.update(child.resolve() for child in path.glob("*.zim") if child.is_file())
        elif path.is_file() and path.suffix.lower() == ".zim":
            candidates.add(path.resolve())
    books = [Book(path=path, title=_title(path)) for path in candidates]
    return sorted(books, key=lambda book: (book.title.casefold(), str(book.path)))
