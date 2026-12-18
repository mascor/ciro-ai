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


if __name__ == "__main__":
    unittest.main()
