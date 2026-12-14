"""«no», «S», «B» without a number: the code decides which session gets it, never the model (#121).

Run from ciro/: python3 -m unittest tests.test_risposta_nuda
"""

import time
import unittest

from tests.test_coordinamento_ciro import BaseCiro, modulo_cervello, server


class TestRispostaNuda(BaseCiro):
    def setUp(self):
        super().setUp()
        self.c = server._cervello
        self.modello = []
        self.prima = modulo_cervello.chiedi_modello
        # the wrong guess of 14/12/2026: the model picks the last question of the conversation
        self.uscita = "Mandato. AZIONE: invia | a=contoso | tipo=decisione | oggetto=Risposta | testo=no"

        def finto(prompt, timeout):
            self.modello.append(prompt)
            return self.uscita, "", 0
        modulo_cervello.chiedi_modello = finto

    def tearDown(self):
        modulo_cervello.chiedi_modello = self.prima
        super().tearDown()

    def aspetta(self, progetto, testo="Procedo? (S/N)"):
        """A session waiting in the terminal, its alert queued (not yet spoken)."""
        chiave = "%s|domanda|%s" % (progetto, testo)
        numero = self.c.numeri.numero(chiave, progetto=progetto, testo=testo, frase="Da %s: %s" % (progetto, testo),
                                      detta=True)
        self.c.annota_avviso(progetto, "Domanda, da %s: %s" % (progetto, testo))
        return numero

    def test_va_a_quella_letta_non_a_quella_in_coda(self):
        uno = self.aspetta("ironworks")
        self.c.segna_sentita(uno)
        self.aspetta("contoso")               # queued after, never spoken
        esito = self.c.chiedi("no")
        self.assertTrue(esito["mandato"], esito)
        self.assertIn("ironworks: No", esito["risposta"])
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)
        self.assertEqual(self.messaggi_a("contoso"), [])
        self.assertEqual(self.modello, [])

    def test_nessuna_letta_chiede_quale(self):
        self.aspetta("ironworks")
        self.aspetta("contoso")
        esito = self.c.chiedi("no")
        self.assertFalse(esito["mandato"])
        self.assertIn("Quale domanda?", esito["risposta"])
        self.assertEqual(self.messaggi_a("ironworks") + self.messaggi_a("contoso"), [])
        esito = self.c.chiedi("la due")
        self.assertTrue(esito["mandato"], esito)
        self.assertEqual(len(self.messaggi_a("contoso")), 1)

    def test_seconda_appena_cominciata_chiede_quale(self):
        uno, due = self.aspetta("ironworks"), self.aspetta("contoso")
        self.c.segna_sentita(uno)
        self.c.segna_sentita(due)             # the voice has just started it
        self.assertIn("Quale domanda?", self.c.chiedi("sì")["risposta"])
        self.c.lettera_sospesa = None
        self.c.sentite = [(c, t - 10) for c, t in self.c.sentite]
        esito = self.c.chiedi("sì")
        self.assertTrue(esito["mandato"], esito)
        self.assertEqual(len(self.messaggi_a("contoso")), 1)

    def test_una_sola_aperta(self):
        self.aspetta("ironworks")
        self.assertTrue(self.c.chiedi("S")["mandato"])
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)
        esito = self.c.chiedi("no")           # the session has not read it yet: not twice
        self.assertFalse(esito["mandato"])
        self.assertEqual(esito["risposta"], "Già mandata.")
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)

    def test_un_verso_non_e_una_A(self):
        self.aspetta("ironworks")
        self.uscita = "Dimmi."
        self.assertFalse(self.c.chiedi("ah")["mandato"])
        self.assertEqual(self.messaggi_a("ironworks"), [])

    def test_lettera_con_opzioni_nel_testo(self):
        self.aspetta("ironworks", "Quale strada? A) piccola B) grande")
        self.assertTrue(self.c.chiedi("B")["mandato"])
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)

    def test_dopo_una_domanda_di_ciro_il_si_e_per_lui(self):
        self.aspetta("ironworks")
        self.aspetta("contoso")
        self.uscita = "Vuoi che te le legga?"
        self.c.chiedi("che novità ci sono oggi")
        self.uscita = "Va bene."
        self.assertEqual(self.c.chiedi("sì")["risposta"], "Va bene.")
        self.assertEqual(self.messaggi_a("ironworks") + self.messaggi_a("contoso"), [])

    def test_frase_libera_il_modello_non_sceglie_da_solo(self):
        uno = self.aspetta("ironworks")
        self.c.segna_sentita(uno)
        self.aspetta("contoso")
        esito = self.c.chiedi("no per adesso lascia stare")
        self.assertFalse(esito["mandato"])    # the model said contoso: Ciro asks first
        self.assertIn("Confermi?", esito["risposta"])
        self.assertEqual(self.messaggi_a("contoso"), [])

    def test_sentita_scade(self):
        uno = self.aspetta("ironworks")
        self.aspetta("contoso")
        self.c.segna_sentita(uno)
        self.c.sentite = [(c, time.time() - modulo_cervello.CORREZIONE_SECONDI - 1) for c, _ in self.c.sentite]
        self.assertIn("Quale domanda?", self.c.chiedi("no")["risposta"])


if __name__ == "__main__":
    unittest.main()
