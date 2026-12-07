"""#86: program paths through one module; on macOS Homebrew still comes first.
Run from ciro/: python3 -m unittest tests.test_piattaforma"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import piattaforma


def eseguibile(cartella, nome):
    percorso = Path(cartella) / nome
    percorso.write_text("#!/bin/sh\n")
    percorso.chmod(0o755)
    return str(percorso)


class TestProgramma(unittest.TestCase):
    def setUp(self):
        self.homebrew = Path(tempfile.mkdtemp())
        self.altrove = Path(tempfile.mkdtemp())
        for patch in (mock.patch.object(piattaforma, "HOMEBREW", self.homebrew),
                      mock.patch.dict(os.environ, {"PATH": str(self.altrove)})):
            patch.start()
            self.addCleanup(patch.stop)

    def test_prima_homebrew(self):
        atteso = eseguibile(self.homebrew, "ffmpeg")
        eseguibile(self.altrove, "ffmpeg")
        self.assertEqual(piattaforma.programma("ffmpeg"), atteso)

    def test_poi_il_path(self):
        atteso = eseguibile(self.altrove, "ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        self.assertEqual(os.path.normcase(piattaforma.programma("ffmpeg")), os.path.normcase(atteso))

    def test_variabile_vince(self):
        eseguibile(self.homebrew, "whisper-server")
        with mock.patch.dict(os.environ, {"CIRO_WHISPER_SERVER": "/altro/whisper-server"}):
            self.assertEqual(piattaforma.programma("whisper-server", "CIRO_WHISPER_SERVER"),
                             "/altro/whisper-server")

    def test_assente(self):
        with mock.patch.object(piattaforma.sys, "platform", "darwin"):
            self.assertEqual(piattaforma.programma("whisper-cli"), str(self.homebrew / "whisper-cli"))
        with mock.patch.object(piattaforma.sys, "platform", "linux"):
            self.assertEqual(piattaforma.programma("whisper-cli"), "whisper-cli")


class TestHex(unittest.TestCase):
    def test_variabile(self):
        with mock.patch.dict(os.environ, {"CIRO_HEX": "/finto/hex"}):
            self.assertEqual(piattaforma.programma_hex(), "/finto/hex")

    def test_homebrew(self):
        cartella = Path(tempfile.mkdtemp())
        atteso = eseguibile(cartella, "hex")
        ambiente = {k: v for k, v in os.environ.items() if k != "CIRO_HEX"}
        with mock.patch.object(piattaforma, "HOMEBREW", cartella), mock.patch.dict(os.environ, ambiente, clear=True), \
                mock.patch.object(piattaforma.Path, "home", return_value=Path(tempfile.mkdtemp())):
            if Path("/Applications/Hex.app/Contents/MacOS/hex").is_file():
                self.skipTest("the real Hex app is installed and comes first")
            self.assertEqual(piattaforma.programma_hex(), atteso)


if __name__ == "__main__":
    unittest.main()


class TestSegreti(unittest.TestCase):
    """#87: the Keychain through one module; the secret never goes in the command arguments."""

    def setUp(self):
        self.chiamate = []
        self.risposta = subprocess.CompletedProcess([], 0, "segreto\n", "")

        def finto_run(comando, *argomenti, **opzioni):
            self.chiamate.append((list(comando), opzioni.get("input")))
            if isinstance(self.risposta, Exception):
                raise self.risposta
            return self.risposta
        # the macOS Keychain path, on any system (Linux: tests/test_linux.py)
        for patch in (mock.patch.object(piattaforma.subprocess, "run", finto_run),
                      mock.patch.object(piattaforma.sys, "platform", "darwin"),
                      mock.patch.object(piattaforma, "WINDOWS", False)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_leggi(self):
        self.assertEqual(piattaforma.leggi_segreto("ciro-deepseek"), "segreto")
        self.assertEqual(self.chiamate[0][0], ["security", "find-generic-password", "-s", "ciro-deepseek", "-w"])

    def test_leggi_mancante(self):
        self.risposta = subprocess.CompletedProcess([], 44, "", "not found")
        self.assertIsNone(piattaforma.leggi_segreto("ciro-deepseek"))
        self.risposta = subprocess.CompletedProcess([], 0, "  \n", "")
        self.assertIsNone(piattaforma.leggi_segreto("ciro-deepseek"))

    def test_leggi_senza_portachiavi(self):
        self.risposta = FileNotFoundError("security")
        self.assertIsNone(piattaforma.leggi_segreto("ciro-deepseek"))
        self.risposta = subprocess.TimeoutExpired("security", 5)
        self.assertIsNone(piattaforma.leggi_segreto("ciro-deepseek"))

    def test_salva_da_stdin(self):
        self.risposta = subprocess.CompletedProcess([], 0, "", "")
        piattaforma.salva_segreto("ciro-calendario-lavoro", "lavoro", 'tok"en\\x')
        comando, ingresso = self.chiamate[0]
        self.assertEqual(comando, ["security", "-i"])
        self.assertFalse(any("tok" in parte for parte in comando))
        self.assertEqual(ingresso, 'add-generic-password -U -s "ciro-calendario-lavoro" -a "lavoro" '
                                   '-w "tok\\"en\\\\x"\n')

    def test_salva_rifiutato(self):
        self.risposta = subprocess.CompletedProcess([], 0, "security: error: refused", "")
        with self.assertRaises(RuntimeError):
            piattaforma.salva_segreto("s", "a", "v")


@unittest.skipUnless(os.name == "nt", "the real Credential Manager exists only on Windows (#91)")
class TestSegretiWindowsVeri(unittest.TestCase):
    def test_salva_leggi_cancella(self):
        nome = "ciro-test-%d" % os.getpid()
        self.addCleanup(piattaforma.cancella_segreto_windows, nome)
        self.assertIsNone(piattaforma.leggi_segreto(nome))
        piattaforma.salva_segreto(nome, "test", "valore-di-prova è")
        self.assertEqual(piattaforma.leggi_segreto(nome), "valore-di-prova è")
        piattaforma.salva_segreto(nome, "test", "nuovo")
        self.assertEqual(piattaforma.leggi_segreto(nome), "nuovo")
