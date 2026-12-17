"""A confirmation Ciro is waiting for does not survive a change of subject (#129).

Run from ciro/: python3 -m unittest tests.test_conferme
"""

import time
import unittest

from tests.test_coordinamento_ciro import coordinatore, domande, modulo_cervello, server
from tests.test_domanda_giusta import SI_NO, BaseDomande

DUE_MINUTI = modulo_cervello.CORREZIONE_SECONDI + 5


class TestConferme(BaseDomande):
    def deploy(self):
        """«uno, due»: Ciro asks to confirm a permanent rule for the test deploys of ironworks."""
        identificativo = self.chiedi(progetto="ironworks", operazione="deploy-prova", ambiente="prova",
                                     opzioni={"A": "procedi", "B": "aspetta"}, raccomanda="A", condizioni=["test-ok"])
        self.giro()
        self.assertIn("Confermi?", self.c.chiedi("1 B")["risposta"])
        return identificativo

    def intatta(self, identificativo):
        self.aperta(identificativo)
        self.assertEqual(coordinatore.elenca_autorizzazioni("ironworks"), [])

    def passano(self, secondi):
        self.c.ultimo_utente_t -= secondi

    def test_la_conferma_diretta_funziona(self):
        identificativo = self.deploy()
        self.assertTrue(self.c.chiedi("sì")["mandato"])
        self.assertEqual(len(coordinatore.elenca_autorizzazioni("ironworks")), 1)
        self.assertEqual(domande.leggi(identificativo)["risposta"]["scelta"], "A")

    def test_dopo_una_spiegazione_il_si_e_per_la_domanda_spiegata(self):
        identificativo = self.deploy()
        due = self.aspetta("contoso")
        self.c.chiedi("%d spiega" % due)
        self.assertIn("contoso: Sì", self.c.chiedi("sì")["risposta"])
        self.intatta(identificativo)

    def test_dopo_domanda_due_il_si_e_per_la_due(self):
        identificativo = self.deploy()
        due = self.aspetta("contoso")
        self.c.chiedi("domanda %d" % due)
        self.assertIn("contoso: Sì", self.c.chiedi("sì")["risposta"])
        self.intatta(identificativo)

    def test_dopo_un_altro_comando_la_conferma_non_vale_piu(self):
        identificativo = self.deploy()
        self.c.riassunto_perso = lambda dal: "Niente di nuovo."
        self.assertEqual(self.c.chiedi("cosa mi sono perso?")["risposta"], "Niente di nuovo.")
        self.c.chiedi("sì")
        self.intatta(identificativo)

    def test_una_domanda_letta_sopra_la_conferma(self):
        identificativo = self.deploy()
        due = self.aspetta("contoso")
        self.c.segna_sentita(due)                                    # the voice has just started it
        esito = self.c.chiedi("sì")
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Quale domanda?", esito["risposta"])
        self.intatta(identificativo)
        self.assertEqual(self.messaggi_a("contoso"), [])

    def permesso_cominciato(self):
        """An urgent permission starts on the page while Ciro waits for a «sì» (#136)."""
        identificativo = self.chiedi(progetto="contoso", opzioni=SI_NO, raccomanda="S",
                                     domanda="Cancello la cartella build?", testo="Aspetta: Rossi")
        with server._coda_lock:
            server._coda[:] = []                                     # the page already took the earlier ones
        self.c.attende = None   # one at a time (#154): it starts after «prossima» or 2 minutes
        self.giro(voce=False)
        messaggio, = [m for m in server.messaggi_per_la_pagina() if m.get("domanda_id") == identificativo]
        server.voce_cominciata(messaggio["numero"], messaggio["id"])
        return identificativo

    def si_in_ritardo(self, arriva_dopo=3.0, detto_dopo=0.4):
        """«sì» said detto_dopo seconds after the permission started, transcribed arriva_dopo seconds after."""
        self.c.interrotta -= arriva_dopo
        self.c.sentite = [(chiave, quando - arriva_dopo) for chiave, quando in self.c.sentite]
        self.c.inizio_frase = self.c.interrotta + detto_dopo
        return self.c.chiedi("sì")

    def test_un_si_in_ritardo_non_approva_il_permesso(self):          # issue 136
        identificativo = self.deploy()
        permesso = self.permesso_cominciato()
        esito = self.si_in_ritardo()
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Quale domanda?", esito["risposta"])
        self.aperta(permesso)
        self.intatta(identificativo)

    def test_un_si_in_ritardo_al_messaggio_proposto_non_approva_il_permesso(self):   # issue 136
        self.uscita = "Lo mando a contoso. AZIONE: invia | a=contoso | tipo=decisione | oggetto=x | testo=ok procedi"
        self.assertIn("Confermi?", self.c.chiedi("di' a contoso di procedere")["risposta"])
        permesso = self.permesso_cominciato()
        esito = self.si_in_ritardo()
        self.assertFalse(esito["mandato"], esito)
        self.aperta(permesso)

    def test_un_si_in_ritardo_dopo_due_domande_non_sceglie_l_ultima(self):          # issue 136
        libera = self.aspetta("atlas")                               # a session's question, just heard
        self.c.segna_sentita(libera)
        permesso = self.permesso_cominciato()                        # then the permission starts
        self.c.sentite = [(chiave, quando - 3) for chiave, quando in self.c.sentite]
        self.c.inizio_frase = self.c.sentite[-1][1] + 0.4            # «sì» begun 0.4 s into it
        esito = self.c.chiedi("sì")
        self.assertFalse(esito["mandato"], esito)
        self.aperta(permesso)
        self.assertEqual(self.messaggi_a("atlas"), [])

    def test_un_si_in_ritardo_alla_domanda_di_ciro_non_approva_il_permesso(self):   # issue 136
        self.uscita = "Vuoi che ti ricordi di chiamare Rossi?"
        self.c.chiedi("ricordami Rossi")
        permesso = self.permesso_cominciato()
        esito = self.si_in_ritardo()
        self.assertFalse(esito["mandato"], esito)
        self.aperta(permesso)

    def permesso_sulla_pagina(self):
        """An urgent permission handed to the page, not yet started by the voice."""
        identificativo = self.chiedi(progetto="contoso", opzioni=SI_NO, raccomanda="S",
                                     domanda="Cancello la cartella build?", testo="Aspetta: Rossi")
        self.c.attende = None   # one at a time (#154): it reaches the page after «prossima» or 2 minutes
        with server._coda_lock:
            server._coda[:] = []   # the page already took the earlier ones (two together become one sentence, #153)
        self.giro(voce=False)
        messaggio, = [m for m in server.messaggi_per_la_pagina() if m.get("domanda_id") == identificativo]
        return identificativo, messaggio

    def test_l_inizio_della_frase_si_conta_dall_arrivo(self):                       # issue 158
        """«sì» begun before the permission started, then kept waiting while Ciro was busy."""
        server._cominciate.clear()
        identificativo = self.deploy()
        permesso = self.permesso_cominciato()
        self.c.interrotta -= 5                                       # the permission started 5 s ago
        self.c.sentite = [(chiave, quando - 5) for chiave, quando in self.c.sentite]
        esito = server.risposta_cervello("sì", {"parlato": 1.5}, time.time() - 4)   # begun 5.5 s ago
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Quale domanda?", esito["risposta"])
        self.aperta(permesso)
        self.intatta(identificativo)

    def test_una_voce_cominciata_prima_della_risposta_vale_prima(self):             # issue 158
        """The page said «started» before the «sì» arrived, but the «sì» took Ciro first."""
        server._cominciate.clear()
        identificativo = self.deploy()
        permesso, messaggio = self.permesso_sulla_pagina()
        adesso = time.time()
        server.registra_cominciata(messaggio["numero"], messaggio["id"], adesso - 3)
        esito = server.risposta_cervello("sì", {"parlato": 1.0}, adesso)           # begun 2 s after it
        self.assertEqual(server._cominciate, [])
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Quale domanda?", esito["risposta"])
        self.aperta(permesso)
        self.intatta(identificativo)

    def test_una_voce_cominciata_dopo_la_risposta_aspetta(self):                    # issue 158
        """The «sì» arrived before the permission started: it is for the confirmation."""
        server._cominciate.clear()
        identificativo = self.deploy()
        permesso, messaggio = self.permesso_sulla_pagina()
        adesso = time.time()
        server.registra_cominciata(messaggio["numero"], messaggio["id"], adesso)
        esito = server.risposta_cervello("sì", {"parlato": 0.5}, adesso - 1)
        self.assertTrue(esito["mandato"], esito)
        self.assertEqual(domande.leggi(identificativo)["risposta"]["scelta"], "A")
        self.assertEqual(len(server._cominciate), 1)                 # applied later, in its turn
        server.voce_cominciata(None)
        self.assertEqual(server._cominciate, [])
        self.aperta(permesso)

    def test_un_si_detto_dopo_averla_sentita_va_al_permesso(self):
        self.uscita = "Lo mando a contoso. AZIONE: invia | a=contoso | tipo=decisione | oggetto=x | testo=ok procedi"
        self.c.chiedi("di' a contoso di procedere")
        permesso = self.permesso_cominciato()
        self.assertTrue(self.si_in_ritardo(arriva_dopo=5, detto_dopo=4)["mandato"])
        self.assertEqual(domande.leggi(permesso)["risposta"]["scelta"], "S")

    def test_l_inizio_della_frase_vale_una_volta_sola(self):
        self.c.inizio_frase = 1.0
        self.c.chiedi("che ore sono")
        self.assertIsNone(self.c.inizio_frase)

    def test_dopo_averla_ascoltata_il_si_e_per_lei(self):
        identificativo = self.deploy()
        due = self.aspetta("contoso")
        self.sentita(due)
        self.c.interrotta -= 10
        self.assertIn("contoso: Sì", self.c.chiedi("sì")["risposta"])
        self.intatta(identificativo)

    def test_un_numero_non_diventa_l_opzione_di_una_domanda_letta_dopo(self):
        self.aspetta("contoso")
        self.aspetta("atlas")
        self.assertIn("Quale domanda?", self.c.chiedi("sì")["risposta"])
        terza = self.chiedi(progetto="ironworks")                    # its options are «uno» and «due»
        self.giro()
        self.sentita(3)
        self.c.interrotta -= 10
        esito = self.c.chiedi("due")
        self.assertFalse(esito["mandato"], esito)
        self.aperta(terza)
        self.c.chiedi("domanda tre")
        self.assertTrue(self.c.chiedi("due")["mandato"])
        self.assertEqual(domande.leggi(terza)["risposta"]["scelta"], "B")

    def test_una_conferma_scade(self):
        identificativo = self.deploy()
        self.aspetta("contoso")
        self.passano(DUE_MINUTI)
        esito = self.c.chiedi("sì")
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("troppo tempo", esito["risposta"])
        self.intatta(identificativo)
        self.assertEqual(self.messaggi_a("contoso"), [])

    def test_un_messaggio_proposto_scade(self):
        self.uscita = "AZIONE: invia | a=contoso | tipo=richiesta | oggetto=x | testo=riavvia il server"
        self.assertIn("Confermi?", self.c.chiedi("di' a contoso di riavviare il server")["risposta"])
        self.passano(DUE_MINUTI)
        self.assertIn("troppo tempo", self.c.chiedi("confermo")["risposta"])
        self.assertEqual(self.messaggi_a("contoso"), [])


