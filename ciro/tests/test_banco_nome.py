"""Name bench (#183). Run from ciro/: python3 -m unittest tests.test_banco_nome"""

import json
import unittest

from tests.test_coordinamento_ciro import BaseCiro, modulo_cervello, server

import banco_nome


class TestBancoNome(BaseCiro):
    def registrazioni(self, quante_chiamate=4, quante_normali=2):
        cartella = self.tmp / "audio" / "nome"
        cartella.mkdir(parents=True)
        etichette = {}
        for i in range(quante_chiamate + quante_normali):
            nome = "nome-%02d.wav" % i
            (cartella / nome).write_bytes(b"RIFF")
            etichette[nome] = {"frase": "ehi ciro" if i < quante_chiamate else "ciao a tutti",
                               "chiamata": i < quante_chiamate, "condizione": "x"}
        etichette["sparito.wav"] = {"frase": "ehi ciro", "chiamata": True, "condizione": "x"}   # file deleted
        etichette["frase-1.wav"] = "uno"   # a calibration label: not a name recording
        (cartella / "etichette.json").write_text(json.dumps(etichette), encoding="utf-8")
        return cartella

    def motore(self, testi, secondi=0.1):
        """An engine that answers from a {file name: text} table and takes `secondi`."""
        def trascrivi(percorso):
            self.adesso[0] += secondi
            return testi.get(percorso.name, "")
        return trascrivi

    def setUp(self):
        super().setUp()
        self.adesso = [0.0]

    def test_sceglie_il_motore_che_sente_il_nome(self):
        cartella = self.registrazioni()
        sordo = self.motore({})                                                       # hears nothing
        bravo = self.motore({"nome-00.wav": "Ehi Ciro", "nome-01.wav": "Ehi Ciro", "nome-02.wav": "Ciro",
                             "nome-03.wav": "Ehi Ciro", "nome-04.wav": "ciao a tutti"}, secondi=1.0)
        risultati, scelta = banco_nome.banco(cartella, {"sordo": sordo, "bravo": bravo}, orologio=lambda: self.adesso[0])
        self.assertEqual(len(risultati), 4)          # 2 alone + 2 ordered pairs
        self.assertEqual(risultati[("bravo",)], {"sentite": 4, "chiamate": 4, "falsi": 0, "normali": 2,
                                                 "secondi": 1.0})
        self.assertEqual(risultati[("sordo",)]["sentite"], 0)
        self.assertEqual(scelta, ("bravo",))        # same calls as «sordo poi bravo», faster

    def test_una_sveglia_sbagliata_pesa_piu_di_una_chiamata(self):
        cartella = self.registrazioni()
        tutto = {"nome-0%d.wav" % i: "Ehi Ciro" for i in range(6)}       # also the normal phrases
        prudente = {"nome-0%d.wav" % i: "Ehi Ciro" for i in range(3)}
        risultati, scelta = banco_nome.banco(cartella, {"tutto": self.motore(tutto),
                                                        "prudente": self.motore(prudente)},
                                             orologio=lambda: self.adesso[0])
        self.assertEqual(risultati[("tutto",)]["falsi"], 2)
        self.assertEqual(scelta, ("prudente",))

    def test_il_secondo_solo_se_il_primo_non_sente(self):
        cartella = self.registrazioni()
        primo = self.motore({"nome-00.wav": "Ehi Ciro", "nome-01.wav": "Ehi Ciro"}, secondi=0.1)
        secondo = self.motore({"nome-02.wav": "Ehi Ciro", "nome-03.wav": "Ehi Ciro"}, secondi=1.0)
        risultati, scelta = banco_nome.banco(cartella, {"primo": primo, "secondo": secondo},
                                             orologio=lambda: self.adesso[0])
        self.assertEqual(risultati[("primo", "secondo")]["sentite"], 4)
        self.assertEqual(scelta, ("primo", "secondo"))

    def test_motore_assente_o_in_errore(self):
        cartella = self.registrazioni()

        def rotto(percorso):
            raise RuntimeError("no")
        risultati, scelta = banco_nome.banco(cartella, {"assente": lambda p: None, "rotto": rotto,
                                                        "bravo": self.motore({"nome-00.wav": "Ehi Ciro"})},
                                             orologio=lambda: self.adesso[0])
        self.assertEqual(list(risultati), [("bravo",)])
        self.assertEqual(scelta, ("bravo",))

    def test_senza_registrazioni(self):
        self.assertEqual(banco_nome.banco(self.tmp / "niente", {"x": lambda p: ""}), ({}, None))

    def test_rapporto(self):
        risultati = {("apple", "whisper-grande"): {"sentite": 19, "chiamate": 20, "falsi": 0, "normali": 10,
                                                   "secondi": 0.3}}
        percorso = banco_nome.rapporto(self.tmp / "collaudi", risultati, ("apple", "whisper-grande"))
        testo = percorso.read_text(encoding="utf-8")
        self.assertIn("Scelto: apple poi whisper-grande", testo)
        self.assertIn("chiamate 19/20", testo)

    def test_nel_server_salva_la_scelta(self):
        cartella = self.registrazioni()
        prima = (server.cartella_audio, server.motori_nome, server.CONFIG_FACCIA, server.threading.Thread)
        try:
            server.cartella_audio = lambda: cartella.parent
            server.motori_nome = lambda: {"bravo": lambda p: "Ehi Ciro" if p.name < "nome-04" else "ciao"}
            server.CONFIG_FACCIA = self.tmp

            class Subito:
                def __init__(self, target, daemon=None):
                    self.target = target

                def start(self):
                    self.target()
            server.threading.Thread = Subito
            original_run = server.subprocess.run
            server.subprocess.run = lambda comando, **k: (comando[-1] and open(comando[-1], "wb").close())
            try:
                server.banco_nome_in_sottofondo()
            finally:
                server.subprocess.run = original_run
        finally:
            server.cartella_audio, server.motori_nome, server.CONFIG_FACCIA, server.threading.Thread = prima
        self.assertEqual(modulo_cervello.profilo_voce().get("motore_nome"), ["bravo"])
        self.assertTrue(list((self.tmp / "collaudi").glob("banco-nome-*.txt")))


if __name__ == "__main__":
    unittest.main()
