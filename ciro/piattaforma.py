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
WINDOWS = os.name == "nt"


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


# --- secrets (#87, #90, #91): the macOS Keychain; on Linux the Secret Service (secret-tool,
# package libsecret-tools); on Windows the Credential Manager (generic credentials, through
# ctypes: no extra package). The same names everywhere.

def _credenziali_windows():
    import ctypes
    from ctypes import wintypes

    class CREDENZIALE(ctypes.Structure):
        _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                    ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                    ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)),
                    ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                    ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                    ("UserName", wintypes.LPWSTR)]

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    advapi32.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.POINTER(ctypes.POINTER(CREDENZIALE))]
    advapi32.CredWriteW.argtypes = [ctypes.POINTER(CREDENZIALE), wintypes.DWORD]
    advapi32.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
    advapi32.CredFree.argtypes = [ctypes.c_void_p]
    return ctypes, CREDENZIALE, advapi32


def _leggi_windows(servizio):
    ctypes, CREDENZIALE, advapi32 = _credenziali_windows()
    puntatore = ctypes.POINTER(CREDENZIALE)()
    if not advapi32.CredReadW(servizio, 1, 0, ctypes.byref(puntatore)):   # 1 = CRED_TYPE_GENERIC
        return None
    try:
        voce = puntatore.contents
        return ctypes.string_at(voce.CredentialBlob, voce.CredentialBlobSize).decode("utf-8").strip() or None
    finally:
        advapi32.CredFree(puntatore)


def _salva_windows(servizio, account, valore):
    ctypes, CREDENZIALE, advapi32 = _credenziali_windows()
    dati = valore.encode("utf-8")
    memoria = (ctypes.c_ubyte * len(dati)).from_buffer_copy(dati)
    voce = CREDENZIALE(Type=1, TargetName=servizio, UserName=account, Persist=2,   # 2 = LOCAL_MACHINE
                       CredentialBlobSize=len(dati),
                       CredentialBlob=ctypes.cast(memoria, ctypes.POINTER(ctypes.c_ubyte)))
    if not advapi32.CredWriteW(ctypes.byref(voce), 0):
        raise RuntimeError("the Credential Manager refused the secret")


def cancella_segreto_windows(servizio):
    """Only for the tests on Windows: removes a generic credential."""
    _, _, advapi32 = _credenziali_windows()
    return bool(advapi32.CredDeleteW(servizio, 1, 0))


def _linux():
    return sys.platform.startswith("linux")


def spegni_schermi():
    """Turns the displays off now (#164); mouse or keyboard wake them up.
    True if the system command ran. macOS: pmset; Linux with X11: xset; Windows: not yet."""
    if sys.platform == "darwin":
        comando = ["pmset", "displaysleepnow"]
    elif _linux() and shutil.which("xset"):
        comando = ["xset", "dpms", "force", "off"]
    else:
        return False
    try:
        return subprocess.run(comando, capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _tra_virgolette(testo):
    return '"%s"' % str(testo).replace("\\", "\\\\").replace('"', '\\"')


def leggi_segreto(servizio, timeout=5):
    """The secret saved under `servizio`, or None (missing, refused, no Keychain)."""
    if WINDOWS:
        try:
            return _leggi_windows(servizio)
        except (OSError, AttributeError, UnicodeDecodeError):
            return None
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
    if WINDOWS:
        _salva_windows(servizio, account, valore)
        return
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
