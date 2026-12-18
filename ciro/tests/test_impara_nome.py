"""Name training «Ciro, impara il nome» (#182). Run from ciro/:
python3 -m unittest tests.test_impara_nome"""

import json
import unittest

from tests.test_collaudo import BaseCollaudo
from tests.test_coordinamento_ciro import BaseCiro, server

import collaudo as modulo_collaudo
import nome as modulo_nome


def chiamate():
    return [v for v in modulo_collaudo.voci_nome() if v["chiamata"]]


class TestImparaNome(BaseCollaudo):
    def tutte_le_chiamate(self, detta="Ehi Ciro"):
        for voce in chiamate():
            self.c.gestisci(detta + (", come va?" if "," in voce["frase"] else ""), 0.05)

    def test_venti_chiamate_poi_dieci_frasi_normali(self):
        voci = modulo_collaudo.voci_nome()
        self.assertEqual((len(chiamate()), len(voci)), (20, 30))
        self.assertEqual(len({v["condizione"] for v in chiamate()}), 4)
        for voce in voci[20:]:   # everyday talk: the fixed name rules never take it
            self.assertEqual(modulo_nome.togli_nome(voce["frase"]), (False, voce["frase"]), voce["frase"])

    def test_sessione_completa(self):
        frase = self.c.avvia("nome")
        self.assertIn("venti chiamate", frase)
        self.assertIn("Da vicino", frase)
        self.assertEqual(self.c.fase, "frasi")
        self.assertEqual(self.pausa, {"attiva": True, "solo": ["prova-ciro", "prova-due"]})
        guida = self.c.stato_guida()
        self.assertEqual((guida["passo"], guida["totale"], guida["dire"]), (1, 30, "ehi ciro"))
        risposta = self.c.gestisci("Ehi Ciro", 0.05)["risposta"]
        self.assertEqual(risposta, "Di': ehi ciro.")   # same condition: not announced again
        for _ in range(4):
            risposta = self.c.gestisci("Ehi Ciro", 0.05)["risposta"]
        self.assertTrue(risposta.startswith("Ora dall'altra parte della stanza."), risposta)
        for voce in chiamate()[5:]:
            self.c.gestisci("Ehi Ciro, come va?" if "," in voce["frase"] else "Ehi Ciro", 0.05)
        self.assertIn("non chiamarmi", self.c.stato_guida()["spiegazione"])
        for voce in modulo_collaudo.voci_nome()[20:]:
            self.c.gestisci(voce["frase"], 0.05)
        self.assertEqual(self.c.fase, "fine")
        self.assertEqual(self.c.riepilogo, "Nome: ti ho riconosciuto 20 chiamate su 20, "
                                           "e 0 frasi normali su 10 mi avrebbero svegliato.")
        self.assertEqual(self.c.stato_guida()["titolo"], "Addestramento del nome finito")
        self.assertEqual(self.pausa, {"attiva": False, "solo": []})
        rapporto = self.rapporti()[0]
        self.assertTrue(rapporto.name.startswith("nome-"))
        self.assertIn("ADDESTRAMENTO DEL NOME", rapporto.read_text(encoding="utf-8"))

    def test_una_prova_sola_per_frase(self):
        self.c.avvia("nome")
        self.c.gestisci("buongiorno a tutti", 0.05)   # a call not heard as the name: missed, no retry
        self.assertEqual(self.c.indice, 1)
        self.assertFalse(self.c.frasi_sentite[0]["ok"])

    def test_variante_imparata_e_tolta_da_una_frase_normale(self):
        self.c.avvia("nome")
        self.c.gestisci("quacca", 0.05)      # far from «Ciro»: learned only the second time (#39)
        self.c.gestisci("quacca", 0.05)
        self.assertEqual(modulo_nome.togli_nome("quacca"), (True, ""))
        self.assertEqual([r["ok"] for r in self.c.frasi_sentite], [False, True])
        while self.c.voci_nome[self.c.indice]["chiamata"]:
            self.c.gestisci("Ehi Ciro, come va?" if "," in self.c.frasi[self.c.indice] else "Ehi Ciro", 0.05)
        self.c.gestisci("quacca le chiavi", 0.05)   # a normal phrase taken as a call: the variant goes
        self.assertFalse(self.c.frasi_sentite[-1]["ok"])
        self.assertEqual(self.c.dimenticate, ["quacca"])
        self.assertEqual(modulo_nome.togli_nome("quacca")[0], False)

    def test_nome_detto_male_prima_della_richiesta(self):
        self.c.avvia("nome")
        while "," not in self.c.frasi[self.c.indice]:
            self.c.gestisci("Ehi Ciro", 0.05)
        self.c.gestisci("Eishiro, come va?", 0.05)   # sounds like the name: a call
        self.assertTrue(self.c.frasi_sentite[-1]["ok"])
        self.c.gestisci("Siro come va?", 0.05)        # how this voice says it: learned
        self.assertTrue(self.c.frasi_sentite[-1]["ok"])
        self.assertIn("siro", modulo_nome.varianti())

    def test_chiamata_non_sentita_conta_come_persa(self):
        self.c.avvia("nome")
        self.assertTrue(self.c.senza_testo())
        self.assertEqual(self.c.indice, 1)
        self.assertEqual(self.c.frasi_sentite[0]["ok"], False)
        while self.c.voci_nome[self.c.indice]["chiamata"]:
            self.c.gestisci("Ehi Ciro", 0.05)
        self.assertFalse(self.c.senza_testo())   # a normal phrase not heard is asked again

    def test_silenzio_su_frase_normale_non_e_una_sveglia(self):
        self.c.avvia("nome")
        while self.c.voci_nome[self.c.indice]["chiamata"]:
            self.c.gestisci("Ehi Ciro, come va?" if "," in self.c.frasi[self.c.indice] else "Ehi Ciro", 0.05)
        for _ in range(20):   # nobody speaks: each normal phrase times out
            self.avanti(modulo_collaudo.ATTESA_FRASE + 1)
        self.assertEqual(self.c.fase, "fine")
        self.assertIn("0 frasi normali su 10", self.c.riepilogo)

    def test_basta_ferma(self):
        self.c.avvia("nome")
        self.assertEqual(self.c.gestisci("basta", 0.05)["risposta"], "Addestramento del nome fermato.")
        self.assertEqual(self.c.fase, "spento")
        self.assertEqual(self.pausa, {"attiva": False, "solo": []})

    def test_ripeti_e_etichetta(self):
        self.c.avvia("nome")
        self.assertIn("Da vicino", self.c.ripeti())
        self.assertEqual(self.c.voce_corrente(), {"frase": "ehi ciro", "chiamata": True,
                                                  "condizione": "Da vicino, con voce normale."})

    def test_dopo_nome(self):
        chiamato = []
        self.c.dopo_nome = lambda: chiamato.append(True)
        self.c.avvia("nome")
        for _ in range(30):
            self.c.gestisci("Ehi Ciro", 0.05)
        self.assertEqual(chiamato, [True])