class TestAnnulla(BaseDomande):
    def test_annulla_dopo_una_risposta_spiegata(self):
        identificativo = self.chiedi(progetto="ironworks", opzioni=SI_NO, raccomanda="S")
        self.giro()
        self.c.chiedi("1 spiega")
        self.assertIn("Riattivo gli avvisi?", self.c.chiedi("S")["risposta"])
        esito = self.c.chiedi("annulla")
        self.assertIn("Correzione mandata a ironworks.", esito["risposta"])
        self.assertEqual(len(self.messaggi_a("ironworks")), 2)
        self.assertEqual(domande.leggi(identificativo).get("correzione"), "annulla")

    def test_annulla_una_risposta_al_terminale(self):
        uno = self.aspetta("ironworks")
        self.c.chiedi("%d spiega" % uno)
        self.c.chiedi("S")
        self.assertIn("Correzione mandata a ironworks.", self.c.chiedi("annulla")["risposta"])
        testi = [m.read_text(encoding="utf-8") for m in self.messaggi_a("ironworks")]   # same second: no order
        self.assertEqual(sum("annulla la risposta precedente" in t for t in testi), 1)
        self.assertTrue(self.c.chiedi("%d no" % uno)["mandato"])     # a new answer can leave at once
        self.assertEqual(len(self.messaggi_a("ironworks")), 3)

    def test_un_messaggio_proposto_dopo_riattivo_ha_il_suo_si(self):
        uno = self.aspetta("ironworks")
        self.c.chiedi("%d spiega" % uno)
        self.assertIn("Riattivo gli avvisi?", self.c.chiedi("S")["risposta"])
        self.uscita = "AZIONE: invia | a=contoso | tipo=richiesta | oggetto=x | testo=riavvia il server"
        self.assertIn("Confermi?", self.c.chiedi("di' a contoso di riavviare il server")["risposta"])
        self.assertTrue(self.c.chiedi("sì")["mandato"])
        self.assertEqual(len(self.messaggi_a("contoso")), 1)
        self.assertTrue(self.c.silenzio())                           # still to be answered

    def test_annulla_senza_niente_da_correggere_resta_in_silenzio(self):
        self.c.imposta_silenzio("una")
        self.c.chiedi_riattiva()
        self.assertIn("resto in silenzio", self.c.chiedi("annulla")["risposta"])


