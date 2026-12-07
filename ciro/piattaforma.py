"""What changes between macOS, Linux and Windows (docs/portability.md).

Step 1 (#86): the paths of the external programs. On macOS nothing changes: the Homebrew
path comes first, as before; elsewhere the program is looked up in the PATH.
"""

import os
import shutil
import sys
from pathlib import Path

HOMEBREW = Path("/opt/homebrew/bin")


def programma(nome, variabile=None):
    """Path of an external program (whisper-cli, whisper-server, ffmpeg...): the environment
    variable if given and set, then Homebrew, then the PATH. If it is nowhere, the Homebrew
    path on macOS (as before) or the bare name: the error comes when it is run."""
    if variabile and os.environ.get(variabile):
        return os.environ[variabile]
    homebrew = HOMEBREW / nome
    if homebrew.is_file():
        return str(homebrew)
    trovato = shutil.which(nome)
    if trovato:
        return trovato
    return str(homebrew) if sys.platform == "darwin" else nome


def programma_hex():
    """Hex (macOS only): CIRO_HEX, the app, Homebrew or ~/.local/bin; empty if missing."""
    if os.environ.get("CIRO_HEX"):
        return os.environ["CIRO_HEX"]
    for percorso in (Path("/Applications/Hex.app/Contents/MacOS/hex"), HOMEBREW / "hex",
                     Path.home() / ".local/bin/hex"):
        if percorso.is_file():
            return str(percorso)
    return ""
