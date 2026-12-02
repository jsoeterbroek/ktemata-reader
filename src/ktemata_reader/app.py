"""Fullscreen, arrow-key-only Kivy user interface for Ktemata Reader."""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
from collections.abc import Sequence
from pathlib import Path

os.environ.setdefault("KIVY_NO_ARGS", "1")

from kivy.config import Config

Config.set("graphics", "show_cursor", "0")
Config.set("input", "mouse", "mouse,disable_multitouch")

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.graphics import Color, Rectangle
from kivy.properties import ObjectProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.label import Label
from kivy.uix.scrollview import ScrollView
from kivy.uix.textinput import TextInput

from . import __version__
from .models import Article, Book
from .update import Updater
from .zim import ZimReader, discover_books, filter_books, open_book

DEFAULT_ZIM_PATH = "/srv/kiwix/zim"

PALETTES = {
    "dark": {
        "bg": "#10161c",
        "panel": "#18212a",
        "panel2": "#1c2731",
        "fg": "#f2ebe0",
        "muted": "#9fabb6",
        "faint": "#6f7c87",
        "line": "#2a3742",
        "accent": "#c99a63",
        "accent-bright": "#e3bb87",
        "error": "#d35f5f",
    },
    "light": {
        "bg": "#f4efe6",
        "panel": "#fffdf8",
        "panel2": "#f0ebe1",
        "fg": "#1f272d",
        "muted": "#5a6770",
        "faint": "#7a858d",
        "line": "#d8cfc1",
        "accent": "#a66a2c",
        "accent-bright": "#8b5720",
        "error": "#ae3f3f",
    },
}

_KEY_UP = 273
_KEY_DOWN = 274
_KEY_RIGHT = 275
_KEY_LEFT = 276
_KEY_NAMES = {"up": _KEY_UP, "down": _KEY_DOWN, "right": _KEY_RIGHT, "left": _KEY_LEFT}


def _rgba(value: str) -> tuple[float, float, float, float]:
    value = value.lstrip("#")
    return tuple(int(value[index:index + 2], 16) / 255 for index in (0, 2, 4)) + (1.0,)


def _short_error(error: BaseException) -> str:
    message = str(error).splitlines()[0] if str(error) else error.__class__.__name__
    return message if len(message) <= 180 else message[:177] + "..."


class _ArrowScrollView(ScrollView):
    """A programmatically scrolled view which ignores all pointer input."""

    def on_touch_down(self, touch) -> bool:
        return True

    def on_touch_move(self, touch) -> bool:
        return True

    def on_touch_up(self, touch) -> bool:
        return True


class _FilterInput(TextInput):
    """Single-line filter which only accepts programmatic keyboard focus."""

    def on_touch_down(self, touch) -> bool:
        return True

    def on_touch_move(self, touch) -> bool:
        return True

    def on_touch_up(self, touch) -> bool:
        return True


class _Row(Label):
    def __init__(self, text: str, palette: dict[str, str], **kwargs) -> None:
        super().__init__(
            text=text,
            size_hint_y=None,
            height=54,
            font_size="20sp",
            halign="left",
            valign="middle",
            padding=(20, 0),
            shorten=True,
            shorten_from="right",
            **kwargs,
        )
        self.label_text = text
        with self.canvas.before:
            self.background_color = Color(rgba=_rgba(palette["panel"]))
            self.background = Rectangle()
        self.bind(pos=self._sync_graphics, size=self._sync_graphics)
        self.set_palette(palette, False)

    def _sync_graphics(self, *_args) -> None:
        self.background.pos = self.pos
        self.background.size = self.size
        self.text_size = (max(0, self.width - 40), self.height)

    def set_palette(self, palette: dict[str, str], selected: bool) -> None:
        self.background_color.rgba = _rgba(palette["panel2"] if selected else palette["panel"])
        self.color = _rgba(palette["accent-bright"] if selected else palette["fg"])
        self.text = ("> " if selected else "   ") + self.label_text


