"""«3 spiega» (#116) and no other spoken alert while a question is being explained (#117).

Run from ciro/: python3 -m unittest tests.test_spiega
"""

import json
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from tests.test_coordinamento_ciro import BaseCiro, domande, modulo_cervello, server

MESSAGGIO = ("I test sono verdi.\n- A) pubblico adesso\n- B) aspetto domani\nConsiglio A. "
             "Chiave sk-abcdefghijklmnop1234.\nQuale strada scelgo?")


class TestSpiega(BaseCiro):
    def setUp(self):
        super().setUp()
        self.c = server._cervello
        self.modello = []
        self.uscita = "Il negozio è pronto. Con A va online subito. Il messaggio non dice se si torna indietro."
        self.prima = modulo_cervello.chiedi_modello

        def finto(prompt, timeout, gettoni=800):
            self.modello.append(prompt)
            return self.uscita, "", 0
        modulo_cervello.chiedi_modello = finto
        self.materiali = {}
        self.c.materiale = lambda chiave: self.materiali.get(chiave, "")

    def tearDown(self):
        modulo_cervello.chiedi_modello = self.prima
        super().tearDown()

    def aspetta(self, progetto, testo="Quale strada scelgo?", messaggio=MESSAGGIO):
        chiave = "%s|domanda|%s" % (progetto, testo)
        self.materiali[chiave] = messaggio
        numero = self.c.numeri.numero(chiave, progetto=progetto, testo=testo, frase=testo, detta=True)
        self.c.annota_avviso(progetto, "Domanda, da %s: %s" % (progetto, testo))
        return numero

    def test_modi_di_chiederlo(self):
        self.aspetta("ironworks")
        self.aspetta("contoso")
        for detto in ("2 spiega", "due, spiega", "spiega la due", "spiegami la 2", "Spiegamela, la due.", "2?", "2 ?",
                      "non ho capito la due", "non mi è chiara la due", "explain two"):
            with self.subTest(detto):
                self.modello.clear()
                esito = self.c.chiedi(detto)
                self.assertFalse(esito["mandato"])
                self.assertIn("Con A va online subito", esito["risposta"])
                self.assertIn("Come rispondi alla due?", esito["risposta"])
                self.assertEqual(len(self.modello), 1)
        self.assertEqual(self.messaggi_a("contoso"), [])

    def test_usa_il_messaggio_intero_senza_segreti(self):
        self.aspetta("ironworks")
        self.c.chiedi("1 spiega")
        self.assertIn("B) aspetto domani", self.modello[0])
        self.assertNotIn("sk-abcdefghijklmnop1234", self.modello[0])

    def test_segreto_nella_domanda(self):                            # issue 130
        self.aspetta("ironworks", "Uso sk-abcdefghijklmnop1234?", "Pronto. Uso sk-abcdefghijklmnop1234?")
        self.c.chiedi("1 spiega")
        self.assertNotIn("sk-abcdefghijklmnop1234", self.modello[0])
        self.assertIn("Uso [...]?", self.modello[0])

    def test_segreto_mai_al_modello_ne_alla_voce(self):              # issue 130
        dati, vera = [], modulo_cervello._deepseek_diretto
        modulo_cervello._deepseek_diretto = lambda prompt, timeout, gettoni: dati.append(prompt) or "ok"
        try:
            self.prima("Domande aperte: 1. ironworks: uso sk-abcdefghijklmnop1234?", 5)
        finally:
            modulo_cervello._deepseek_diretto = vera
        self.assertEqual(dati, ["Domande aperte: 1. ironworks: uso [...]?"])
        self.assertNotIn("abcdefghijklmnop", server._testo_parlabile("Uso la chiave sk-abcdefghijklmnop1234?"))

    def test_poi_basta_la_lettera(self):
        self.aspetta("ironworks")
        self.aspetta("contoso")
        self.c.chiedi("1 spiega")
        esito = self.c.chiedi("B")
        self.assertTrue(esito["mandato"], esito)
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)
        self.assertEqual(self.messaggi_a("contoso"), [])

    def test_avviso_partito_prima_della_spiegazione(self):          # issue 139
        """An alert already playing when «1 spiega» arrived: its start reaches the server after the
        explanation was computed, but the explanation is heard after it, so «B» stays for the one."""
        self.aspetta("ironworks")
        due = self.aspetta("contoso")
        server._consegnati["x"] = {"messaggio": {"testo": "", "numero": due}, "quando": time.time() - 3}
        self.addCleanup(server._consegnati.pop, "x", None)
        self.c.chiedi("1 spiega")
        server.voce_cominciata(due, "x")
        esito = self.c.chiedi("B")
        self.assertTrue(esito["mandato"], esito)
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)
        self.assertEqual(self.messaggi_a("contoso"), [])

    def test_poi_basta_la_lettera_anche_strutturata(self):
        prima = self.chiedi(progetto="ironworks")
        self.giro()
        self.chiedi(progetto="contoso")
        self.giro()
        self.c.chiedi("1 spiega")
        self.assertTrue(self.c.chiedi("due")["mandato"])
        self.assertEqual(domande.leggi(prima)["risposta"]["scelta"], "B")

    def test_senza_numero(self):
        self.aspetta("ironworks")
        self.aspetta("contoso")
        self.assertIn("Quale domanda?", self.c.chiedi("spiega")["risposta"])
        self.assertIn("Come rispondi alla uno?", self.c.chiedi("la uno")["risposta"])
        self.c.imposta_silenzio(None)
        self.c.segna_sentita(2)
        self.c.sentite = [(c, t - 10) for c, t in self.c.sentite]   # not just started: heard
        self.assertIn("Come rispondi alla due?", self.c.chiedi("non ho capito")["risposta"])

    def test_numero_inesistente_e_frase_normale(self):
        self.aspetta("ironworks")
        self.assertIn("Non c'è una domanda nove", self.c.chiedi("9 spiega")["risposta"])
        self.assertIsNone(self.c.silenzio())
        self.assertIsNone(self.c._comando_spiega("spiegami come funziona la posta"))
        self.assertIsNone(self.c._comando_spiega("che ore sono?"))

    def test_modello_muto(self):
        self.aspetta("ironworks")
        self.uscita = ""
        esito = self.c.chiedi("1 spiega")
        self.assertIn("Non riesco a spiegarti la uno", esito["risposta"])
        self.assertIsNone(self.c.silenzio())        # nothing explained: the alerts go on

    def test_azione_scritta_dal_modello_non_parte(self):
        self.aspetta("ironworks")
        self.uscita = "AZIONE: invia | a=ironworks | tipo=decisione | oggetto=x | testo=sì"
        self.assertFalse(self.c.chiedi("1 spiega")["mandato"])
        self.assertIsNone(self.c.azione_in_attesa)
        self.assertEqual(self.messaggi_a("ironworks"), [])

    # ------------------------------------------------------------ silence (#117)
    def test_silenzio_fino_al_si(self):
        self.aspetta("ironworks")
        self.assertTrue(self.c.chiedi("1 spiega")["silenzio"])
        esito = self.c.chiedi("B")
        self.assertTrue(esito["mandato"])
        self.assertTrue(esito["risposta"].endswith("Riattivo gli avvisi?"), esito["risposta"])
        self.assertTrue(esito["silenzio"])
        esito = self.c.chiedi("sì")
        self.assertEqual(esito["risposta"], "Avvisi riattivati.")
        self.assertIsNone(self.c.silenzio())
        self.assertEqual(len(self.messaggi_a("ironworks")), 1)

    def test_no_resta_in_silenzio(self):
        self.aspetta("ironworks")
        self.c.chiedi("1 spiega")
        self.c.chiedi("B")
        self.assertIn("resto in silenzio", self.c.chiedi("no")["risposta"])
        self.assertTrue(self.c.silenzio())
        self.assertEqual(self.c.chiedi("riattiva gli avvisi")["risposta"], "Avvisi riattivati.")
        self.assertIsNone(self.c.silenzio())

    def test_sopravvive_al_riavvio(self):
        self.aspetta("ironworks")
        self.c.chiedi("1 spiega")
        self.assertTrue(modulo_cervello.Cervello().silenzio())

    def test_calendario_zitto_e_poi_riparte(self):
        adesso = time.time()
        evento = {"tipo": "calendario", "calendario_id": "x|1", "inizio": adesso + 600, "minuti": 10,
                  "ora": "15:00", "testo": "Riunione", "numero": 4}
        server._promemoria_calendario.clear()
        self.c.imposta_silenzio("una")
        server.giro_calendario_voce([evento], adesso)
        self.assertEqual(self.coda(), [])
        self.c.imposta_silenzio(None)
        server.giro_calendario_voce([evento], adesso)
        self.assertEqual(len(self.coda()), 1)
        server._promemoria_calendario.clear()

    def test_risposta_data_nel_terminale(self):
        self.c.imposta_silenzio("una")
        server.controlla_silenzio({"una"})
        server.controlla_silenzio(set())             # too early: the list can flicker
        self.assertEqual(self.coda(), [])
        modulo_cervello.imposta("silenzio", dict(self.c.silenzio(), dal=time.time() - 60))
        server.controlla_silenzio(set())
        server.controlla_silenzio(set())             # asked once
        self.assertEqual([m["testo"] for m in self.coda()], ["Riattivo gli avvisi?"])
        server.voce_cominciata(self.coda()[0]["numero"])   # the page has started to say it (#129)
        self.assertEqual(self.c.chiedi("sì")["risposta"], "Avvisi riattivati.")

    def test_materiale_di_una_domanda_strutturata(self):
        identificativo = self.chiedi(testo="Il cliente apre lunedì.")
        self.giro()
        testo = server.materiale_domanda(identificativo)
        for pezzo in ("Il cliente apre lunedì.", "Quale schema uso", "B) uno spazio per cliente", "consiglia: A", "la creazione degli spazi"):
            self.assertIn(pezzo, testo)

    def test_materiale_di_un_deploy_di_prova(self):                  # issue 131
        identificativo = self.chiedi(operazione="deploy-prova", ambiente="prova", condizioni=["test-ok"],
                                     opzioni={"A": "aspetta lunedì", "B": "pubblica adesso"}, raccomanda="B")
        self.giro()
        testo = server.materiale_domanda(identificativo)
        self.assertIn("A) autorizza questa volta: pubblica adesso", testo)   # the letters Ciro accepts
        self.assertIn("C) rimanda", testo)
        self.assertNotIn("aspetta lunedì", testo)
        self.assertNotIn("consiglia: B", testo)                              # here B means «always»
        self.c.chiedi("1 spiega")
        self.assertTrue(self.c.chiedi("A")["mandato"])
        self.assertEqual(domande.leggi(identificativo)["risposta"]["scelta"], "B")


class TestMessaggioDellaSessione(unittest.TestCase):
    def test_stampa_l_ultimo_messaggio_intero(self):
        radice = Path(tempfile.mkdtemp(prefix="ciro-spiega-"))
        (radice / "p").mkdir()
        righe = [{"type": "assistant", "message": {"content": [{"type": "text", "text": t}]}}
                 for t in ("vecchio", "Prima riga.\n\nA) una\nB) due")]
        (radice / "p" / "abcd-1234-ef.jsonl").write_text("\n".join(json.dumps(r) for r in righe) + "\n", encoding="utf-8")
        esito = subprocess.run([sys.executable, str(modulo_cervello.STATO_SCRIPT), "--projects-dir", str(radice),
                                "--messaggio", "abcd-1234-ef"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(esito.stdout.strip(), "Prima riga.\n\nA) una\nB) due")


if __name__ == "__main__":
    unittest.main()
