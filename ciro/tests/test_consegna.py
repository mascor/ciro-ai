"""No alert lost, none twice, none during the silence (#132): an alert counts as said only when the
page starts to play it.

Run from ciro/: python3 -m unittest tests.test_consegna
"""

import threading
import time
import unittest

from tests.test_avvisi_raggruppati import TestRaggruppati
from tests.test_coordinamento_ciro import domande, server
from tests.test_domanda_giusta import SI_NO


class TestConsegna(TestRaggruppati):
    def setUp(self):
        super().setUp()
        self.c = server._cervello
        server._consegnati.clear()

    def tearDown(self):
        server._consegnati.clear()
        super().tearDown()

    def ora(self):
        self.passa_un_ora()
        server.giro_avvisi()

    def pagina(self):
        return server.messaggi_per_la_pagina()

    def comincia(self, messaggio):
        server.voce_cominciata(messaggio.get("numero"), messaggio["id"])

    def permesso(self):
        """A structured question that keeps someone blocked: said at once, not with the others."""
        identificativo = self.chiedi(opzioni=SI_NO, raccomanda="S", domanda="Cancello i file?",
                                     testo="Aspetta: Rossi")
        self.giro(voce=False)
        return identificativo

    def test_la_pagina_non_riceve_campi_interni(self):
        self.ferma("alpha")
        self.ora()
        messaggio, = self.pagina()
        self.assertEqual([k for k in messaggio if k.startswith("_")], [])
        self.assertTrue(messaggio["id"])
        self.assertFalse(messaggio["passa"])

    def test_consegnato_ma_mai_detto_si_ridice(self):
        self.ferma("alpha", "Unisco la modifica?")
        self.ora()
        self.assertEqual(len(self.pagina()), 1)
        server._consegnati.clear()                                   # Ciro restarted, or the page was closed
        self.ora()
        messaggio, = self.pagina()
        self.assertIn("Unisco la modifica?", messaggio["testo"])
        self.comincia(messaggio)
        self.ora()
        self.assertEqual(self.pagina(), [])                          # said: not again

    def test_la_pagina_lo_ha_perso_si_ridice_una_volta(self):
        self.permesso()
        messaggio, = self.pagina()
        self.assertEqual(self.pagina(), [])
        for consegnato in server._consegnati.values():
            consegnato["quando"] -= server.CONSEGNATO_MAX + 1
        self.ora()                                                   # the hourly round does not add a second one
        tornato, = self.pagina()
        self.assertEqual(tornato["testo"], messaggio["testo"])
        self.assertEqual(self.pagina(), [])

    def test_in_coda_o_alla_pagina_non_si_accoda_due_volte(self):
        self.ferma("alpha")
        self.ora()
        self.ora()
        self.assertEqual(len(self.coda()), 1)
        self.assertEqual(len(self.pagina()), 1)
        self.ora()
        self.assertEqual(self.pagina(), [])

    def test_un_si_prima_della_voce_non_risponde(self):
        identificativo = self.permesso()
        messaggio, = self.pagina()
        self.assertFalse(self.c.chiedi("sì")["mandato"])
        self.assertEqual(domande.leggi(identificativo)["stato"], "in-attesa")
        self.comincia(messaggio)
        self.assertTrue(self.c.chiedi("sì")["mandato"])

    def test_numero_prima_della_voce_la_legge(self):
        identificativo = self.permesso()
        self.assertIn("Prima te la dico", self.c.chiedi("1 S")["risposta"])
        self.assertEqual(domande.leggi(identificativo)["stato"], "in-attesa")

    def test_rimesso_durante_il_silenzio_e_detto_dopo(self):
        self.ferma("alpha", "Unisco la modifica?")
        self.ora()
        messaggio, = self.pagina()
        self.c.imposta_silenzio("una")
        server.rimetti([messaggio["id"], "inesistente"])             # the page had not started it
        self.assertEqual(self.pagina(), [])
        self.c.imposta_silenzio(None)
        tornato, = self.pagina()
        self.assertEqual(tornato["testo"], messaggio["testo"])
        self.assertEqual(self.pagina(), [])

    def test_rimesso_ma_chiuso_intanto_non_si_dice(self):
        self.ferma("alpha")
        self.ora()
        messaggio, = self.pagina()
        server.rimetti([messaggio["id"]])
        self.sessioni = []
        self.assertEqual(self.pagina(), [])

    def test_silenzio_arrivato_mentre_prepara(self):
        self.ferma("alpha")
        self.ora()
        vera = server.filtra_coda

        def lenta(voci, *altro):                                     # «3 spiega» lands here
            pronti = vera(voci, *altro)
            self.c.imposta_silenzio("una")
            return pronti
        server.filtra_coda = lenta
        try:
            self.assertEqual(self.pagina(), [])
        finally:
            server.filtra_coda = vera
        self.c.imposta_silenzio(None)
        self.assertEqual(len(self.pagina()), 1)

    def test_urgente_mai_due_volte(self):
        """The hourly round runs between the change of state and the alert of a blocking question."""
        self.passa_un_ora()
        vera, fili = server._messaggio_domanda, []

        def intanto(scheda):
            filo = threading.Thread(target=lambda: server.giro_gruppo(server.attese()))
            filo.start()
            fili.append(filo)
            filo.join(0.5)
            return vera(scheda)
        server._messaggio_domanda = intanto
        try:
            self.permesso()
        finally:
            server._messaggio_domanda = vera
        for filo in fili:
            filo.join(5)
        self.assertEqual(len(self.pagina()), 1)

    def test_registro_con_due_fili(self):
        fili = [threading.Thread(target=server.segna_annunciate, args=(["chiave-%d" % i],)) for i in range(30)]
        for filo in fili:
            filo.start()
        for filo in fili:
            filo.join(5)
        self.assertEqual(len(server.leggi_annunci()["detti"]), 30)

    def riattivo(self):
        """Ciro asked «Riattivo gli avvisi?»: the only message that passes during the silence."""
        self.c.imposta_silenzio("una")
        server._in_coda({"testo": self.c.chiedi_riattiva(subito=False), "da": "silenzio", "numero": server.RIATTIVO})
        messaggio, = self.pagina()
        self.assertTrue(messaggio["passa"])
        return messaggio

    def test_riattivo_senza_voce_torna_una_volta(self):            # issue 138
        messaggio = self.riattivo()
        server.rimetti([messaggio["id"]])                            # the voice could not be loaded
        server.rimetti([messaggio["id"]])                            # a second give-back changes nothing
        tornato, = self.pagina()
        self.assertEqual(tornato["testo"], messaggio["testo"])
        self.assertEqual(self.pagina(), [])

    def test_riattivo_perso_dalla_pagina_si_ridice(self):          # issue 138
        messaggio = self.riattivo()
        for consegnato in server._consegnati.values():
            consegnato["quando"] -= server.CONSEGNATO_MAX + 1
        tornato, = self.pagina()                                     # otherwise the silence stays on
        self.assertEqual(tornato["testo"], messaggio["testo"])
        self.assertEqual(self.pagina(), [])

    def test_riattivo_perso_ma_silenzio_finito_non_si_dice(self):  # issue 138
        self.riattivo()
        for consegnato in server._consegnati.values():
            consegnato["quando"] -= server.CONSEGNATO_MAX + 1
        self.c.imposta_silenzio(None)
        self.assertEqual(self.pagina(), [])

    def liberi(self, risultati):
        """From another thread: which of the two locks could be taken right now."""
        def prova():
            for lucchetto in (server._annunci_lock, server._cervello_lock):
                preso = lucchetto.acquire(blocking=False)
                if preso:
                    lucchetto.release()
                risultati.append(preso)
        filo = threading.Thread(target=prova)
        filo.start()
        filo.join(5)

    def test_al_via_in_un_passo(self):                              # issue 139
        """Between the pop from the delivered ones and «announced», the hourly round cannot run."""
        risultati = []
        server._consegnati["x"] = {"messaggio": {"testo": "", "_al_via": lambda: self.liberi(risultati)},
                                   "quando": time.time()}
        server.voce_cominciata(None, "x")
        self.assertEqual(risultati, [False, False])

    def test_sentita_non_cambia_il_cervello_mentre_pensa(self):    # issue 139
        risultati = []
        self.c.segna_sentita = lambda numero, consegnato_alle=None, sentita_alle=None: self.liberi(risultati)
        try:
            server.voce_cominciata(3)
        finally:
            del self.c.segna_sentita
        self.assertEqual(risultati, [False, False])


def load_tests(_, __, ___):
    """Only the tests of this file, not those inherited from TestRaggruppati."""
    return unittest.TestSuite(TestConsegna(nome) for nome in sorted(vars(TestConsegna)) if nome.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
