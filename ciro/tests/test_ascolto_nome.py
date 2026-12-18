"""Waiting for the name follows the name bench and logs near misses (#184).
Run from ciro/: python3 -m unittest tests.test_ascolto_nome"""

import unittest

from tests.test_coordinamento_ciro import BaseCiro, modulo_cervello, server

import nome as modulo_nome


class TestAscoltoNome(BaseCiro):
    def setUp(self):
        super().setUp()
        self.registrati = []
        self.prima = (server.registra, dict(server.MOTORI_NOME), server.trascrivi_apple, server.trascrivi_whisper)
        server.registra = lambda tipo, **campi: self.registrati.append((tipo, campi))

    def tearDown(self):
        server.registra, motori, server.trascrivi_apple, server.trascrivi_whisper = self.prima
        server.MOTORI_NOME.clear()
        server.MOTORI_NOME.update(motori)
        super().tearDown()

    def test_ordine_predefinito_e_scelto(self):
        self.assertEqual(server.ordine_motori_nome(), ["apple", "whisper-grande"])
        modulo_cervello.aggiorna_profilo(motore_nome=["whisper-rapido"])
        self.assertEqual(server.ordine_motori_nome(), ["whisper-rapido", "whisper-grande"])
        modulo_cervello.aggiorna_profilo(motore_nome=["apple-senza-parole", "whisper-grande"])
        self.assertEqual(server.ordine_motori_nome(), ["apple-senza-parole", "whisper-grande"])
        modulo_cervello.aggiorna_profilo(motore_nome=["sconosciuto"])
        self.assertEqual(server.ordine_motori_nome(), ["apple", "whisper-grande"])

    def test_il_primo_che_sente_qualcosa(self):
        chiamati = []

        def motore(nome, testo):
            def trascrivi(percorso, durata):
                chiamati.append(nome)
                return testo
            return trascrivi
        server.MOTORI_NOME.update({"whisper-rapido": motore("whisper-rapido", ""),
                                   "apple-senza-parole": motore("apple-senza-parole", "Ehi Ciro"),
                                   "whisper-grande": motore("whisper-grande", "Ciro")})
        modulo_cervello.aggiorna_profilo(motore_nome=["whisper-rapido", "apple-senza-parole"])
        self.assertEqual(server.trascrivi_nome("x.wav", 1.0), "Ehi Ciro")
        self.assertEqual(chiamati, ["whisper-rapido", "apple-senza-parole"])
        server.MOTORI_NOME["apple-senza-parole"] = motore("apple-senza-parole", None)   # not available
        self.assertEqual(server.trascrivi_nome("x.wav", 1.0), "Ciro")   # whisper large always last

    def test_predefinito_come_prima(self):
        chiamati = []
        server.trascrivi_apple = lambda percorso: chiamati.append("apple") or ""
        server.trascrivi_whisper = lambda percorso, durata, grande=False: chiamati.append(("whisper", grande)) or "Ciro"
        self.assertEqual(server.trascrivi_nome("x.wav", 1.0), "Ciro")
        self.assertEqual(chiamati, ["apple", ("whisper", True)])

    def test_quasi_il_nome_registrato_senza_testo(self):
        server.nota_ascolto_nome("Hero, spegni i monitor.", False, adesso=1000)
        self.assertEqual(self.registrati, [("nome-quasi", {"distanza": 2, "parole": 4})])
        self.registrati.clear()
        server.nota_ascolto_nome("metti la musica", False, adesso=1001)
        server.nota_ascolto_nome("si", False, adesso=1002)
        self.assertEqual([t for t, _ in self.registrati], [])

    def test_distanza_dal_nome(self):
        self.assertEqual(modulo_nome.distanza_dal_nome("Ciro, come va?"), 0)
        self.assertEqual(modulo_nome.distanza_dal_nome("Hero"), 2)
        self.assertEqual(modulo_nome.distanza_dal_nome(""), 99)


if __name__ == "__main__":
    unittest.main()
