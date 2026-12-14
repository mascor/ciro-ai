"""Right-hand column: one card per open Claude Code session. Run from faccia/: python3 -m unittest tests.test_pannello_sessioni"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.test_consumi import server


def sessione(**campi):
    base = {"progetto": "atlas", "nome": "atlas-1e", "stato": "ferma", "aspetta_utente": False,
            "da_secondi": 60, "domanda": "", "anteprima": "", "attesa": ""}
    base.update(campi)
    return base


class TestPannelloSessioni(unittest.TestCase):
    def test_ordine_e_stati(self):
        schede = server.schede_sessioni([
            sessione(progetto="zeta", stato="ferma"),
            sessione(progetto="beta", stato="al lavoro"),
            sessione(progetto="alfa", aspetta_utente=True, domanda="Procedo? (S/N)"),
        ])
        self.assertEqual([(s["progetto"], s["stato"]) for s in schede],
                         [("alfa", "aspetta te"), ("beta", "al lavoro"), ("zeta", "ferma")])

    def test_sintesi_domanda_se_aspetta_te(self):
        scheda = server.schede_sessioni([sessione(aspetta_utente=True, domanda="Procedo col deploy? (S/N)",
                                                  anteprima="[Claude · Opus 5.5] Ho finito i test.")])[0]
        self.assertEqual(scheda["sintesi"], "Procedo col deploy? (S/N)")

    def test_sintesi_ultima_frase_senza_modello_in_testa(self):
        scheda = server.schede_sessioni([sessione(
            anteprima="[Claude · Opus 5.5] La scena è caricata sul pod (968 MB). Ora parte il render.")])[0]
        self.assertEqual(scheda["sintesi"], "La scena è caricata sul pod (968 MB). Ora parte il render.")

    def test_sintesi_da_chi_aspetta_quando_manca_la_frase(self):
        scheda = server.schede_sessioni([sessione(
            anteprima="[Claude · Opus 5.5]",
            attesa="Alice, che deve rispondere alle domande sulle luci "
                   "(messaggio: /Users/x/ATLAS-PER-Alice.txt) · sessione hardware, che deve leggere")])[0]
        self.assertEqual(scheda["sintesi"], "Aspetta Alice, che deve rispondere alle domande sulle luci")

    def test_sintesi_accorciata_su_una_riga(self):
        scheda = server.schede_sessioni([sessione(anteprima="**Fatto**\n" + "parola " * 60)])[0]
        self.assertNotIn("\n", scheda["sintesi"])
        self.assertNotIn("*", scheda["sintesi"])
        self.assertLessEqual(len(scheda["sintesi"]), 141)
        self.assertTrue(scheda["sintesi"].endswith("…"))

    def test_proprietario_e_repo_dall_indirizzo(self):
        casi = {
            "https://github.com/ironworks-corp/agent-platform.git": ("ironworks-corp", "agent-platform"),
            "git@github.com:example/atlas-docs.git": ("example", "atlas-docs"),
            "https://github.com/contoso-org/atlas-hardware": ("contoso-org", "atlas-hardware"),
            "ssh://git@github.com/Example/Repo.git/": ("Example", "Repo"),
            "": None, "non un indirizzo": None,
        }
        for url, atteso in casi.items():
            self.assertEqual(server.proprietario_repo(url), atteso, url)

    def test_titolo_proprietario_repo_e_ordine(self):
        repo = {"/a": ("ironworks-corp", "ironworks-mcp"), "/b": ("nordic", "atlas-docs"),
                "/c": ("ironworks-corp", "agent-platform"), "/d": None}
        schede = server.schede_sessioni([
            sessione(progetto="atlas", cwd="/b"),
            sessione(progetto="mcp", cwd="/a"),
            sessione(progetto="tools", cwd="/d"),
            sessione(progetto="hermes", cwd="/c"),
        ], repo_di=repo.get)
        self.assertEqual([s["titolo"] for s in schede],
                         ["ironworks-corp/agent-platform", "ironworks-corp/ironworks-mcp",
                          "nordic/atlas-docs", "tools"])
        self.assertEqual([s["proprietario"] for s in schede], ["ironworks-corp", "ironworks-corp", "nordic", ""])
        self.assertEqual(schede[0]["repo"], "agent-platform")

    def test_campi_per_la_pagina(self):
        scheda = server.schede_sessioni([sessione(da_secondi=125)])[0]
        self.assertEqual(scheda["secondi"], 125)
        self.assertEqual(scheda["nome"], "atlas-1e")
        self.assertEqual(server.schede_sessioni(None), [])


REPO = {"/site": ("acme", "site"), "/api": ("Acme", "api"), "/docs": ("me", "docs"),
        "/tool": ("nordic", "tool"), "/senza": None}


class TestGruppi(unittest.TestCase):
    """Issue #100: sessions grouped by owner, with the user's own groups."""

    def setUp(self):
        cartella = tempfile.TemporaryDirectory()
        self.addCleanup(cartella.cleanup)
        self.file = Path(cartella.name) / "faccia" / "gruppi-sessioni.json"
        sostituto = mock.patch.object(server, "FILE_GRUPPI", self.file)
        sostituto.start()
        self.addCleanup(sostituto.stop)

    def schede(self, stati=None):
        stati = stati or {}
        return server.schede_sessioni(
            [sessione(progetto=c.strip("/"), cwd=c, stato=stati.get(c, "ferma"), aspetta_utente=stati.get(c) == "te")
             for c in REPO], repo_di=REPO.get)

    def gruppi(self, **altro):
        return [(s["gruppo"], s["progetto"]) for s in self.schede(**altro)]

    def test_automatici_per_proprietario_e_altre_in_fondo(self):
        self.assertEqual(self.gruppi(), [("acme", "api"), ("acme", "site"), ("me", "docs"),
                                         ("nordic", "tool"), ("", "senza")])

    def test_nomi_e_ordine_dal_file(self):
        self.file.parent.mkdir()
        self.file.write_text(json.dumps({"nomi": {"nordic": "Nordic Ltd", "ACME": "Acme Inc", "me": ""}}))
        self.assertEqual(self.gruppi(), [("Nordic Ltd", "tool"), ("Acme Inc", "api"), ("Acme Inc", "site"),
                                         ("", "docs"), ("", "senza")])

    def test_l_ordine_dei_gruppi_non_dipende_dallo_stato(self):
        self.assertEqual(self.gruppi(stati={"/senza": "te", "/site": "al lavoro"}),
                         [("acme", "site"), ("acme", "api"), ("me", "docs"), ("nordic", "tool"), ("", "senza")])

    def test_sposta_e_torna_automatico(self):
        server.imposta_gruppo("me/docs", "  Nordic ")   # same group, other case and spaces
        scheda = next(s for s in self.schede() if s["progetto"] == "docs")
        self.assertEqual((scheda["gruppo"].lower(), scheda["gruppo_scelto"], scheda["gruppo_automatico"]),
                         ("nordic", True, "me"))
        self.assertEqual(len({s["gruppo"] for s in self.schede()}), 3)
        server.imposta_gruppo("me/docs", "")            # «Altre»
        self.assertIn(("", "docs"), self.gruppi())
        server.imposta_gruppo("me/docs", None)
        self.assertIn(("me", "docs"), self.gruppi())

    def test_la_scelta_conserva_i_nomi(self):
        self.file.parent.mkdir()
        self.file.write_text(json.dumps({"nomi": {"acme": "Acme Inc"}}))
        server.imposta_gruppo("senza", "x" * 50)
        dati = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(dati, {"nomi": {"acme": "Acme Inc"}, "progetti": {"senza": "x" * 30}})

    def test_file_rovinato_gruppi_automatici_e_mai_sovrascritto(self):
        self.file.parent.mkdir()
        for rovinato in ("{non json", "[]", '{"nomi": 3}'):
            self.file.write_text(rovinato)
            self.assertIn(("acme", "site"), self.gruppi())
            with self.assertRaises(ValueError):
                server.imposta_gruppo("acme/site", "Sito")
            self.assertEqual(self.file.read_text(), rovinato)

    def test_progetto_mancante(self):
        with self.assertRaises(ValueError):
            server.imposta_gruppo(" ", "Sito")
        self.assertFalse(self.file.exists())


