"""#5: the macOS dependency script, with a fake Homebrew (nothing is really installed).
Run from ciro/: python3 -m unittest tests.test_installa_dipendenze"""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "strumenti" / "installa_dipendenze.sh"

FINTO_BREW = """#!/bin/bash
QUI="$(cd "$(dirname "$0")/.." && pwd)"
case "$1" in
  --prefix) echo "$QUI" ;;
  list) grep -qx "$3" "$QUI/installati" ;;
  install) echo "$2" >> "$QUI/chiamate"; echo "$2" >> "$QUI/installati" ;;
esac
"""


@unittest.skipUnless(sys.platform == "darwin", "the script is for macOS (Linux: ciro/linux/installa.sh)")
class TestInstallaDipendenze(unittest.TestCase):
    def setUp(self):
        self.prefisso = Path(tempfile.mkdtemp())
        self.bin = self.prefisso / "bin"
        self.bin.mkdir()
        for nome, testo in (("brew", FINTO_BREW), ("python3.12", "#!/bin/bash\n"),
                            ("opencode", "#!/bin/bash\n"), ("claude", "#!/bin/bash\n")):
            (self.bin / nome).write_text(testo)
            (self.bin / nome).chmod(0o755)
        (self.prefisso / "installati").write_text("whisper-cpp\nffmpeg\n")

    def esegui(self, *argomenti, con_brew=True):
        cartella = self.bin if con_brew else self.prefisso / "vuota"
        cartella.mkdir(exist_ok=True)
        ambiente = {"PATH": "%s:/usr/bin:/bin" % cartella, "HOME": str(self.prefisso),
                    "CIRO_BREW_PREDEFINITO": str(self.prefisso / "nessuno")}
        return subprocess.run(["/bin/bash", str(SCRIPT), *argomenti], capture_output=True, text=True,
                              env=ambiente, timeout=30)

    def chiamate(self):
        file = self.prefisso / "chiamate"
        return file.read_text().split() if file.exists() else []

    def test_tutto_presente(self):
        esito = self.esegui()
        self.assertEqual(esito.returncode, 0, esito.stdout)
        self.assertIn("All the dependencies are there", esito.stdout)
        self.assertEqual(self.chiamate(), [])

    def test_installa_una_volta_sola(self):
        (self.prefisso / "installati").write_text("whisper-cpp\n")
        primo, secondo = self.esegui(), self.esegui()
        self.assertEqual(primo.returncode, 0, primo.stdout)
        self.assertEqual(secondo.returncode, 0, secondo.stdout)
        self.assertEqual(self.chiamate(), ["ffmpeg"])   # the second run installs nothing

    def test_solo_controllo(self):
        (self.prefisso / "installati").write_text("whisper-cpp\n")
        esito = self.esegui("--check")
        self.assertEqual(esito.returncode, 1)
        self.assertIn("MISSING  ffmpeg (brew install ffmpeg)", esito.stdout)
        self.assertEqual(self.chiamate(), [])

    def test_python_senza_homebrew_basta(self):
        # python3.12 from elsewhere (uv, python.org): no brew python@3.12 needed
        esito = self.esegui("--check")
        self.assertEqual(esito.returncode, 0, esito.stdout)
        self.assertNotIn("MISSING", esito.stdout)

    def test_python_mancante_installato_da_homebrew(self):
        (self.bin / "python3.12").unlink()
        esito = self.esegui()
        self.assertEqual(esito.returncode, 0, esito.stdout)
        self.assertEqual(self.chiamate(), ["python@3.12"])

    def test_senza_homebrew(self):
        esito = self.esegui(con_brew=False)
        self.assertEqual(esito.returncode, 1)
        self.assertIn("Homebrew: install it from https://brew.sh", esito.stdout)

    def test_homebrew_di_un_altro_utente(self):
        (self.prefisso / "installati").write_text("whisper-cpp\n")
        self.bin.chmod(0o555)
        self.addCleanup(self.bin.chmod, 0o755)
        esito = self.esegui()
        self.assertEqual(esito.returncode, 1)
        self.assertIn("ask an administrator", esito.stdout)
        self.assertEqual(self.chiamate(), [])


if __name__ == "__main__":
    unittest.main()
