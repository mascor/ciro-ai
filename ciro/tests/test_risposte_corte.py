"""Short numbered answers at the first try: «3 S», «3B», and questions seen on the page (#115).

Run from ciro/: python3 -m unittest tests.test_risposte_corte
"""

import json
import unittest
from pathlib import Path

from tests.test_coordinamento_ciro import BaseCiro, domande, modulo_cervello, posta, server

SI_NO = {"opzioni": {"S": "procedi", "N": "fermati"}, "raccomanda": "S"}


class TestRisposteCorte(BaseCiro):
    def apri(self, progetto, **altro):
        identificativo = self.chiedi(progetto=progetto, **altro)
        self.giro()
        return identificativo

    def scelta(self, identificativo):
        return (domande.leggi(identificativo).get("risposta") or {}).get("scelta")

    def test_si_e_no_con_una_lettera(self):
        for detto, attesa in (("1 S", "S"), ("1S", "S"), ("1 s.", "S"), ("uno, esse", "S"),
                              ("1 N", "N"), ("1n", "N"), ("la uno: enne", "N")):
            with self.subTest(detto):
                self.tearDown()
                self.setUp()
                prima = self.apri("ironworks", **SI_NO)
                self.apri("contoso", **SI_NO)       # the last one said: the number must win
                esito = server._cervello.chiedi(detto)
                self.assertTrue(esito["mandato"], esito)
                self.assertEqual(self.scelta(prima), attesa)

    def test_lettera_attaccata_al_numero(self):
        for detto in ("1 B", "1B", "1b", "uno bi"):
            with self.subTest(detto):
                self.tearDown()
                self.setUp()
                prima = self.apri("ironworks")
                self.apri("contoso")
                esito = server._cervello.chiedi(detto)
                self.assertTrue(esito["mandato"], esito)
                self.assertEqual(self.scelta(prima), "B")

    def non_detta(self, chiave):
        file = Path(modulo_cervello.CONTESTO).with_name("numeri-domande.json")
        dati = json.loads(file.read_text(encoding="utf-8"))
        dati[chiave].pop("detta", None)
        file.write_text(json.dumps(dati), encoding="utf-8")

    def test_vista_sullo_schermo_parte_subito(self):
        prima = self.apri("ironworks", **SI_NO)
        self.non_detta(prima)
        server.segna_viste("1")
        esito = server._cervello.chiedi("1 S")
        self.assertTrue(esito["mandato"], esito)

    def test_un_altra_vista_non_basta(self):
        prima = self.apri("ironworks", **SI_NO)
        self.apri("contoso", **SI_NO)
        self.non_detta(prima)
        server.segna_viste("2")
        esito = server._cervello.chiedi("1 S")
        self.assertFalse(esito["mandato"], esito)
        self.assertIn("Prima te la dico", esito["risposta"])
        self.assertIsNone(self.scelta(prima))

    def test_viste_strane_non_rompono(self):
        for testo in ("", None, "x", "1,,x,-3", "99", "²", "1" * 500):
            server.segna_viste(testo)

    def test_la_sessione_riceve_anche_la_domanda(self):
        posta.invia("contoso", "opencode", "decisione", "Unisco la PR?", "S/N", azione="decisione")
        voce = next(v for v in server.attese() if v["progetto"] == "contoso")
        server.segna_viste(str(voce["numero"]))
        esito = server._cervello.chiedi("%d S" % voce["numero"])
        self.assertTrue(esito["mandato"], esito)
        testo = self.messaggi_a("contoso")[0].read_text(encoding="utf-8")
        self.assertIn("Sì (risposta di", testo)
        self.assertIn("Domanda: " + voce["testo"], testo)

    def test_risposta_per_numero_sbagliato(self):
        self.apri("ironworks", **SI_NO)
        esito = server._cervello.chiedi("7 S")
        self.assertFalse(esito["mandato"])
        self.assertIn("Non c'è una domanda sette", esito["risposta"])


if __name__ == "__main__":
    unittest.main()
