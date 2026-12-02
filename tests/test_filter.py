from pathlib import Path

from ktemata_reader.models import Book
from ktemata_reader.zim import filter_books


BOOKS = [
    Book(Path("/srv/kiwix/zim/wikipedia_en.zim"), "Wikipedia English"),
    Book(Path("/srv/kiwix/zim/gutenberg_en.zim"), "Project Gutenberg"),
    Book(Path("/srv/kiwix/zim/wikivoyage.zim"), "Travel guide"),
    Book(
        Path("/srv/kiwix/zim/farewell_to_arms.zim"),
        "Farewell to Arms",
        "Ernest Hemingway",
    ),
]


def test_filter_is_trimmed_case_insensitive_and_matches_titles_authors_and_filenames():
    assert filter_books(BOOKS, "  wikipedia  ") == [BOOKS[0]]
    assert filter_books(BOOKS, "GUTENBERG") == [BOOKS[1]]
    assert filter_books(BOOKS, "travel") == [BOOKS[2]]
    assert filter_books(BOOKS, "wikivoyage.zim") == [BOOKS[2]]
    assert filter_books(BOOKS, "Ernest") == [BOOKS[3]]
    assert BOOKS[3].display_title == "Farewell to Arms, Ernest Hemingway"


def test_empty_filter_restores_all_books_and_no_match_keeps_actions_available():
    assert filter_books(BOOKS, "   ") == BOOKS
    assert filter_books(BOOKS, "") == BOOKS
    assert filter_books(BOOKS, "not present") == []
