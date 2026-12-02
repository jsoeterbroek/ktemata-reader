#!/usr/bin/env bash
set -euo pipefail

readonly PROJECT_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
readonly DATA_DIR="$HOME/.local/share/ktemata-reader"
readonly VENV_DIR="$DATA_DIR/venv"
readonly BIN_DIR="$HOME/.local/bin"
readonly LAUNCHER="$BIN_DIR/ktemata-reader"
readonly APPLICATIONS_DIR="$HOME/.local/share/applications"
readonly DESKTOP_FILE="$APPLICATIONS_DIR/ktemata-reader.desktop"
readonly USER_DESKTOP_FILE="$HOME/Desktop/ktemata-reader.desktop"
readonly OLD_DESKTOP_FILE="$HOME/Desktop/ktemata-library.desktop"
AUTOSTART=0
ZIM_DIR=/srv/kiwix/zim

usage() {
    printf 'Usage: %s [--autostart] [--zim-dir PATH]\n' "${0##*/}"
    printf '  --autostart    Start Ktemata Reader when the desktop session starts\n'
    printf '  --zim-dir PATH  Scan PATH for ZIM files (default: /srv/kiwix/zim)\n'
}

fail() {
    printf 'ktemata-reader installer: %s\n' "$*" >&2
    exit 1
}

while (($#)); do
    case "$1" in
        --autostart)
            AUTOSTART=1
            ;;
        --zim-dir)
            (($# >= 2)) || fail '--zim-dir requires a path'
            ZIM_DIR=$2
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            usage >&2
            fail "unknown option: $1"
            ;;
    esac
    shift
done

[[ -n "${HOME:-}" ]] || fail 'HOME is not set'
((EUID != 0)) || fail 'run this installer as the desktop user, not as root'
[[ -f "$PROJECT_DIR/pyproject.toml" ]] || fail "no packaged project found in $PROJECT_DIR"
[[ "$ZIM_DIR" == /* ]] || fail '--zim-dir must be an absolute path'

packages=()
if ! command -v python3 >/dev/null 2>&1; then
    packages+=(python3 python3-venv)
elif ! python3 -c 'import ensurepip, venv' >/dev/null 2>&1; then
    packages+=(python3-venv)
fi

if ((${#packages[@]})); then
    command -v apt-get >/dev/null 2>&1 || \
        fail "missing system prerequisites (${packages[*]}) and apt-get is unavailable"
    command -v sudo >/dev/null 2>&1 || \
        fail "missing system prerequisites (${packages[*]}); install them and rerun"
    sudo apt-get update
    sudo apt-get install -y "${packages[@]}"
fi

command -v python3 >/dev/null 2>&1 || fail 'python3 is required'
python3 -c 'import ensurepip, venv' >/dev/null 2>&1 || \
    fail 'Python venv support is required (on Debian/Ubuntu, install python3-venv)'
python3 -c 'import sys; raise SystemExit(not ((3, 10) <= sys.version_info[:2] < (3, 15)))' || \
    fail 'Python 3.10 through 3.14 is required'

mkdir -p "$DATA_DIR" "$BIN_DIR" "$APPLICATIONS_DIR" "$HOME/Desktop"
if [[ ! -x "$VENV_DIR/bin/python" ]]; then
    python3 -m venv "$VENV_DIR"
fi

"$VENV_DIR/bin/python" -m pip install --upgrade "$PROJECT_DIR"

cat >"$LAUNCHER" <<EOF
#!/bin/sh
exec "$VENV_DIR/bin/ktemata-reader" "\$@"
EOF
chmod 0755 "$LAUNCHER"

desktop_exec_quote() {
    local value=$1
    value=${value//\\/\\\\}
    value=${value//\"/\\\"}
    value=${value//\`/\\\`}
    value=${value//\$/\\\$}
    printf '"%s"' "$value"
}
EXEC_COMMAND="$(desktop_exec_quote "$LAUNCHER") --zim $(desktop_exec_quote "$ZIM_DIR")"

cat >"$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=Ktemata Reader
Comment=Keyboard-only offline ZIM reader
Exec=$EXEC_COMMAND
TryExec=$LAUNCHER
Terminal=false
Categories=Education;Utility;
Keywords=ZIM;Kiwix;Reader;
EOF
chmod 0644 "$DESKTOP_FILE"
cp "$DESKTOP_FILE" "$USER_DESKTOP_FILE"
chmod 0755 "$USER_DESKTOP_FILE"

if [[ -f "$OLD_DESKTOP_FILE" ]] &&
    grep -Fqx 'Name=Ktemata Library' "$OLD_DESKTOP_FILE" &&
    grep -Eiq '^Exec=.*firefox.*8080' "$OLD_DESKTOP_FILE"; then
    rm "$OLD_DESKTOP_FILE"
fi

if ((AUTOSTART)); then
    AUTOSTART_DIR="$HOME/.config/autostart"
    mkdir -p "$AUTOSTART_DIR"
    cp "$DESKTOP_FILE" "$AUTOSTART_DIR/ktemata-reader.desktop"
    chmod 0644 "$AUTOSTART_DIR/ktemata-reader.desktop"
fi

printf 'Installed Ktemata Reader. Launch it with %s\n' "$LAUNCHER"
case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) printf 'Add %s to PATH to run ktemata-reader from a terminal.\n' "$BIN_DIR" ;;
esac
