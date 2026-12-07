"""What changes between macOS, Linux and Windows (docs/portability.md).

Step 1 (#86): the paths of the external programs. On macOS nothing changes: the Homebrew
path comes first, as before; elsewhere the program is looked up in the PATH.
"""

import os
import shutil
import subprocess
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


# --- secrets (#87, #90): the macOS Keychain; on Linux the Secret Service (secret-tool,
# package libsecret-tools), with the same names. Windows comes later (docs/portability.md).

def _linux():
    return sys.platform.startswith("linux")


def _tra_virgolette(testo):
    return '"%s"' % str(testo).replace("\\", "\\\\").replace('"', '\\"')


def leggi_segreto(servizio, timeout=5):
    """The secret saved under `servizio`, or None (missing, refused, no Keychain)."""
    comando = (["secret-tool", "lookup", "service", servizio] if _linux()
               else ["security", "find-generic-password", "-s", servizio, "-w"])
    try:
        esito = subprocess.run(comando, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if esito.returncode != 0:
        return None
    return esito.stdout.strip() or None


def salva_segreto(servizio, account, valore):
    """Saves (or replaces) a secret. Through `security -i` on stdin: the value never appears
    in the arguments of a command (visible to every process). RuntimeError if refused."""
    if _linux():   # secret-tool reads the secret from stdin too
        try:
            esito = subprocess.run(["secret-tool", "store", "--label=" + servizio, "service", servizio,
                                    "account", account], input=valore, capture_output=True, text=True,
                                   timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            raise RuntimeError("no Secret Service (install libsecret-tools)")
        if esito.returncode != 0:
            raise RuntimeError("the Secret Service refused the secret")
        return
    comando = "add-generic-password -U -s %s -a %s -w %s\n" % (
        _tra_virgolette(servizio), _tra_virgolette(account), _tra_virgolette(valore))
    esito = subprocess.run(["security", "-i"], input=comando, capture_output=True, text=True, timeout=20)
    del comando
    if esito.returncode != 0 or "error" in ((esito.stdout or "") + (esito.stderr or "")).lower():
        raise RuntimeError("the Keychain refused the secret")
