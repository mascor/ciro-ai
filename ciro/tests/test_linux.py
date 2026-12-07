"""#90: Linux. Secrets through secret-tool and the install script, with fake programs.
Run from ciro/: python3 -m unittest tests.test_linux"""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import piattaforma

INSTALLA = Path(__file__).resolve().parent.parent / "linux" / "installa.sh"


class TestSegretiLinux(unittest.TestCase):
    def setUp(self):
        self.chiamate = []
        self.risposta = subprocess.CompletedProcess([], 0, "segreto\n", "")

        def finto_run(comando, *argomenti, **opzioni):
            self.chiamate.append((list(comando), opzioni.get("input")))
            if isinstance(self.risposta, Exception):
                raise self.risposta
            return self.risposta
        for patch in (mock.patch.object(piattaforma.subprocess, "run", finto_run),
                      mock.patch.object(piattaforma.sys, "platform", "linux"),
                      mock.patch.object(piattaforma, "WINDOWS", False)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_leggi(self):
        self.assertEqual(piattaforma.leggi_segreto("ciro-deepseek"), "segreto")
        self.assertEqual(self.chiamate[0][0], ["secret-tool", "lookup", "service", "ciro-deepseek"])

    def test_leggi_senza_secret_tool(self):
        self.risposta = FileNotFoundError("secret-tool")
        self.assertIsNone(piattaforma.leggi_segreto("ciro-deepseek"))

    def test_salva_da_stdin(self):
        self.risposta = subprocess.CompletedProcess([], 0, "", "")
        piattaforma.salva_segreto("ciro-calendario-lavoro", "lavoro", "tok-123")
        comando, ingresso = self.chiamate[0]
        self.assertEqual(comando, ["secret-tool", "store", "--label=ciro-calendario-lavoro",
                                   "service", "ciro-calendario-lavoro", "account", "lavoro"])
        self.assertFalse(any("tok-123" in parte for parte in comando))
        self.assertEqual(ingresso, "tok-123")

    def test_salva_rifiutato(self):
        self.risposta = subprocess.CompletedProcess([], 1, "", "no")
        with self.assertRaises(RuntimeError):
            piattaforma.salva_segreto("s", "a", "v")
        self.risposta = FileNotFoundError("secret-tool")
        with self.assertRaises(RuntimeError):
            piattaforma.salva_segreto("s", "a", "v")


@unittest.skipIf(os.name == "nt", "a bash script (#91)")
class TestInstallaLinux(unittest.TestCase):
    """The script with a fake uname, apt-get and sudo: it runs the same on macOS and in CI."""

    PROGRAMMI = ("ffmpeg", "python3", "curl", "secret-tool", "notify-send", "paplay", "spd-say", "xdg-open",
                 "whisper-cli", "whisper-server", "opencode")

    def setUp(self):
        self.bin = Path(tempfile.mkdtemp())
        self.registro = self.bin / "installati.log"
        self.scrivi("uname", "#!/bin/bash\necho Linux\n")
        self.scrivi("apt-get", '#!/bin/bash\necho "$@" >> "%s"\n' % self.registro)
        self.scrivi("sudo", '#!/bin/bash\n"$@"\n')
        for nome in ("dirname", "sed", "mkdir"):
            self.scrivi(nome, '#!/bin/bash\nexec /usr/bin/%s "$@"\n' % nome if Path("/usr/bin/" + nome).exists()
                        else '#!/bin/bash\nexec /bin/%s "$@"\n' % nome)

    def scrivi(self, nome, testo):
        (self.bin / nome).write_text(testo)
        (self.bin / nome).chmod(0o755)

    def esegui(self, *argomenti):
        return subprocess.run(["/bin/bash", str(INSTALLA), *argomenti], capture_output=True, text=True,
                              env={"PATH": str(self.bin), "HOME": str(self.bin)}, timeout=30)

    def test_tutto_presente(self):
        for nome in self.PROGRAMMI:
            self.scrivi(nome, "#!/bin/bash\n")
        esito = self.esegui()
        self.assertEqual(esito.returncode, 0, esito.stdout)
        self.assertIn("ok       package manager (apt)", esito.stdout)
        self.assertFalse(self.registro.exists())

    def test_solo_controllo(self):
        for nome in self.PROGRAMMI:
            if nome != "secret-tool":
                self.scrivi(nome, "#!/bin/bash\n")
        esito = self.esegui("--check")
        self.assertEqual(esito.returncode, 1)
        self.assertIn("MISSING  secret-tool (package libsecret-tools)", esito.stdout)
        self.assertFalse(self.registro.exists())

    def test_installa_il_pacchetto_mancante(self):
        for nome in self.PROGRAMMI:
            if nome != "notify-send":
                self.scrivi(nome, "#!/bin/bash\n")
        esito = self.esegui()
        self.assertIn("install  libnotify-bin", esito.stdout)
        self.assertEqual(self.registro.read_text().split(), ["install", "-y", "libnotify-bin"])

    def test_whisper_da_compilare(self):
        for nome in self.PROGRAMMI:
            if not nome.startswith("whisper"):
                self.scrivi(nome, "#!/bin/bash\n")
        esito = self.esegui("--check")
        self.assertEqual(esito.returncode, 1)
        self.assertIn("MISSING  whisper-cli: build whisper.cpp", esito.stdout)


if __name__ == "__main__":
    unittest.main()
