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
    """Filter displayed titles, authors, and archive filenames."""
    items = list(books)
    needle = query.strip().casefold()
    if not needle:
        return items
    return [
        book for book in items
        if needle in f"{book.title}\n{book.author}\n{book.path.name}".casefold()
    ]


def open_book(book: Book) -> ZimReader:
    return ZimReader(book)


def _metadata_text(archive: Archive, name: str) -> str:
    try:
        return archive.get_metadata(name).decode("utf-8", errors="replace").strip()
    except (KeyError, OSError, RuntimeError):
        return ""


def _book_metadata(path: Path) -> tuple[str, str]:
    try:
        archive = Archive(str(path))
    except (OSError, RuntimeError):
        return path.stem, ""
    title = _metadata_text(archive, "Title") or path.stem
    author = _metadata_text(archive, "Creator") or _metadata_text(archive, "Author")
    return title, author


def discover_books(paths: Iterable[str | Path]) -> list[Book]:
    candidates: set[Path] = set()
    for value in paths:
        path = Path(value).expanduser()
        if path.is_dir():
            candidates.update(child.resolve() for child in path.glob("*.zim") if child.is_file())
        elif path.is_file() and path.suffix.lower() == ".zim":
            candidates.add(path.resolve())
    books = []
    for path in candidates:
        title, author = _book_metadata(path)
        books.append(Book(path=path, title=title, author=author))
    return sorted(books, key=lambda book: (book.title.casefold(), book.author.casefold(), str(book.path)))
