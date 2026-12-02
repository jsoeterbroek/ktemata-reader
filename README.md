# Ktemata Reader

A small, fullscreen, keyboard-only ZIM reader for Ktemata. It is an alternative to
`kiwix-desktop`, not a front end for `kiwix-serve`: archives are opened directly with `libzim`.

- Kivy GUI with no mouse or touch actions.
- Up/Down selection and scrolling; Right opens; Left goes back.
- Archive titles with ZIM Creator/Author metadata, such as `Farewell to Arms, Ernest Hemingway`.
- Admin-style live filtering by title, author, or filename with `f`.
- Main-page and internal-link navigation without loading an archive-wide title index.
- Text-focused HTML and plain-text article display.
- Admin-interface dark and light palettes, persisted across launches.
- Versioned Python wheel and in-app GitHub release updates.

## Controls

| Context | Up / Down | Right | Left |
|---|---|---|---|
| Library | Select a book or action | Open / activate | Leave an active filter |
| Library filter | Select a filtered result | Open selected book or action | Finish editing |
| Article | Scroll text | Show article links | Previous article or library |
| Article links | Select a link | Open link | Return to article text |

Press `f` in the library to focus **Filter archives**. Typing immediately filters archive titles,
authors and filenames using a trimmed, case-insensitive substring match, just like the admin archive
filter. For example, `Ernest` matches `Farewell to Arms, Ernest Hemingway`.
Backspace edits the query; Left leaves the box while preserving the filter. The filter is retained
when returning from an article. Theme, update, and quit remain ordinary keyboard-selectable rows.
The article view is text-focused; images, media, JavaScript, and external links are not opened.

## Install

Python 3.10–3.14 is supported. On Raspberry Pi OS, run:

```bash
git clone https://github.com/jsoeterbroek/ktemata-reader.git
cd ktemata-reader
./install.sh
```

The installer creates a user-owned environment and launchers:

```text
~/.local/share/ktemata-reader/venv/
~/.local/bin/ktemata-reader
~/.local/share/applications/ktemata-reader.desktop
~/Desktop/ktemata-reader.desktop
```

The desktop icon is always installed and made executable. To start automatically in the desktop
session as well:

```bash
./install.sh --autostart
```

By default, the installed launchers scan `/srv/kiwix/zim`. Use an absolute path with `--zim-dir`
to select a different library directory:

```bash
./install.sh --zim-dir /path/to/library
```

The script uses `sudo` only if operating-system prerequisites need installation. Do not run the
reader itself as root.

## Use

By default the reader scans `/srv/kiwix/zim`. Supply one or more files or directories with
repeated `--zim` options:

```bash
ktemata-reader
ktemata-reader --zim /path/to/library --zim /path/to/book.zim
```

`ktemata-reader --version` prints the package version. `--windowed` is available for development;
normal launches are fullscreen.

## Updates

Select **Check for updates** in the library and press Right. The reader compares its version with
the latest GitHub release, installs a newer wheel into its user-owned environment, and restarts.
No update is installed when the running version is current.

## Build and release

```bash
python3 -m venv .venv
.venv/bin/pip install -e . build pytest
.venv/bin/pytest
.venv/bin/python -m build
```

Pushing a `vX.Y.Z` tag runs the release workflow and attaches the built wheel to the matching
GitHub release. Update `__version__` before tagging.

## Library notes

The reader starts at each archive's main entry and follows links extracted from the current page.
This works with both old and new ZIM namespace schemes and avoids enumerating large Wikipedias.
Archives without a main entry are reported rather than scanned exhaustively. Individual text
entries are limited to 16 MiB.

## License

MIT
