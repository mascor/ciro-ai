"""«Spegni i monitor» turns the screens off at once, without the model (#164).

Run from ciro/: python3 -m unittest tests.test_schermi
The system command is mocked: the real screens never go off.
"""

import sys
import unittest
from unittest import mock

import piattaforma
from tests.test_coordinamento_ciro import BaseCiro, modulo_cervello, server


class TestComandoSchermi(BaseCiro):
    def chiedi(self, frase, riuscito=True):
        with mock.patch.object(piattaforma, "spegni_schermi", return_value=riuscito) as spegni, \
                mock.patch.object(modulo_cervello, "chiedi_modello",
                                  side_effect=AssertionError("the model must not be asked")):
            esito = server._cervello.chiedi(frase)
        return esito, spegni

    def test_frasi_riconosciute(self):
        for frase in ("Spegni i monitor del Mac Mini.", "spegni lo schermo", "Ciro, spegni gli schermi",
                      "spegni il display", "spegni tutti i monitor",
                      "Hero, spegni i monitor.", "Ehi Siro, spegni gli schermi del Mac mini",   # name misheard
                      "puoi spegnere i monitor?", "Ciro, per favore spegni i monitor"):
            esito, spegni = self.chiedi(frase)
            self.assertEqual(esito["risposta"], "Spengo gli schermi.", frase)
            spegni.assert_called_once_with()

    def test_non_riesce(self):
        esito, _ = self.chiedi("spegni i monitor", riuscito=False)
        self.assertEqual(esito["risposta"], "Non riesco a spegnere gli schermi su questo computer.")

    def test_in_inglese(self):
        modulo_cervello.imposta("lingua", "en")
        try:
            esito, spegni = self.chiedi("turn off the screens")
        finally:
            modulo_cervello.imposta("lingua", "it")
        self.assertEqual(esito["risposta"], "Turning the screens off.")
        spegni.assert_called_once_with()

    def test_altre_frasi_non_spengono(self):
        for frase in ("accendi i monitor", "il monitor è spento?", "spegni la luce",
                      "gli ho chiesto di spegnere i monitor e non l'ha fatto",
                      "Leggi quello che ha fatto, gli ho chiesto di spegnere i monitor del Mac Mini"):
            self.assertIsNone(server._cervello._comando_schermi(frase), frase)


class TestPiattaforma(unittest.TestCase):
    def test_macos_usa_pmset(self):
        with mock.patch.object(sys, "platform", "darwin"), \
                mock.patch.object(piattaforma.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertTrue(piattaforma.spegni_schermi())
        self.assertEqual(run.call_args[0][0], ["pmset", "displaysleepnow"])

    def test_linux_con_xset(self):
        with mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(piattaforma.shutil, "which", return_value="/usr/bin/xset"), \
                mock.patch.object(piattaforma.subprocess, "run") as run:
            run.return_value.returncode = 0
            self.assertTrue(piattaforma.spegni_schermi())
        self.assertEqual(run.call_args[0][0], ["xset", "dpms", "force", "off"])

    def test_windows_non_ancora(self):
        with mock.patch.object(sys, "platform", "win32"), \
                mock.patch.object(piattaforma.subprocess, "run") as run:
            self.assertFalse(piattaforma.spegni_schermi())
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
