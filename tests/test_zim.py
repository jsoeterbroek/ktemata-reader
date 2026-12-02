from pathlib import Path
from unittest.mock import patch

import pytest

from ktemata_reader.models import Book
from ktemata_reader.zim import MAX_CONTENT_BYTES, UnsupportedContent, discover_books, open_book


class FakeItem:
    def __init__(self, path="A/Start", title="Start", mimetype="text/html", data=b"<p>Hello</p>", size=None):
        self.path = path
        self.title = title
        self.mimetype = mimetype
        self.content = memoryview(data)
        self.size = len(data) if size is None else size


class FakeEntry:
    def __init__(self, item):
        self.item = item

    def get_item(self):
        return self.item


class FakeArchive:
    item = FakeItem(data=b'<p>Hello</p><a href="Next">Next</a>')

    def __init__(self, _path):
        self.has_main_entry = True
        self.main_entry = FakeEntry(self.item)

    def get_metadata(self, name):
        return {
            "Title": b"Offline library",
            "Creator": b"Ktemata project",
        }[name]

    def get_entry_by_path(self, path):
        assert path == "A/Next"
        return FakeEntry(FakeItem(path=path, title="Next", data=b"<p>Next</p>"))


def test_main_article_uses_final_item_path_for_relative_links():
    book = Book(Path("library.zim"), "Offline library")
    with patch("ktemata_reader.zim.Archive", FakeArchive):
        article = open_book(book).main_article()
    assert article.title == "Start"
    assert article.text == "Hello\nNext"
    assert article.links[0].target == "A/Next"


def test_rejects_media_before_allocating_content():
    book = Book(Path("library.zim"), "Offline library")
    FakeArchive.item = FakeItem(mimetype="image/png", data=b"not decoded")
    try:
        with patch("ktemata_reader.zim.Archive", FakeArchive):
            with pytest.raises(UnsupportedContent, match="image/png"):
                open_book(book).main_article()
    finally:
        FakeArchive.item = FakeItem(data=b'<p>Hello</p><a href="Next">Next</a>')


def test_rejects_oversized_entry_before_reading_content():
    book = Book(Path("library.zim"), "Offline library")
    item = FakeItem(size=MAX_CONTENT_BYTES + 1)
    with patch("ktemata_reader.zim.Archive", FakeArchive):
        with patch.object(FakeArchive, "item", item):
            with pytest.raises(UnsupportedContent, match="too large"):
                open_book(book).main_article()


def test_discovers_zim_files_and_uses_archive_title(tmp_path):
    first = tmp_path / "b.zim"
    first.write_bytes(b"")
    (tmp_path / "ignored.txt").write_text("no")
    with patch("ktemata_reader.zim.Archive", FakeArchive):
        books = discover_books([tmp_path])
    assert books == [Book(path=first.resolve(), title="Offline library", author="Ktemata project")]
