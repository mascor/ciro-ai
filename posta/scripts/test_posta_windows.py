"""#91: the platform block of posta.py on Windows (PowerShell), on any system with mocks.
Run from posta/scripts: python3 -m unittest test_posta_windows"""

import base64
import os
import unittest
from unittest import mock

import posta

VARIABILI = ("POSTA_OSASCRIPT", "POSTA_AFPLAY", "POSTA_SAY", "POSTA_SUONO", "POSTA_NOTIFY_SEND")


def script(comando):
    """The PowerShell script inside -EncodedCommand."""
    assert comando[:4] == ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand"], comando
    return base64.b64decode(comando[4]).decode("utf-16-le")


class TestPostaWindows(unittest.TestCase):
    def setUp(self):
        ambiente = {k: v for k, v in os.environ.items() if k not in VARIABILI}
        for patch in (mock.patch.object(posta, "_su_windows", return_value=True),
                      mock.patch.object(posta, "_su_linux", return_value=False),
                      mock.patch.dict(os.environ, ambiente, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_voce_senza_iniezione(self):
        frase = "Ciao'; Remove-Item C:\\ -Recurse; '"
        testo = script(posta._comando_voce(frase))
        self.assertIn("SpeechSynthesizer", testo)
        self.assertIn(".Speak('Ciao''; Remove-Item C:\\ -Recurse; ''')", testo)

    def test_suono(self):
        self.assertEqual(posta._file_suono(), posta.SUONO_PREDEFINITO_WINDOWS)
        testo = script(posta._comando_suono(r"C:\Windows\Media\x.wav"))
        self.assertEqual(testo, r"(New-Object Media.SoundPlayer 'C:\Windows\Media\x.wav').PlaySync()")

    def test_notifica(self):
        with mock.patch.object(posta.subprocess, "run") as run:
            posta._notifica("ALPHA · decisione", "l'utente deve scegliere")
        testo = script(run.call_args[0][0])
        self.assertIn("ShowBalloonTip(8000, 'ALPHA · decisione', 'l''utente deve scegliere', 'Info')", testo)

    def test_senza_powershell_non_rompe(self):
        with mock.patch.object(posta.subprocess, "run", side_effect=FileNotFoundError("powershell")):
            posta._notifica("titolo", "testo")

    def test_voce_esiste_non_chiama_say(self):
        with mock.patch.object(posta.subprocess, "run") as run:
            self.assertFalse(posta._voce_esiste("Alice"))
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
