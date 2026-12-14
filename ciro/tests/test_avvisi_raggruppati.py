"""Few spoken alerts (#118) and the questions that keep someone blocked first (#119).

Run from ciro/: python3 -m unittest tests.test_avvisi_raggruppati
"""

import shutil
import time
import unittest

from tests.test_coordinamento_ciro import BaseCiro, modulo_cervello, server

ORA = 3600


class TestRaggruppati(BaseCiro):
    def setUp(self):
        super().setUp()
        modulo_cervello.imposta("avvisi_ogni", 60)
        self.sessioni = []
        modulo_cervello.leggi_sessioni = lambda: list(self.sessioni)
        server._visti = set()
        server._ultimo_avviso.clear()
        server._in_pausa.clear()
        server.giro_avvisi()          # the first round starts the hour

    def tearDown(self):
        server._visti = None
        server._ultimo_avviso.clear()
        server._in_pausa.clear()
        super().tearDown()

    def ferma(self, progetto, domanda="Procedo?", fermo="", da=5):
        self.sessioni = [s for s in self.sessioni if s["progetto"] != progetto] + [
            {"progetto": progetto, "stato": "ferma", "aspetta_utente": True, "da_secondi": da,
             "domanda": domanda, "fermo": fermo}]

    def passa_un_ora(self):
        dati = server.leggi_annunci()
        dati["ultimo"] -= ORA + 1
        dati["detti"] = {k: v - ORA - 1 for k, v in dati["detti"].items()}
        server.scrivi_annunci(dati, time.time())
        for sessione in self.sessioni:
            sessione["da_secondi"] += ORA + 1

    def dette(self):
        with server._coda_lock:
            messaggi, server._coda[:] = list(server._coda), []
        messaggi = server.filtra_coda(messaggi)
        self.pronuncia(messaggi)
        return [m["testo"] for m in messaggi]

    def test_le_altre_insieme_una_volta_ogni_ora(self):
        self.ferma("alpha")
        self.ferma("beta", "Unisco la modifica?")
        server.giro_avvisi()
        self.assertEqual(self.dette(), [])
        self.passa_un_ora()
        server.giro_avvisi()
        dette = self.dette()
        self.assertEqual(len(dette), 1)
        self.assertIn("2 domande ti aspettano", dette[0])
        self.assertIn("alpha", dette[0])
        self.assertIn("beta", dette[0])
        self.passa_un_ora()           # still open: never said twice
        server.giro_avvisi()
        self.assertEqual(self.dette(), [])

    def test_un_si_dopo_l_elenco_non_parte(self):
        self.ferma("alpha")
        self.ferma("beta", "Unisco la modifica?")
        self.passa_un_ora()
        server.giro_avvisi()
        self.dette()
        self.assertFalse(server._cervello.chiedi("sì")["mandato"])

    def test_una_sola_si_legge_intera(self):
        self.ferma("alpha", "Unisco la modifica?")
        self.passa_un_ora()
        server.giro_avvisi()
        dette = self.dette()
        self.assertEqual(len(dette), 1)
        self.assertIn("Unisco la modifica?", dette[0])
        self.assertIn("Domanda uno", dette[0])

    def test_pagina_addormentata_un_annuncio_solo_con_le_aperte(self):
        self.ferma("alpha")
        self.passa_un_ora()
        server.giro_avvisi()
        self.ferma("beta", "Unisco?")
        self.ferma("gamma", "Pubblico?")
        self.passa_un_ora()
        server.giro_avvisi()
        self.sessioni = [s for s in self.sessioni if s["progetto"] != "alpha"]   # answered meanwhile
        dette = self.dette()
        self.assertEqual(len(dette), 1)
        self.assertIn("2 domande ti aspettano", dette[0])
        self.assertNotIn("alpha", dette[0])

    def test_chi_tiene_fermo_qualcuno_si_dice_subito_e_una_volta(self):
        self.ferma("alpha", da=900)
        self.ferma("beta", "Mando il preventivo?", fermo="Rossi (cliente)")
        server.giro_avvisi()
        dette = self.dette()
        self.assertEqual(len(dette), 1)
        self.assertTrue(dette[0].startswith("Urgente, aspetta Rossi"), dette[0])
        self.assertEqual(server.attese()[0]["progetto"], "beta")      # first in the list
        prima, self.sessioni = self.sessioni, []                      # a flicker of the list
        server.giro_avvisi()
        self.sessioni = prima
        server._ultimo_avviso.clear()
        server.giro_avvisi()
        self.assertEqual(self.dette(), [])

    def test_stessa_frase_piu_tardi_e_una_domanda_nuova(self):
        self.ferma("beta", "Procedo?", fermo="Rossi")
        server.giro_avvisi()
        self.assertEqual(len(self.dette()), 1)
        self.sessioni = []
        server.giro_avvisi()
        self.passa_un_ora()
        server._ultimo_avviso.clear()
        self.ferma("beta", "Procedo?", fermo="Rossi", da=3)
        server.giro_avvisi()
        self.assertEqual(len(self.dette()), 1)

    def test_attesa_passiva_mai_a_voce(self):
        self.sessioni = [{"progetto": "alpha", "stato": "ferma", "aspetta_utente": True, "da_secondi": 5,
                          "domanda": "", "attese_per_utente": ["te, che devi provare la voce"]}]
        self.passa_un_ora()
        server.giro_avvisi()
        self.assertEqual(self.dette(), [])

    def test_strutturata_aspetta_l_ora_e_si_risponde_con_il_numero(self):
        self.chiedi(progetto="ironworks")
        self.giro()
        self.assertEqual(self.dette(), [])
        server.attese()                                # the page shows it, with its number
        server.segna_viste("1")
        self.assertTrue(server._cervello.chiedi("1 B")["mandato"])

    def test_strutturata_che_tiene_fermo_qualcuno(self):
        self.chiedi(progetto="ironworks", testo="Contesto: pronto.\nAspetta: Bianchi (collega)")
        self.giro()
        dette = self.dette()
        self.assertEqual(len(dette), 1)
        self.assertIn("aspetta Bianchi", dette[0])

    def test_in_silenzio_l_ora_aspetta(self):
        self.ferma("alpha")
        self.passa_un_ora()
        server._cervello.imposta_silenzio("una")
        server.giro_gruppo(server.attese())
        server._cervello.imposta_silenzio(None)
        self.assertEqual(self.dette(), [])
        server.giro_avvisi()
        self.assertEqual(len(self.dette()), 1)

    def test_in_pausa_non_si_ripete_dopo(self):
        server.imposta_pausa(True)
        self.ferma("alpha")
        server.giro_avvisi()
        server.imposta_pausa(False)
        self.assertIn("alpha", server.frase_ripresa())
        self.passa_un_ora()
        server.giro_avvisi()
        self.assertEqual(self.dette(), [])