class TestImparaNomeNelServer(BaseCiro):
    def test_a_voce(self):
        server._cervello.collaudo = modulo_collaudo.Collaudo(
            dire=lambda frase, **extra: None, stato_pausa=server.stato_pausa,
            imposta_pausa=server.imposta_pausa, cartella=self.tmp / "collaudi", righe_registro=lambda dal: [])
        for detto in ("Ciro, impara il nome", "ciro impara il tuo nome."):
            esito = server._cervello.chiedi(detto)
            self.assertIn("venti chiamate", esito["risposta"], detto)
            self.assertEqual(server._cervello.collaudo.modo, "nome")
            server._cervello.collaudo.ferma()
        self.assertEqual(self.chiamate_modello, [])

    def test_audio_salvato_con_etichetta(self):
        voce = {"frase": "ehi ciro", "chiamata": True, "condizione": "Ora a voce bassa."}
        percorso = server.salva_audio_etichettato(b"RIFF....", voce, True, cartella=self.tmp / "audio")
        self.assertEqual(percorso.parent, self.tmp / "audio" / "nome")
        etichette = json.loads((percorso.parent / "etichette.json").read_text(encoding="utf-8"))
        self.assertEqual(etichette[percorso.name], voce)
        percorso = server.salva_audio_etichettato(b"RIFF....", {"frase": "uno"}, cartella=self.tmp / "audio")
        etichette = json.loads((self.tmp / "audio" / "etichette.json").read_text(encoding="utf-8"))
        self.assertEqual(etichette[percorso.name], "uno")   # the calibration bench keeps plain labels


