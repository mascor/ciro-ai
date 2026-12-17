"""Apple speech recognition first, whisper as before when it hears nothing (#168).

Run from ciro/: python3 -m unittest tests.test_ascolto_apple
No real recogniser: a fake `ascolta` helper (a small Python script) or mocks.
"""

import os
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

from tests.test_coordinamento_ciro import server
from tests.test_hex import wav_di
import ascolto_apple

FINTO = textwrap.dedent('''\
    #!%s
    import json, sys
    print(json.dumps({"pronto": True}), flush=True)
    for riga in sys.stdin:
        richiesta = json.loads(riga)
        if richiesta["file"].endswith("muto.wav"):
            continue                                  # never answers: timeout
        testo = "" if richiesta["file"].endswith("vuoto.wav") else "ciao " + " ".join(richiesta["parole"])
        print(json.dumps({"file": richiesta["file"], "testo": testo, "secondi": 0.01}), flush=True)
    ''' % sys.executable)


@unittest.skipIf(os.name == "nt", "the fake helper is a script with a shebang")
class TestAiutante(unittest.TestCase):
    def setUp(self):
        cartella = Path(tempfile.mkdtemp())
        self.programma = cartella / "ascolta"
        self.programma.write_text(FINTO)
        self.programma.chmod(0o755)
        self.registrate = []
        self.apple = ascolto_apple.AscoltoApple(registra=lambda tipo, **c: self.registrate.append(tipo),
                                                sorgente=cartella / "manca.swift", programma=self.programma)
        patch = mock.patch.object(ascolto_apple, "su_macos", return_value=True)
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(self.apple.ferma)

    def test_trascrive_con_i_nomi_dei_progetti(self):
        self.assertTrue(self.apple.avvia())
        self.assertEqual(self.apple.trascrivi("/tmp/voce.wav", ["ironworks"]), "ciao ironworks")
        self.assertIn("ascolto-apple-pronto", self.registrate)

    def test_non_ha_sentito_niente(self):
        self.apple.avvia()
        self.assertEqual(self.apple.trascrivi("/tmp/vuoto.wav"), "")

    def test_non_risponde_si_usa_whisper(self):
        self.apple.avvia()
        with mock.patch.object(ascolto_apple, "ATTESA_RISPOSTA", 0.3):
            self.assertIsNone(self.apple.trascrivi("/tmp/muto.wav"))
        self.assertIn("ascolto-apple-fallito", self.registrate)

    def test_cambio_di_lingua_riavvia_nella_nuova(self):
        lingua = ["it-IT"]
        self.apple.lingua = lambda: lingua[0]
        self.assertTrue(self.apple.avvia())
        self.assertEqual(self.apple.lingua_avviata, "it-IT")
        lingua[0] = "en-US"
        self.assertIsNone(self.apple.trascrivi("/tmp/voce.wav"))   # questa frase va a whisper
        self.assertIn("ascolto-apple-lingua", self.registrate)
        for _ in range(50):
            if self.apple.pronto:
                break
            time.sleep(0.1)
        self.assertEqual(self.apple.lingua_avviata, "en-US")
        self.assertEqual(self.apple.trascrivi("/tmp/voce.wav"), "ciao ")

    def test_non_avviato_non_parte_da_solo(self):
        self.assertIsNone(self.apple.trascrivi("/tmp/voce.wav"))
        time.sleep(0.1)
        self.assertIsNone(self.apple.processo)

    def test_senza_swiftc_niente_apple(self):
        apple = ascolto_apple.AscoltoApple(sorgente=self.programma.parent / "ascolta.swift",
                                           programma=self.programma.parent / "non-compilato")
        (self.programma.parent / "ascolta.swift").write_text("// sorgente")
        with mock.patch.object(ascolto_apple.shutil, "which", return_value=None):
            self.assertFalse(apple.avvia())
        self.assertTrue(apple.impossibile)


class TestScelta(unittest.TestCase):
    def test_apple_su_macos_se_non_si_dice_altro(self):
        with mock.patch.object(ascolto_apple, "su_macos", return_value=True), mock.patch.dict(os.environ, clear=False):
            os.environ.pop("CIRO_RICONOSCIMENTO", None)
            self.assertTrue(ascolto_apple.scelto({}))
            self.assertFalse(ascolto_apple.scelto({"riconoscimento": "whisper"}))

    def test_mai_fuori_da_macos(self):
        with mock.patch.object(ascolto_apple, "su_macos", return_value=False):
            self.assertFalse(ascolto_apple.scelto({"riconoscimento": "apple"}))

    def test_variabile_d_ambiente(self):
        with mock.patch.object(ascolto_apple, "su_macos", return_value=True), \
                mock.patch.dict(os.environ, {"CIRO_RICONOSCIMENTO": "whisper"}):
            self.assertFalse(ascolto_apple.scelto({}))


class TestCatena(unittest.TestCase):
    """server.trascrivi: Apple first; nothing heard, off or failing -> Hex/whisper as before."""

    def setUp(self):
        finto = Path(tempfile.mkdtemp()) / "ggml-large-v3-turbo-q5_0.bin"
        finto.write_bytes(b"finto")
        for patch in (mock.patch.object(server, "MODELLO_WHISPER", finto),
                      mock.patch.object(server, "trascrivi_hex", lambda percorso: None),
                      mock.patch.object(ascolto_apple, "scelto", return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)
        self.whisper = []

    def finto_whisper(self, percorso, durata, grande=False):
        self.whisper.append(durata)
        return "dal whisper"

    def test_usa_apple(self):
        with mock.patch.object(server._apple, "trascrivi", return_value="Spegni i monitor."), \
                mock.patch.object(server, "trascrivi_whisper", self.finto_whisper):
            self.assertEqual(server.trascrivi(wav_di(2)), "Spegni i monitor.")
        self.assertEqual(self.whisper, [])

    def test_niente_sentito_decide_whisper(self):
        with mock.patch.object(server._apple, "trascrivi", return_value=""), \
                mock.patch.object(server, "trascrivi_whisper", self.finto_whisper):
            self.assertEqual(server.trascrivi(wav_di(1)), "dal whisper")
        self.assertEqual(len(self.whisper), 1)

    def test_spento_nelle_impostazioni(self):
        apple = mock.Mock(return_value="non deve servire")
        with mock.patch.object(ascolto_apple, "scelto", return_value=False), \
                mock.patch.object(server._apple, "trascrivi", apple), \
                mock.patch.object(server, "trascrivi_whisper", self.finto_whisper):
            self.assertEqual(server.trascrivi(wav_di(2)), "dal whisper")
        apple.assert_not_called()

    def test_nomi_dei_progetti(self):
        with mock.patch.object(server.modulo_cervello, "leggi_sessioni",
                               return_value=[{"progetto": "ironworks"}, {"progetto": "ironworks"}, {}]), \
                mock.patch.object(server.modulo_cervello, "leggi_impostazioni",
                                  return_value={"parole_ascolto": ["atlas"]}):
            parole = server.parole_note()
        self.assertIn("ironworks", parole)
        self.assertIn("atlas", parole)
        self.assertIn("DeepSeek", parole)
        self.assertEqual(parole.count("ironworks"), 1)


if __name__ == "__main__":
    unittest.main()
