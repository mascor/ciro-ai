"""A spoken answer reaches the question the user means, never another one (#127), and only a
question that was heard or seen (#128).

Run from ciro/: python3 -m unittest tests.test_domanda_giusta
"""

import json
import time
import unittest

from tests.test_avvisi_raggruppati import TestRaggruppati
from tests.test_coordinamento_ciro import BaseCiro, domande, modulo_cervello, server

SI_NO = {"S": "procedi", "N": "fermati"}


class BaseDomande(BaseCiro):
    def setUp(self):
        super().setUp()
        self.c = server._cervello
        self.uscita = "Il messaggio chiede se unire la modifica."
        self.prima = modulo_cervello.chiedi_modello
        modulo_cervello.chiedi_modello = lambda prompt, timeout, gettoni=800: (self.uscita, "", 0)

    def tearDown(self):
        modulo_cervello.chiedi_modello = self.prima
        super().tearDown()

    def aspetta(self, progetto, testo="Unisco la modifica?", detta=True):
        """A session waiting in the terminal: a free question, without options of its own."""
        chiave = "%s|domanda|%s" % (progetto, testo)
        numero = self.c.numeri.numero(chiave, progetto=progetto, testo=testo, frase=testo, detta=detta)
        self.c.annota_avviso(progetto, "Domanda, da %s: %s" % (progetto, testo))
        return numero

    def sentita(self, numero, secondi=10):
        self.c.segna_sentita(numero)
        self.c.sentite[-1] = (self.c.sentite[-1][0], time.time() - secondi)

    def chiudi(self, *progetti):
        self.c.numeri.allinea({v["chiave"] for v in self.c.numeri.elenco() if v.get("progetto") not in progetti})

    def permesso(self, progetto="ironworks"):
        identificativo = self.chiedi(progetto=progetto, opzioni=SI_NO, raccomanda="S",
                                     domanda="Permesso per un altro comando?")
        self.giro()
        return identificativo

    def aperta(self, identificativo):
        scheda = domande.leggi(identificativo)
        self.assertEqual((scheda["stato"], scheda.get("risposta")), ("in-attesa", None))


