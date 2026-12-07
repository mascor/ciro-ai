"""#79: Ciro never reads links aloud and keeps spoken notices short.
Run from ciro/: python3 -m unittest tests.test_voce_breve"""

import re

from tests.test_coordinamento_ciro import BaseCiro, modulo_cervello, server
from tests.test_inglese import BaseInglese

# what must never be spoken: links, paths, e-mails, IDs and hashes
VIETATO = re.compile(r"https?://|www\.|\.(com|it|ai|io|org|net)\b|/Users/|~/|@|\b[0-9a-f]{7,}\b", re.I)

CAMPIONI = [
    "Ho aperto la PR: https://github.com/example/demo/pull/80. Approvi il merge?",
    "Vedi [la scheda](https://claude.ai/artifact/AbC123xyz) e github.com/example/demo",
    "File in /Users/demo/Documents/x.txt (messaggio: /Users/demo/.posta/m1.md), commit 518c8ac",
    "Progetto 1f3c5a7e-0b2d-4e6f-8a9c-1d3e5f7a9b0c aggiornato, scrivi a nome@example.com",
    "Link: www.example.it oppure <https://a.example.com/x?q=1>, poi conferma",
    "Il log e' in ~/.config/demo/log.txt: lo controllo?",
]

LUNGA = ("Ho finito la migrazione del database. Ho controllato tutti i log del server e i test "
         "sono verdi su entrambe le macchine, compreso il controllo dei permessi. "
         "Procedo con il deploy in produzione?")


def parole(frase):
    return len(frase.split())


class TestSenzaLink(BaseCiro):
    def test_nessun_link_nel_testo_parlabile(self):
        for campione in CAMPIONI:
            detto = server._testo_parlabile(campione)
            self.assertIsNone(VIETATO.search(detto), (campione, detto))

    def test_link_detto_una_volta(self):
        detto = server.senza_link("Vedi https://a.example.com/1 e https://b.example.com/2.")
        self.assertEqual(detto.count("link nel pannello"), 1)
        self.assertTrue(detto.endswith("."), detto)   # the full stop after a link stays

    def test_link_markdown_tiene_il_testo(self):
        self.assertEqual(server.senza_link("Apri [la scheda](https://example.com/x)."),
                         "Apri la scheda link nel pannello.")

    def test_restano_comandi_date_e_scelte(self):
        testo = "Collega DeepSeek con /connect: scelta A/B/C o S/N, il 24/11/2026 alle 10.30, versione 3.5."
        self.assertEqual(server.senza_link(testo), testo)

    def test_parla_wav_toglie_i_link(self):
        detti = []

        def ferma(testo):
            detti.append(testo)
            raise RuntimeError("stop")

        originale = server.per_voce
        server.per_voce = ferma
        try:
            with self.assertRaises(RuntimeError):
                server.parla_wav("Pronto: https://example.com/x/y e /Users/demo/a/b.txt")
        finally:
            server.per_voce = originale
        self.assertEqual(detti, ["Pronto: link nel pannello e"])


class TestBreve(BaseCiro):
    def test_corto_resta_uguale(self):
        self.assertEqual(server.breve("Procedo con il deploy?"), "Procedo con il deploy?")

    def test_tiene_la_domanda(self):
        detto = server.breve(LUNGA)
        self.assertLessEqual(parole(detto), server.PAROLE_AVVISO)
        self.assertTrue(detto.endswith("Procedo con il deploy in produzione?"), detto)

    def test_mai_a_meta_parola(self):
        testo = " ".join("parola%d" % i for i in range(40))
        detto = server.breve(testo)
        self.assertEqual(detto.split(), testo.split()[:server.PAROLE_AVVISO])

    def test_avviso_breve(self):
        voce = {"progetto": "alpha", "tipo": "decisione", "testo": LUNGA + " https://example.com/x"}
        frase = server._frase_avviso(voce)
        self.assertLessEqual(parole(frase), 25, frase)
        self.assertIsNone(VIETATO.search(frase), frase)

    def test_avviso_senza_punto_doppio(self):
        frase = server._frase_avviso({"progetto": "alpha", "tipo": "decisione", "testo": "x",
                                      "dettaglio": "Vedi https://example.com/pull/3. Approvi il merge?"})
        self.assertEqual(frase, "Da alpha, serve una decisione: Vedi link nel pannello. "
                                "Approvi il merge? Come rispondo?")

    def test_dettaglio_lungo_riassunto_e_tagliato(self):
        originale = modulo_cervello.domanda_per_voce
        modulo_cervello.domanda_per_voce = lambda testo: " ".join(["parola"] * 80)
        try:
            frase = server._frase_avviso({"progetto": "alpha", "tipo": "decisione", "testo": "Serve una scelta",
                                          "dettaglio": LUNGA})
        finally:
            modulo_cervello.domanda_per_voce = originale
        self.assertLessEqual(parole(frase), server.PAROLE_RIASSUNTO + 4, frase)

    def test_dettaglio_lungo_senza_modello(self):
        originale = modulo_cervello.domanda_per_voce
        modulo_cervello.domanda_per_voce = lambda testo: ""
        try:
            frase = server._frase_avviso({"progetto": "alpha", "tipo": "decisione", "testo": LUNGA,
                                          "dettaglio": LUNGA + " " + LUNGA})
        finally:
            modulo_cervello.domanda_per_voce = originale
        self.assertLessEqual(parole(frase), 25, frase)


class TestInglese(BaseInglese):
    def test_link_in_inglese(self):
        detto = server._testo_parlabile("See https://github.com/example/demo/pull/80. Do I merge?")
        self.assertEqual(detto, "See link in the panel. Do I merge?")

    def test_avviso_breve_in_inglese(self):
        lunga = ("I finished the database migration. I checked all the server logs and the tests are green "
                 "on both machines, including the permission check. Shall I deploy to production?")
        frase = server._frase_avviso({"progetto": "alpha", "tipo": "decisione", "testo": lunga})
        self.assertLessEqual(parole(frase), 25, frase)
        self.assertIn("Shall I deploy to production?", frase)
        self.assertIsNone(VIETATO.search(frase), frase)
