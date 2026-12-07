"""#90: the platform block of posta.py on Linux (notify-send, paplay, spd-say).
Run from posta/scripts: python3 -m unittest test_posta_linux"""

import os
import subprocess
import unittest
from unittest import mock

import posta

VARIABILI = ("POSTA_OSASCRIPT", "POSTA_AFPLAY", "POSTA_SAY", "POSTA_SUONO", "POSTA_NOTIFY_SEND")


class TestPostaLinux(unittest.TestCase):
    def setUp(self):
        ambiente = {k: v for k, v in os.environ.items() if k not in VARIABILI}
        for patch in (mock.patch.object(posta.sys, "platform", "linux"),
                      mock.patch.object(posta, "_su_windows", return_value=False),
                      mock.patch.dict(os.environ, ambiente, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def test_programmi(self):
        self.assertEqual(posta._comando_suono("/x.oga"), ["paplay", "/x.oga"])
        self.assertEqual(posta._comando_voce("ciao"), ["spd-say", "ciao"])
        self.assertEqual(posta._file_suono(), posta.SUONO_PREDEFINITO_LINUX)

    def test_notifica(self):
        with mock.patch.object(posta.subprocess, "run") as run:
            posta._notifica("ALPHA · decisione", 'serve "una" scelta')
        self.assertEqual(run.call_args[0][0], ["notify-send", "ALPHA · decisione", 'serve "una" scelta'])

    def test_senza_notify_send_non_rompe(self):
        with mock.patch.object(posta.subprocess, "run", side_effect=FileNotFoundError("notify-send")):
            posta._notifica("titolo", "testo")   # no exception: sound and voice still follow

    def test_macos_come_prima(self):
        with mock.patch.object(posta.sys, "platform", "darwin"), \
                mock.patch.object(posta.subprocess, "run", side_effect=FileNotFoundError("osascript")):
            with self.assertRaises(FileNotFoundError):
                posta._notifica("titolo", "testo")
        with mock.patch.object(posta.sys, "platform", "darwin"):
            self.assertEqual(posta._comando_suono("/s.aiff"), ["/usr/bin/afplay", "/s.aiff"])

    def test_variabili_dei_test_vincono(self):
        with mock.patch.dict(os.environ, {"POSTA_OSASCRIPT": "/finto/osascript"}):
            self.assertFalse(posta._su_linux())


if __name__ == "__main__":
    unittest.main()
