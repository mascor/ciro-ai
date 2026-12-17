"""Apple speech recognition on macOS 26 (#168): one `ascolta --resta` helper kept running.

On the maintainer's voice it has about half the word errors of whisper base/turbo and answers in
about 0.06 s (docs/speech-engines.md, #166). Everything stays on the Mac.
Anything that goes wrong (not macOS, no swiftc, not started, timeout, error) returns None: the
caller uses whisper as before, and the helper is started again in the background.
"""

import json
import os
import platform
import queue
import shutil
import subprocess
import threading
from pathlib import Path

CARTELLA = Path(__file__).resolve().parent / "macos"
SORGENTE = CARTELLA / "ascolta.swift"
PROGRAMMA = CARTELLA / "ascolta"
ATTESA_AVVIO = 120    # seconds: the first time macOS may download the language model
ATTESA_RISPOSTA = 5   # seconds per recording (measured: 0.06-0.25 s)


def su_macos():
    return platform.system() == "Darwin"


class AscoltoApple:
    """`trascrivi(percorso, parole)` -> text (possibly ""), or None (use whisper)."""

    def __init__(self, lingua=lambda: "it-IT", registra=lambda *a, **k: None,
                 sorgente=SORGENTE, programma=PROGRAMMA):
        self.lingua, self.registra = lingua, registra
        self.sorgente, self.programma = Path(sorgente), Path(programma)
        self.processo, self.pronto, self.righe = None, False, None
        self.impossibile = False             # no swiftc or the build failed: whisper only
        self.voluto = False                  # avvia() was called: restart it if it stops
        self.lingua_avviata = None           # the language the running helper listens in
        self._lock = threading.Lock()        # one recording at a time
        self._avvio = threading.Lock()

    def compila(self):
        """Builds the helper when it is missing or older than its source. True if it is ready."""
        if self.programma.is_file() and (not self.sorgente.is_file()
                                         or self.programma.stat().st_mtime >= self.sorgente.stat().st_mtime):
            return True
        swiftc = shutil.which("swiftc")
        if not (swiftc and self.sorgente.is_file()):
            return False
        esito = subprocess.run([swiftc, "-O", "-parse-as-library", str(self.sorgente), "-o", str(self.programma)],
                               capture_output=True, text=True, timeout=300)
        if esito.returncode != 0:
            self.registra("ascolto-apple-compilazione", errore=" ".join(esito.stderr.split())[-300:])
            return False
        return True

    def avvia(self):
        """Starts the helper and waits for «pronto» (call it from a background thread)."""
        self.voluto = True
        if not self._avvio.acquire(blocking=False):
            return self.pronto
        try:
            if self.processo and self.processo.poll() is None and self.pronto:
                return True
            if not (su_macos() and self.compila()):
                self.impossibile = True   # non si riprova a ogni frase
                return False
            self.ferma()
            lingua = self.lingua()
            processo = subprocess.Popen([str(self.programma), "--lingua", lingua, "--resta"],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, text=True, bufsize=1)
            righe = queue.Queue()
            threading.Thread(target=self._leggi, args=(processo, righe), daemon=True).start()
            try:
                prima = json.loads(righe.get(timeout=ATTESA_AVVIO) or "{}")
            except (queue.Empty, ValueError):
                prima = {}
            if not prima.get("pronto"):
                processo.kill()
                self.registra("ascolto-apple-non-pronto")
                return False
            self.processo, self.righe, self.pronto = processo, righe, True
            self.lingua_avviata = lingua
            self.registra("ascolto-apple-pronto")
            return True
        finally:
            self._avvio.release()

    @staticmethod
    def _leggi(processo, righe):
        for riga in processo.stdout:
            righe.put(riga)
        righe.put(None)   # the helper closed

    def trascrivi(self, percorso, parole=()):
        if not (self.pronto and self.processo and self.processo.poll() is None):
            self._riavvia()
            return None
        if self.lingua() != self.lingua_avviata:
            # the user changed language: this phrase goes to whisper, the helper restarts in the new one
            self.registra("ascolto-apple-lingua", da=self.lingua_avviata, a=self.lingua())
            self.pronto = False
            self._riavvia()
            return None
        with self._lock:
            while not self.righe.empty():   # a late answer to a request that timed out
                self.righe.get_nowait()
            try:
                self.processo.stdin.write(json.dumps({"file": str(percorso), "parole": list(parole)}) + "\n")
                self.processo.stdin.flush()
                riga = self.righe.get(timeout=ATTESA_RISPOSTA)
                risposta = json.loads(riga) if riga else None
            except (OSError, ValueError, queue.Empty):
                risposta = None
        if not risposta or risposta.get("errore") is not None:
            self.registra("ascolto-apple-fallito", errore=str((risposta or {}).get("errore") or "nessuna risposta")[:200])
            if not risposta:
                self._riavvia()
            return None
        return risposta.get("testo") or ""

    def _riavvia(self):
        if self.voluto and su_macos() and not self.impossibile and not self._avvio.locked():
            self.pronto = False
            threading.Thread(target=self.avvia, daemon=True).start()

    def ferma(self):
        self.pronto = False
        if self.processo and self.processo.poll() is None:
            self.processo.kill()
        self.processo = None


def scelto(impostazioni):
    """Apple unless the settings or CIRO_RICONOSCIMENTO say «whisper» (and only on macOS)."""
    motore = os.environ.get("CIRO_RICONOSCIMENTO") or (impostazioni or {}).get("riconoscimento") or "apple"
    return su_macos() and motore == "apple"