class ReaderApp(App):
    """Ktemata's library, article, and link-list navigation."""

    title = "Ktemata Reader"
    content = ObjectProperty(None)

    def __init__(self, zim_paths: Sequence[str | Path], windowed: bool = False, **kwargs) -> None:
        super().__init__(**kwargs)
        self.zim_paths = list(zim_paths)
        self.windowed = windowed
        self.theme = self._load_theme()
        self.palette = PALETTES[self.theme]

        self.books: list[Book] = []
        self.screen = "library"
        self.filter_active = False
        self.library_index = 0
        self.link_index = 0
        self.current_book: Book | None = None
        self.current_article: Article | None = None
        self._readers: dict[Path, ZimReader] = {}
        self._histories: dict[Path, list[Article]] = {}
        self._updating = False

        self._rows: list[_Row] = []
        self._list_scroll: _ArrowScrollView | None = None
        self._article_label: Label | None = None
        self._article_scroll: _ArrowScrollView | None = None

    @staticmethod
    def _config_path() -> Path:
        return Path.home() / ".config" / "ktemata-reader" / "config.json"

    def _load_theme(self) -> str:
        try:
            value = json.loads(self._config_path().read_text(encoding="utf-8")).get("theme")
        except (OSError, ValueError, AttributeError):
            return "dark"
        return value if value in PALETTES else "dark"

    def build(self):
        Window.fullscreen = not self.windowed
        Window.show_cursor = False
        Window.clearcolor = _rgba(self.palette["bg"])
        Window.bind(on_key_down=self._on_key_down)

        self.root_layout = BoxLayout(orientation="vertical", padding=(28, 20), spacing=12)
        with self.root_layout.canvas.before:
            self._root_color = Color(rgba=_rgba(self.palette["bg"]))
            self._root_background = Rectangle()
        self.root_layout.bind(pos=self._sync_root, size=self._sync_root)

        self.heading = Label(
            text="Library",
            size_hint_y=None,
            height=58,
            font_size="30sp",
            bold=True,
            halign="left",
            valign="middle",
            color=_rgba(self.palette["fg"]),
        )
        self.heading.bind(width=lambda label, width: setattr(label, "text_size", (width, label.height)))
        self.root_layout.add_widget(self.heading)

        self.filter_input = _FilterInput(
            hint_text="Filter archives (f)",
            multiline=False,
            readonly=True,
            size_hint_y=None,
            height=54,
            font_size="20sp",
            padding=(16, 14),
            background_normal="",
            background_active="",
            background_color=_rgba(self.palette["panel"]),
            foreground_color=_rgba(self.palette["fg"]),
            hint_text_color=_rgba(self.palette["muted"]),
            cursor_color=_rgba(self.palette["accent-bright"]),
        )
        self.filter_input.bind(text=self._filter_changed)
        self.root_layout.add_widget(self.filter_input)

        self.content = BoxLayout(orientation="vertical")
        self.root_layout.add_widget(self.content)

        self.status = Label(
            text="",
            size_hint_y=None,
            height=38,
            font_size="16sp",
            halign="left",
            valign="middle",
            color=_rgba(self.palette["muted"]),
        )
        self.status.bind(width=lambda label, width: setattr(label, "text_size", (width, label.height)))
        self.root_layout.add_widget(self.status)

        self.instructions = Label(
            size_hint_y=None,
            height=30,
            font_size="16sp",
            halign="left",
            valign="middle",
            color=_rgba(self.palette["muted"]),
        )
        self.instructions.bind(width=lambda label, width: setattr(label, "text_size", (width, label.height)))
        self.root_layout.add_widget(self.instructions)

        discovery_error = ""
        try:
            self.books = discover_books(self.zim_paths)
        except Exception as error:
            discovery_error = f"Could not read library: {_short_error(error)}"
        self._render_library()
        if discovery_error:
            self._show_error(discovery_error)
        elif not self.books:
            self._set_status("No books found. Add ZIM files or use --zim PATH.")
        return self.root_layout

    def _sync_root(self, *_args) -> None:
        self._root_background.pos = self.root_layout.pos
        self._root_background.size = self.root_layout.size

    def _visible_books(self) -> list[Book]:
        return filter_books(self.books, self.filter_input.text)

    def _filter_changed(self, _input, _value) -> None:
        if self.screen != "library":
            return
        self.library_index = 0
        self._render_library()

    def _set_filter_active(self, active: bool) -> None:
        self.filter_active = active
        self.filter_input.readonly = not active
        self.filter_input.focus = active
        self._sync_filter_palette()
        if self.screen == "library":
            self.instructions.text = (
                "Type  Filter     Up/Down  Select     Right  Open     Left  Done"
                if active else
                "Up/Down  Select     Right  Open or activate     F  Filter archives"
            )

    def _set_filter_visible(self, visible: bool) -> None:
        if not visible:
            self._set_filter_active(False)
        self.filter_input.height = 54 if visible else 0
        self.filter_input.opacity = 1 if visible else 0

    def _sync_filter_palette(self) -> None:
        self.filter_input.background_color = _rgba(
            self.palette["panel2"] if self.filter_active else self.palette["panel"]
        )
        self.filter_input.foreground_color = _rgba(self.palette["fg"])
        self.filter_input.hint_text_color = _rgba(self.palette["muted"])
        self.filter_input.cursor_color = _rgba(self.palette["accent-bright"])

    def _on_key_down(self, _window, key, _scancode, codepoint, _modifiers) -> bool:
        if (
            self.screen == "library"
            and not self.filter_active
            and isinstance(codepoint, str)
            and codepoint.lower() == "f"
        ):
            self._set_filter_active(True)
            return True
        return self.handle_key(key)

    def handle_key(self, key: int | str) -> bool:
        """Handle one arrow key. String names are accepted for focused tests."""
        if isinstance(key, str):
            key = _KEY_NAMES.get(key.lower(), -1)
        if key not in (_KEY_UP, _KEY_DOWN, _KEY_RIGHT, _KEY_LEFT):
            return False
        if self.screen == "library":
            self._library_key(key)
        elif self.screen == "article":
            self._article_key(key)
        else:
            self._links_key(key)
        return True

    def _library_key(self, key: int) -> None:
        books = self._visible_books()
        count = len(books) + 3
        if key in (_KEY_UP, _KEY_DOWN):
            delta = -1 if key == _KEY_UP else 1
            self.library_index = max(0, min(count - 1, self.library_index + delta))
            self._refresh_rows()
        elif key == _KEY_RIGHT:
            if self.library_index < len(books):
                self._open_book(books[self.library_index])
            else:
                action = self.library_index - len(books)
                if action == 0:
                    self._toggle_theme()
                elif action == 1:
                    self._start_update()
                else:
                    self.stop()
        elif key == _KEY_LEFT and self.filter_active:
            self._set_filter_active(False)
        # Otherwise Left intentionally has no effect in the library.

    def _article_key(self, key: int) -> None:
        if key in (_KEY_UP, _KEY_DOWN):
            self._scroll_article(1 if key == _KEY_UP else -1)
        elif key == _KEY_RIGHT:
            self.screen = "links"
            self.link_index = 0
            self._render_links()
        elif key == _KEY_LEFT:
            self._article_back()

    def _links_key(self, key: int) -> None:
        article = self.current_article
        if article is None:
            return
        if key in (_KEY_UP, _KEY_DOWN) and article.links:
            delta = -1 if key == _KEY_UP else 1
            self.link_index = max(0, min(len(article.links) - 1, self.link_index + delta))
            self._refresh_rows()
        elif key == _KEY_RIGHT and article.links:
            self._open_link(article.links[self.link_index].target)
        elif key == _KEY_LEFT:
            self.screen = "article"
            self._render_article()

    def _open_book(self, book: Book) -> None:
        try:
            reader = self._readers.get(book.path)
            if reader is None:
                reader = open_book(book)
                self._readers[book.path] = reader
            article = reader.main_article()
        except Exception as error:
            self._show_error(f"Could not open {book.title}: {_short_error(error)}")
            return
        self.current_book = book
        self.current_article = article
        self._histories[book.path] = [article]
        self.screen = "article"
        self._render_article()

    def _open_link(self, target: str) -> None:
        book = self.current_book
        article = self.current_article
        if book is None or article is None:
            return
        try:
            new_article = self._readers[book.path].read_article(target)
        except Exception as error:
            self._show_error(f"Could not open link: {_short_error(error)}")
            return
        self._histories[book.path].append(new_article)
        self.current_article = new_article
        self.screen = "article"
        self._render_article()

    def _article_back(self) -> None:
        book = self.current_book
        if book is not None and len(self._histories[book.path]) > 1:
            history = self._histories[book.path]
            history.pop()
            self.current_article = history[-1]
            self._render_article()
            return
        self.screen = "library"
        self.current_book = None
        self.current_article = None
        self._render_library()

    def _clear_content(self) -> None:
        self.content.clear_widgets()
        self._rows = []
        self._list_scroll = None
        self._article_label = None
        self._article_scroll = None

    def _list_view(self, labels: list[str], selected: int | None = None) -> None:
        rows = BoxLayout(orientation="vertical", size_hint_y=None, spacing=2)
        rows.bind(minimum_height=rows.setter("height"))
        for index, text in enumerate(labels):
            row = _Row(text, self.palette)
            if index == selected:
                row.set_palette(self.palette, True)
            rows.add_widget(row)
            self._rows.append(row)
        scroll = _ArrowScrollView(do_scroll_x=False, do_scroll_y=False, bar_width=0)
        scroll.add_widget(rows)
        self.content.add_widget(scroll)
        self._list_scroll = scroll
        if selected is not None:
            Clock.schedule_once(lambda _dt: self._scroll_selected(), 0)

    def _render_library(self) -> None:
        self._clear_content()
        self._set_filter_visible(True)
        self.heading.text = "Library"
        books = self._visible_books()
        labels = [book.display_title for book in books]
        labels.extend((f"Theme: {self.theme}", "Check for updates", "Quit"))
        self._list_view(labels, self.library_index)
        self._set_filter_active(self.filter_active)
        if self.filter_input.text.strip():
            self._set_status(f"{len(books)} of {len(self.books)} archives match")
        else:
            self._set_status("")

    def _render_article(self) -> None:
        self._clear_content()
        self._set_filter_visible(False)
        article = self.current_article
        if article is None:
            return
        self.heading.text = article.title or article.path
        scroll = _ArrowScrollView(do_scroll_x=False, do_scroll_y=False, bar_width=0)
        label = Label(
            text=article.text or "(No text.)",
            size_hint_y=None,
            font_size="20sp",
            halign="left",
            valign="top",
            padding=(20, 18),
            color=_rgba(self.palette["fg"]),
        )
        label.bind(width=self._sync_article_width, texture_size=self._sync_article_height)
        scroll.add_widget(label)
        self.content.add_widget(scroll)
        self._article_label = label
        self._article_scroll = scroll
        label.text_size = (max(0, scroll.width - 40), None)
        scroll.scroll_y = 1
        self.instructions.text = "Up/Down  Scroll     Right  Internal links     Left  Previous article / Library"
        self.instructions.color = _rgba(self.palette["muted"])
        self._set_status("")

    @staticmethod
    def _sync_article_width(label: Label, width: float) -> None:
        label.text_size = (max(0, width - 40), None)

    @staticmethod
    def _sync_article_height(label: Label, texture_size: tuple[float, float]) -> None:
        label.height = texture_size[1] + 36

    def _scroll_article(self, direction: int) -> None:
        scroll = self._article_scroll
        label = self._article_label
        if scroll is None or label is None:
            return
        distance = max(1.0, label.height - scroll.height)
        step = max(48.0, scroll.height * 0.15) / distance
        scroll.scroll_y = max(0.0, min(1.0, scroll.scroll_y + direction * step))

    def _render_links(self) -> None:
        self._clear_content()
        self._set_filter_visible(False)
        article = self.current_article
        if article is None:
            return
        self.heading.text = f"Links - {article.title or article.path}"
        labels = [link.label or link.target for link in article.links]
        self._list_view(labels or ["No internal links"], self.link_index if labels else None)
        if not labels:
            self._rows[0].color = _rgba(self.palette["muted"])
        self.instructions.text = "Up/Down  Select     Right  Open link     Left  Current article"
        self.instructions.color = _rgba(self.palette["muted"])
        self._set_status("")

    def _refresh_rows(self) -> None:
        selected = self.library_index if self.screen == "library" else self.link_index
        for index, row in enumerate(self._rows):
            row.set_palette(self.palette, index == selected)
        self._scroll_selected()

    def _scroll_selected(self) -> None:
        if self._list_scroll is None:
            return
        selected = self.library_index if self.screen == "library" else self.link_index
        if 0 <= selected < len(self._rows):
            self._list_scroll.scroll_to(self._rows[selected], padding=24, animate=False)

    def _set_status(self, message: str, error: bool = False) -> None:
        self.status.text = message
        self.status.color = _rgba(self.palette["error" if error else "muted"])

    def _show_error(self, message: str) -> None:
        self._set_status(message, error=True)

    def _toggle_theme(self) -> None:
        self.theme = "light" if self.theme == "dark" else "dark"
        self.palette = PALETTES[self.theme]
        save_error = ""
        try:
            path = self._config_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"theme": self.theme}) + "\n", encoding="utf-8")
        except OSError as error:
            save_error = f"Theme changed, but not saved: {_short_error(error)}"

        Window.clearcolor = _rgba(self.palette["bg"])
        self._root_color.rgba = _rgba(self.palette["bg"])
        self.heading.color = _rgba(self.palette["fg"])
        self._sync_filter_palette()
        self._render_library()
        if save_error:
            self._show_error(save_error)
        else:
            self._set_status(f"{self.theme.capitalize()} theme saved.")

    def _start_update(self) -> None:
        if self._updating:
            self._set_status("Update check already in progress.")
            return
        self._updating = True
        self._set_status("Checking for updates...")
        threading.Thread(target=self._update_worker, name="ktemata-update", daemon=True).start()

    def _update_worker(self) -> None:
        try:
            version = Updater().check_and_install()
        except Exception as error:
            message = _short_error(error)
            Clock.schedule_once(lambda _dt, text=message: self._update_failed(text), 0)
        else:
            Clock.schedule_once(lambda _dt, installed=version: self._update_succeeded(installed), 0)

    def _update_failed(self, message: str) -> None:
        self._updating = False
        self._show_error(f"Update failed: {message}")

    def _update_succeeded(self, version: str | None) -> None:
        self._updating = False
        if version is None:
            self._set_status("Ktemata Reader is up to date.")
            return
        self._set_status(f"Installed {version}. Restarting...")
        Clock.schedule_once(self._restart, 1)

    def _restart(self, _dt: float = 0) -> None:
        try:
            os.execv(sys.executable, [sys.executable, "-m", "ktemata_reader", *sys.argv[1:]])
        except OSError as error:
            self._show_error(f"Restart failed: {_short_error(error)}")

    def on_stop(self) -> None:
        Window.unbind(on_key_down=self._on_key_down)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="ktemata-reader", description="Arrow-key-only offline ZIM reader")
    parser.add_argument(
        "--zim",
        dest="zim_paths",
        action="append",
        metavar="PATH",
        help="ZIM file or directory containing ZIM files; repeat for multiple paths",
    )
    parser.add_argument("--windowed", action="store_true", help="use a development window instead of fullscreen")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)
    ReaderApp(zim_paths=args.zim_paths or [DEFAULT_ZIM_PATH], windowed=args.windowed).run()


__all__ = ["DEFAULT_ZIM_PATH", "ReaderApp", "main"]