class TestRigaAspetta(unittest.TestCase):
    def test_forme(self):
        for testo, atteso in (
                ("**Contesto:** x\n**Aspetta:** Rossi (cliente).\n\nProcedo? (S/N)", "Rossi (cliente)"),
                ("- Aspetta: il collega di magazzino\nProcedo?", "il collega di magazzino"),
                ("**Waiting:** Anna\nShall I go?", "Anna"),
                ("**Aspetta:** nessuno.\nProcedo?", ""), ("Aspetta: «nessuno»\nProcedo?", ""),
                ("Waiting: nobody\nGo?", ""), ("Aspetta: tu", ""),
                ("Il server aspetta: riavvio?", ""), ("Procedo?", ""), ("", "")):
            with self.subTest(testo):
                self.assertEqual(server.estrai_fermo(testo), atteso)


class TestRigaAspettaNellaPosta(BaseCiro):                           # issue 130
    def test_ordinary_mail_keeps_the_line_to_one_line(self):
        for testo, atteso in (
                ("Contesto: pronto.\nAspetta: Rossi\nProcedo?", "Rossi"),
                ("Aspetta: Rossi\ntoken=FAKE123456789\nProcedo?", "Rossi"),
                ("Contesto: pronto.\nProcedo?\nAspetta: Rossi", "Rossi"),
                ("Aspetta: nessuno\nProcedo?", "")):
            with self.subTest(testo):
                shutil.rmtree(self.tmp / "posta", ignore_errors=True)
                server.modulo_posta.invia("ironworks", "opencode", "richiesta", "Procedo?", testo, azione="decisione")
                voci = [v for v in server.attese() if v.get("progetto") == "ironworks"]
                self.assertEqual([v["fermo"] for v in voci], [atteso])


if __name__ == "__main__":
    unittest.main()