class TestProvaNome(BaseCollaudo):
    """«Ciro, prova il nome» (#185): 20 calls, then 10 minutes of normal talk."""

    def chiamate_dette(self, quante_bene=20):
        for i in range(20):
            frase = self.c.frasi[self.c.indice]
            if i < quante_bene:
                self.c.gestisci("Ehi Ciro, come va?" if "," in frase else "Ehi Ciro", 0.05)
            else:
                self.c.gestisci("buongiorno", 0.05)

    def test_venti_chiamate_poi_conversazione(self):
        frase = self.c.avvia("prova-nome")
        self.assertIn("dieci minuti", frase)
        self.assertEqual(len(self.c.frasi), 20)
        self.assertEqual(self.c.stato_guida()["titolo"], "Prova del nome · chiamate")
        self.chiamate_dette()
        self.assertEqual(self.c.fase, "sveglie")
        guida = self.c.stato_guida()
        self.assertEqual((guida["fase"], guida["secondi"]), ("sveglie", 600))
        self.assertIn("10 minuti", guida["spiegazione"])
        self.assertEqual(self.c.gestisci("che ore sono", 0.05)["risposta"], "")   # not a command
        self.avanti(300)
        self.assertEqual(self.c.fase, "sveglie")
        self.avanti(301)
        self.assertEqual(self.c.fase, "fine")
        self.assertEqual(self.c.riepilogo, "Prova del nome: 20 chiamate su 20; sveglie sbagliate in dieci minuti: 0. "
                                           "Obiettivo raggiunto.")
        self.assertEqual(self.pausa, {"attiva": False, "solo": []})
        self.assertTrue(self.rapporti()[0].name.startswith("prova-nome-"))

    def test_sveglia_sbagliata_e_chiamate_perse(self):
        self.c.avvia("prova-nome")
        self.chiamate_dette(quante_bene=19)
        self.c.sveglia("Ehi Ciro, che ne pensi")
        self.avanti(601)
        self.assertIn("19 chiamate su 20; sveglie sbagliate in dieci minuti: 1.", self.c.riepilogo)
        self.assertIn("Obiettivo non ancora raggiunto.", self.c.riepilogo)
        self.assertIn("Sveglie sbagliate nella conversazione normale: 1", self.rapporti()[0].read_text(encoding="utf-8"))

    def test_la_prova_non_impara(self):
        self.c.avvia("prova-nome")
        self.c.gestisci("quacca", 0.05)
        self.c.gestisci("quacca", 0.05)
        self.assertEqual([r["ok"] for r in self.c.frasi_sentite], [False, False])
        self.assertEqual(modulo_nome.varianti(), [])

    def test_ultima_chiamata_non_sentita_avvia_la_conversazione(self):
        self.c.avvia("prova-nome")
        for _ in range(19):
            self.c.gestisci("Ehi Ciro", 0.05)
        self.assertTrue(self.c.senza_testo())
        self.assertEqual(self.c.fase, "sveglie")
        self.assertTrue(self.detti[-1].startswith("Ora parla normalmente"))

    def test_basta_ferma_la_conversazione(self):
        self.c.avvia("prova-nome")
        self.chiamate_dette()
        self.assertEqual(self.c.gestisci("basta", 0.05)["risposta"], "Prova del nome fermata.")


class TestProvaNomeNelServer(BaseCiro):
    def setUp(self):
        super().setUp()
        self.collaudo_prima = server._collaudo
        server._collaudo = modulo_collaudo.Collaudo(
            dire=lambda frase, **extra: None, stato_pausa=server.stato_pausa,
            imposta_pausa=server.imposta_pausa, cartella=self.tmp / "collaudi", righe_registro=lambda dal: [])
        server._cervello.collaudo = server._collaudo

    def tearDown(self):
        server._collaudo = self.collaudo_prima
        super().tearDown()

    def test_a_voce(self):
        esito = server._cervello.chiedi("Ciro, prova il nome")
        self.assertIn("venti chiamate", esito["risposta"])
        self.assertEqual(server._collaudo.modo, "prova-nome")

    def test_sveglia_contata_e_non_apre_la_conversazione(self):
        server._collaudo.avvia("prova-nome")
        for _ in range(20):
            server._collaudo.gestisci("Ehi Ciro", 0.05)
        self.assertEqual(server.conta_sveglia("Ehi Ciro, metti la musica"), (False, "Ehi Ciro, metti la musica"))
        self.assertEqual(server.conta_sveglia("metti la musica"), (False, "metti la musica"))
        self.assertEqual(len(server._collaudo.sveglie), 1)
        self.assertEqual(server.conta_sveglia("Ciro, basta"), (True, "basta"))   # stops the test
        self.assertEqual(len(server._collaudo.sveglie), 1)


if __name__ == "__main__":
    unittest.main()
