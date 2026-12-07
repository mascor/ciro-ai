"""#86: program paths through one module; on macOS Homebrew still comes first.
Run from ciro/: python3 -m unittest tests.test_piattaforma"""

import os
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
        atteso = eseguibile(self.altrove, "ffmpeg")
        self.assertEqual(piattaforma.programma("ffmpeg"), atteso)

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