class TestGruppiDelleAttese(unittest.TestCase):
    """Issue #104: the cards of «Waiting for you» use the groups of the sessions."""

    def setUp(self):
        sostituto = mock.patch.object(server, "_gruppo_noto", {})
        sostituto.start()
        self.addCleanup(sostituto.stop)

    def completa(self, voci, schede=()):
        return server.completa_attese(voci, schede)

    def test_stesso_gruppo_della_sessione(self):
        schede = [{"progetto": "site", "gruppo": "Acme"}, {"progetto": "notes", "gruppo": ""}]
        voci = self.completa([{"tipo": "domanda", "progetto": "site", "testo": "Ok?"},
                              {"tipo": "decisione", "progetto": "notes", "testo": "Ok?"},
                              {"tipo": "posta", "progetto": "mai-visto", "testo": "Ok?"}], schede)
        self.assertEqual([v["gruppo"] for v in voci], ["Acme", "", ""])

    def test_sessione_chiusa_resta_nel_suo_gruppo(self):
        self.completa([], [{"progetto": "site", "gruppo": "Acme"}])
        self.assertEqual(self.completa([{"tipo": "decisione", "progetto": "site", "testo": "Ok?"}])[0]["gruppo"], "Acme")

    def test_testo_breve_senza_link_e_testo_intero_invariato(self):
        intero = "L'utente, che deve approvare la PR #5 (https://example.com/pull/5) e provare il sito (messaggio: /tmp/a.md)"
        voce = self.completa([{"tipo": "domanda", "progetto": "site", "testo": intero}])[0]
        self.assertEqual(voce["testo_breve"], "Approvare la PR #5 e provare il sito")
        self.assertEqual(voce["testo"], intero)

    def test_testo_solo_link_resta_visibile(self):
        voce = self.completa([{"tipo": "domanda", "progetto": "site", "testo": "https://example.com/5"}])[0]
        self.assertEqual(voce["testo_breve"], "https://example.com/5")

    def test_chat_e_calendario_invariati(self):
        voci = [{"tipo": "chat", "testo": "Ciao"}, {"tipo": "calendario", "testo": "Riunione"}]
        self.assertEqual(self.completa([dict(v) for v in voci]), voci)