class TestRiattivo(BaseDomande):
    def setUp(self):
        super().setUp()
        self.c.imposta_silenzio("una")
        modulo_cervello.imposta("silenzio", dict(self.c.silenzio(), dal=time.time() - 60))
        self.aspetta("contoso")
        server.controlla_silenzio(set())                             # answered in its terminal: Ciro asks

    def consegna(self, adesso=None):
        with server._coda_lock:
            messaggi, server._coda[:] = list(server._coda), []
        return server.filtra_coda(messaggi, adesso=adesso)

    def test_il_tempo_parte_quando_la_voce_lo_dice(self):
        messaggi = self.consegna(time.time() + 3600)                 # the page slept for an hour
        self.assertEqual([m["testo"] for m in messaggi], ["Riattivo gli avvisi?"])
        self.c.chiesto_riattiva -= DUE_MINUTI
        server.voce_cominciata(messaggi[0]["numero"])
        self.assertEqual(self.c.chiedi("sì")["risposta"], "Avvisi riattivati.")
        self.assertEqual(self.messaggi_a("contoso"), [])

    def test_superata_non_si_dice(self):
        self.c.chiedi("riattiva gli avvisi")
        self.assertEqual(self.consegna(), [])

    def test_dopo_domanda_uno_il_si_e_per_lei(self):
        server.voce_cominciata(self.consegna()[0]["numero"])
        self.c.chiedi("domanda uno")
        self.assertIn("contoso: Sì", self.c.chiedi("sì")["risposta"])


if __name__ == "__main__":
    unittest.main()