class TestNumero(BaseDomande):                                       # issue 127
    def test_il_numero_non_passa_a_un_permesso_dello_stesso_progetto(self):
        uno = self.aspetta("ironworks")
        permesso = self.permesso()
        esito = self.c.chiedi("%d S" % uno)
        self.assertTrue(esito["mandato"], esito)
        self.aperta(permesso)
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)
        self.assertIn("Unisco la modifica?", self.messaggi_a("ironworks")[0].read_text(encoding="utf-8"))

    def test_il_si_alla_domanda_letta_non_passa_a_un_permesso(self):
        uno = self.aspetta("ironworks")
        permesso = self.permesso()
        self.sentita(uno)
        self.assertTrue(self.c.chiedi("sì")["mandato"])
        self.aperta(permesso)

    def test_messaggio_confermato_non_passa_a_un_permesso_arrivato_dopo(self):
        self.uscita = "AZIONE: invia | a=ironworks | tipo=decisione | oggetto=x | testo=Sì, unisci la modifica"
        self.assertIn("Confermi?", self.c.chiedi("di' a ironworks di unire la modifica")["risposta"])
        permesso = self.permesso()
        self.c.chiedi("confermo")
        self.aperta(permesso)
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)

    def test_la_domanda_richiamata_vince_su_quella_spiegata(self):
        uno, due = self.aspetta("ironworks"), self.aspetta("contoso")
        self.c.chiedi("%d spiega" % uno)
        self.c.chiedi("domanda %d" % due)
        self.assertIn("contoso", self.c.chiedi("S")["risposta"])
        self.assertEqual(len(self.messaggi_a("contoso")), 1)
        self.assertEqual(self.messaggi_a("ironworks"), [])

    def test_la_domanda_letta_dopo_vince_su_quella_spiegata(self):
        uno, due = self.aspetta("ironworks"), self.aspetta("contoso")
        self.c.chiedi("%d spiega" % uno)
        self.c.spiegata["ora"] -= 60
        self.c.sentite = [(c, quando - 60) for c, quando in self.c.sentite]
        self.sentita(due)
        self.assertTrue(self.c.chiedi("S")["mandato"])
        self.assertEqual(len(self.messaggi_a("contoso")), 1)
        self.assertEqual(self.messaggi_a("ironworks"), [])

    def test_spiegata_e_chiusa_la_risposta_non_passa_all_altra(self):
        uno, due = self.aspetta("ironworks"), self.aspetta("contoso")
        self.c.chiedi("%d spiega" % uno)
        self.chiudi("ironworks")
        esito = self.c.chiedi("S")
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("già chiusa", esito["risposta"])
        self.assertIn("Quale domanda?", esito["risposta"])
        self.assertEqual(self.messaggi_a("contoso"), [])
        self.assertTrue(self.c.chiedi("la due")["mandato"])
        self.assertEqual(len(self.messaggi_a("contoso")), due - uno)

    def test_letta_e_chiusa_la_risposta_non_passa_all_altra(self):
        uno = self.aspetta("ironworks")
        self.aspetta("contoso")
        self.sentita(uno)
        self.chiudi("ironworks")
        self.assertFalse(self.c.chiedi("sì")["mandato"])
        self.assertEqual(self.messaggi_a("contoso"), [])

    def test_dopo_la_risposta_l_ultima_rimasta_si_risponde_subito(self):
        uno = self.aspetta("ironworks")
        self.aspetta("contoso")
        self.sentita(uno)
        self.assertTrue(self.c.chiedi("sì")["mandato"])
        self.chiudi("ironworks")                                     # the session has read it
        self.assertTrue(self.c.chiedi("no")["mandato"])
        self.assertEqual(len(self.messaggi_a("contoso")), 1)

    def test_domanda_due_la_legge_e_dimentica_il_si_in_sospeso(self):
        self.aspetta("ironworks")
        self.aspetta("contoso", "Pubblico la pagina?")
        self.assertIn("Quale domanda?", self.c.chiedi("sì")["risposta"])
        esito = self.c.chiedi("domanda due")
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Pubblico la pagina?", esito["risposta"])
        self.assertEqual(self.messaggi_a("contoso"), [])
        self.assertIsNone(self.c.lettera_sospesa)
        self.assertIn("contoso: No", self.c.chiedi("no")["risposta"])

    def test_il_modello_non_sceglie_tra_due_domande_dello_stesso_progetto(self):
        self.aspetta("ironworks")
        permesso = self.permesso()
        self.uscita = "AZIONE: invia | a=ironworks | tipo=decisione | oggetto=x | testo=sì"
        esito = self.c.chiedi("sì, fai pure come hai detto")
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Quale domanda?", esito["risposta"])
        self.aperta(permesso)
        self.assertEqual(self.messaggi_a("ironworks"), [])

    # found by the review of the first version of this fix
    def test_il_si_ripetuto_non_passa_al_permesso_letto_prima(self):
        permesso = self.permesso()
        self.sentita(1, 30)
        self.sentita(self.aspetta("contoso"))
        self.assertTrue(self.c.chiedi("sì")["mandato"])
        self.assertEqual(self.c.chiedi("sì")["risposta"], "Già mandata.")
        self.aperta(permesso)

    def test_il_modello_non_porta_la_risposta_al_permesso_di_un_altro_progetto(self):
        permesso = self.permesso()
        due = self.aspetta("contoso")
        self.uscita = "AZIONE: invia | a=ironworks | tipo=decisione | oggetto=x | testo=sì"
        self.c.chiedi("domanda %d" % due)
        for detto in ("sì per contoso, fai pure così", "sì, fai pure come hai detto"):
            with self.subTest(detto):
                self.assertFalse(self.c.chiedi(detto)["mandato"])
                self.aperta(permesso)
        self.chiudi("contoso")                                       # closed meanwhile in its terminal
        self.assertFalse(self.c.chiedi("sì, fai pure come hai detto")["mandato"])
        self.aperta(permesso)

    def test_il_progetto_per_nome_vale_la_domanda_richiamata(self):
        uno = self.aspetta("ironworks")
        permesso = self.permesso()
        self.assertIn("Quale domanda?", self.c.chiedi("S per ironworks")["risposta"])
        self.aperta(permesso)
        self.c.chiedi("domanda %d" % uno)
        self.assertTrue(self.c.chiedi("S per ironworks")["mandato"])
        self.aperta(permesso)
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)

    def test_dopo_una_frase_libera_l_ultima_rimasta_si_risponde_subito(self):
        uno = self.aspetta("ironworks")
        self.aspetta("contoso")
        self.uscita = "AZIONE: invia | a=ironworks | tipo=decisione | oggetto=x | testo=sì"
        self.c.chiedi("domanda %d" % uno)
        self.assertTrue(self.c.chiedi("sì, fai pure come hai detto")["mandato"])
        self.chiudi("ironworks")
        self.assertTrue(self.c.chiedi("no")["mandato"])
        self.assertEqual(len(self.messaggi_a("contoso")), 1)


