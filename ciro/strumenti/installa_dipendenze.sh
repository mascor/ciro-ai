#!/bin/bash
# Checks and installs what Ciro needs on macOS (#5): Homebrew packages and Python.
# Safe to run again: what is already there is skipped.
#
#   ciro/strumenti/installa_dipendenze.sh            check and install what is missing
#   ciro/strumenti/installa_dipendenze.sh --check    only check, install nothing
#
# Exit code: 0 everything is there, 1 something is still missing (see the messages).

set -u

SOLO_CONTROLLO=0
[ "${1:-}" = "--check" ] && SOLO_CONTROLLO=1

PACCHETTI="whisper-cpp ffmpeg"
MANCA=0

ok()    { echo "ok       $1"; }
manca() { echo "MISSING  $1"; MANCA=1; }

if [ "$(uname -s)" != "Darwin" ]; then
    manca "macOS: this script is for macOS only (see the Roadmap for Linux and Windows)"
    exit 1
fi
[ "$(uname -m)" = "arm64" ] && ok "Apple Silicon" || echo "note     not Apple Silicon: Ciro was only tested on Apple Silicon"

BREW="$(command -v brew || true)"
BREW_PREDEFINITO="${CIRO_BREW_PREDEFINITO:-/opt/homebrew/bin/brew}"   # the tests point it elsewhere
[ -z "$BREW" ] && [ -x "$BREW_PREDEFINITO" ] && BREW="$BREW_PREDEFINITO"
if [ -z "$BREW" ]; then
    manca "Homebrew: install it from https://brew.sh, then run this script again"
    exit 1
fi
ok "Homebrew ($BREW)"

PUO_INSTALLARE=1
if [ ! -w "$("$BREW" --prefix)/bin" ]; then
    PUO_INSTALLARE=0
    echo "note     Homebrew belongs to another user: ask an administrator to run"
    echo "         brew install $PACCHETTI python@3.12"
fi

installa() {   # $1 Homebrew package, $2 name shown
    if [ "$SOLO_CONTROLLO" = 1 ] || [ "$PUO_INSTALLARE" = 0 ]; then
        manca "$2 (brew install $1)"
    else
        echo "install  $1"
        if "$BREW" install "$1"; then ok "$2"; else manca "$2: brew install $1 failed"; fi
    fi
}

for pacchetto in $PACCHETTI; do
    if "$BREW" list --versions "$pacchetto" >/dev/null 2>&1; then ok "$pacchetto"; else installa "$pacchetto" "$pacchetto"; fi
done

# any Python 3.12 will do (Homebrew, python.org, uv...): Homebrew only if there is none
python312() {
    command -v python3.12 2>/dev/null || { [ -x "$("$BREW" --prefix)/bin/python3.12" ] && echo "$("$BREW" --prefix)/bin/python3.12"; }
}
PYTHON="$(python312)"
if [ -n "$PYTHON" ]; then ok "Python 3.12 ($PYTHON)"; else installa python@3.12 "Python 3.12"; fi

# not installed by this script: the README explains them
command -v opencode >/dev/null 2>&1 && ok "OpenCode" || manca "OpenCode: see https://opencode.ai (README, Requirements)"
command -v claude >/dev/null 2>&1 && ok "Claude Code" || echo "note     Claude Code not found: needed only for the sessions you coordinate"

if [ "$MANCA" = 0 ]; then
    echo "All the dependencies are there. Next: voice and transcription models (README, steps 3 and 4)."
fi
exit "$MANCA"
