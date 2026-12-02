from libzim.writer import Creator, Hint, Item, StringProvider

from ktemata_reader.models import Book
from ktemata_reader.zim import discover_books, open_book


class HtmlItem(Item):
    def __init__(self, path, title, html):
        super().__init__()
        self.path = path
        self.title = title
        self.html = html

    def get_path(self):
        return self.path

    def get_title(self):
        return self.title

    def get_mimetype(self):
        return "text/html"

    def get_contentprovider(self):
        return StringProvider(self.html)

    def get_hints(self):
        return {Hint.FRONT_ARTICLE: 1}


def test_reads_a_real_zim_main_page_and_follows_its_link(tmp_path):
    path = tmp_path / "reader.zim"
    with Creator(str(path)) as creator:
        creator.add_metadata("Title", "Reader smoke library")
        creator.add_metadata("Creator", "Ernest Hemingway")
        creator.set_mainpath("home")
        creator.add_item(HtmlItem(
            "home", "Home", '<h1>Offline</h1><a href="guide/Next%20Page">Next</a>'
        ))
        creator.add_item(HtmlItem("guide/Next Page", "Next", "<p>Article text</p>"))

    reader = open_book(Book(path=path, title="Reader smoke library"))
    home = reader.main_article()
    assert home.text == "Offline\nNext"
    assert home.links[0].target == "guide/Next Page"
    assert reader.read_article(home.links[0].target).text == "Article text"

    books = discover_books([tmp_path])
    assert books[0].author == "Ernest Hemingway"
    assert books[0].display_title == "Reader smoke library, Ernest Hemingway"