class TestMaiSentita(TestRaggruppati):                               # issue 128
    """Grouped alerts: a structured question waits for the hourly alert."""

    def setUp(self):
        super().setUp()
        self.c = server._cervello
        self.c.numera = server.attese                                # as the server links it

    def arriva(self, progetto="ironworks"):
        identificativo = self.chiedi(progetto=progetto, opzioni=SI_NO, raccomanda="S", domanda="Cancello i file?")
        self.giro()
        self.assertEqual(self.coda(), [])
        return identificativo

    def stato(self, identificativo):
        scheda = domande.leggi(identificativo)
        return scheda["stato"], (scheda.get("risposta") or {}).get("scelta")

    def test_un_si_non_approva_una_domanda_mai_sentita(self):
        identificativo = self.arriva()
        esito = self.c.chiedi("sì")
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Prima te la dico", esito["risposta"])
        self.assertIn("Cancello i file?", esito["risposta"])
        self.assertEqual(self.stato(identificativo), ("in-attesa", None))
        self.assertTrue(self.c.chiedi("sì")["mandato"])               # now it was heard
        self.assertEqual(self.stato(identificativo), ("risposta-consegnata", "S"))

    def prima_la_dice(self, esito):
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Cancello i file?", esito["risposta"])
        self.assertIn("Ripeti la risposta.", esito["risposta"])

    def test_nemmeno_con_il_nome_del_progetto(self):
        identificativo = self.arriva()
        self.prima_la_dice(self.c.chiedi("S per ironworks"))
        self.assertEqual(self.stato(identificativo), ("in-attesa", None))

    def test_nemmeno_se_il_file_dei_numeri_non_si_scrive(self):
        self.c.numeri._scrivi = lambda *a, **k: None
        identificativo = self.arriva()
        self.prima_la_dice(self.c.chiedi("sì"))
        self.assertEqual(self.stato(identificativo), ("in-attesa", None))
        self.assertTrue(self.c.chiedi("sì")["mandato"])

    def test_nemmeno_se_la_sceglie_il_modello(self):
        self.sessioni = [{"progetto": "ironworks", "stato": "al lavoro", "aspetta_utente": False, "da_secondi": 0}]
        identificativo = self.arriva()
        prima = modulo_cervello.chiedi_modello
        modulo_cervello.chiedi_modello = lambda *a, **k: (
            "AZIONE: invia | a=ironworks | tipo=decisione | oggetto=x | testo=sì", "", 0)
        try:
            esito = self.c.chiedi("sì, fai pure come hai detto")
        finally:
            modulo_cervello.chiedi_modello = prima
        self.prima_la_dice(esito)
        self.assertEqual(self.stato(identificativo), ("in-attesa", None))

    def test_vista_sulla_pagina_dopo_un_riavvio_basta_il_si(self):
        identificativo = self.arriva()
        server.attese()                                              # gives it the number
        server.segna_viste("1")
        server._cervello = modulo_cervello.Cervello()                # Ciro restarted
        self.assertTrue(server._cervello.chiedi("sì")["mandato"])
        self.assertEqual(self.stato(identificativo), ("risposta-consegnata", "S"))

    def test_dopo_l_elenco_un_si_non_va_a_quella_sentita_prima(self):
        self.ferma("gamma", "Cancello la cartella?")
        server.attese()
        numero = next(v["numero"] for v in self.c.numeri.elenco() if v["progetto"] == "gamma")
        server.segna_viste(str(numero))
        server.segna_annunciate([v["chiave"] for v in self.c.numeri.elenco()])
        self.c.segna_sentita(numero)
        self.ferma("alpha")
        self.ferma("beta", "Unisco la modifica?")
        dati = server.leggi_annunci()
        dati["ultimo"] -= 3601
        server.scrivi_annunci(dati, time.time())
        server.giro_avvisi()
        with server._coda_lock:
            messaggi, server._coda[:] = list(server._coda), []
        messaggi = server.filtra_coda(messaggi)
        self.pronuncia(messaggi)
        self.assertIn("2 domande ti aspettano", messaggi[0]["testo"])
        self.assertIn(messaggi[0].get("numero"), (0, None))
        self.c.sentite = [(c, quando - 10) for c, quando in self.c.sentite]
        esito = self.c.chiedi("sì")
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Quale domanda?", esito["risposta"])
        self.assertEqual(self.messaggi_a("gamma"), [])
        self.assertEqual(messaggi[0].get("numero"), 0)               # the page tells when the voice starts it


def load_tests(caricatore, _, __):
    """TestMaiSentita borrows setUp from TestRaggruppati: only its own tests run here."""
    prove = unittest.TestSuite(caricatore.loadTestsFromTestCase(TestNumero))
    prove.addTests(TestMaiSentita(nome) for nome in sorted(vars(TestMaiSentita)) if nome.startswith("test_"))
    prove.addTests(caricatore.loadTestsFromTestCase(TestSegretiNonDetti))
    return prove


class TestSegretiNonDetti(BaseDomande):
    def test_prima_te_la_dico_senza_segreti(self):                   # issue 137
        modulo_cervello.imposta("avvisi_ogni", 60)                   # grouped: not spoken at once
        identificativo = self.chiedi(progetto="ironworks", opzioni=SI_NO, raccomanda="S", bloccato="la build",
                                     domanda="Uso token=ghp_ABCDEFGHIJKLMNOPQRSTUV123456 per il push?")
        self.giro(voce=False)
        self.assertTrue(server.nascondi(identificativo))             # «chiudi uno»: its number is freed
        server.attese()
        risposta = self.c.chiedi("sì")["risposta"]
        self.assertIn("per il push", risposta)                       # read first, as before
        self.assertNotIn("ghp_", risposta)
        self.assertNotIn("ghp_", json.dumps(self.c.storico, ensure_ascii=False))
        self.aperta(identificativo)


if __name__ == "__main__":
    unittest.main()
