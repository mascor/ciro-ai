"""#194: session questions are spoken short, with options as words.
Run from ciro/: python3 -m unittest tests.test_domande_brevi"""

from tests.test_coordinamento_ciro import BaseCiro, server

DOMANDA = {"progetto": "alpha", "domanda": "Approvi il merge della PR #12 (import dei file zip + colonna "
           "blurred_key nel catalogo)?", "opzioni": {"A": "S Unisci (consigliata)", "B": "N Non ancora"}}


class TestDomandeBrevi(BaseCiro):
    def test_niente_dettagli_tecnici(self):
        frase = server.frase_domanda(dict(DOMANDA))
        self.assertIn("Approvi il merge della PR #12?", frase)
        for vietato in ("(", "blurred_key", "zip", "consigliata"):
            self.assertNotIn(vietato, frase)

    def test_opzioni_a_parole_senza_lettere(self):
        frase = server.frase_domanda(dict(DOMANDA))
        self.assertIn("uno, unisci; due, non ancora.", frase)
        self.assertIn("Consiglia uno.", frase)
        self.assertTrue(frase.endswith("Come rispondo?"), frase)

    def test_opzione_parlata(self):
        self.assertEqual(server.opzione_parlata("S Unisci (consigliata)"), ("unisci", True))
        self.assertEqual(server.opzione_parlata("A) Procedi con `deploy.sh`"), ("procedi con", False))
        self.assertEqual(server.opzione_parlata("Rimanda a domani"), ("rimanda a domani", False))
        self.assertEqual(server.opzione_parlata("A volte"), ("a volte", False))

    def test_senza_dettagli_non_svuota(self):
        self.assertEqual(server.senza_dettagli("(solo parentesi)"), "(solo parentesi)")
        self.assertEqual(server.senza_dettagli("Procedo con il deploy?"), "Procedo con il deploy?")

    def test_piu_corta(self):
        self.assertLessEqual(len(server.frase_domanda(dict(DOMANDA))), 100)