class TestDialogo(unittest.TestCase):
    """Issue #107: the last messages next to Ciro."""

    def dialogo(self, *storico, **altro):
        return [(r["chi"], r["testo"]) for r in server.dialogo_recente(list(storico), **altro)]

    def test_scambi_senza_annunci(self):
        self.assertEqual(self.dialogo(("faccia", "Domanda uno"), ("io", "Dimmi chi sta lavorando adesso"), ("faccia", "Due."),
                                      ("faccia", "Domanda due"), ("faccia", "Domanda tre")),
                         [("io", "Dimmi chi sta lavorando adesso"), ("lui", "Due.")])

    def test_risposta_breve_con_la_sua_domanda(self):
        self.assertEqual(self.dialogo(("faccia", "Domanda uno"), ("faccia", "Domanda due"), ("io", "due, sì"), ("faccia", "Mandato.")),
                         [("lui", "Domanda due"), ("io", "due, sì"), ("lui", "Mandato.")])

    def test_solo_gli_ultimi(self):
        storico = [v for i in range(9) for v in (("io", "domanda numero %d per te oggi" % i), ("faccia", "r%d" % i))]
        self.assertEqual([t for _, t in self.dialogo(*storico, massimo=2)], ["domanda numero 8 per te oggi", "r8"])
        self.assertEqual(self.dialogo(), [])


if __name__ == "__main__":
    unittest.main()
