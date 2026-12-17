"""GitHub issues box on the panel (#142): grouped by project, URGENT first.

Run from ciro/: python3 -m unittest tests.test_issue_github
All names are fake; no network and no gh (the reader gets fake answers).
"""

import unittest

import issue_github


def issue(repo, numero, titolo, etichette=(), aggiornata="2026-12-01T10:00:00Z"):
    return {"repository": {"nameWithOwner": repo}, "number": numero, "title": titolo,
            "url": f"https://github.com/{repo}/issues/{numero}",
            "labels": [{"name": e} for e in etichette], "updatedAt": aggiornata}


GREZZE = [
    issue("acme/alpha", 1, "Old alpha", aggiornata="2026-11-01T10:00:00Z"),
    issue("acme/alpha", 2, "New alpha", aggiornata="2026-12-10T10:00:00Z"),
    issue("acme/beta", 7, "Beta fire", ["Urgent"]),
    issue("acme/gamma", 3, "Gamma one"),
    issue("acme/gamma", 4, "Gamma fire", ["URGENT", "bug"], aggiornata="2026-10-01T10:00:00Z"),
    issue("acme/gamma", 5, "Gamma two", aggiornata="2026-12-12T10:00:00Z"),
]


class TestOrdina(unittest.TestCase):
    def test_progetti_con_urgenti_prima(self):
        gruppi = issue_github.ordina(GREZZE)
        # gamma: 1 urgente e 3 issue; beta: 1 urgente e 1 issue; alpha: nessuna urgente
        self.assertEqual([g["nome"] for g in gruppi], ["gamma", "beta", "alpha"])
        self.assertEqual(gruppi[0]["repo"], "acme/gamma")
        self.assertEqual(gruppi[0]["urgenti"], 1)

    def test_dentro_il_progetto_urgenti_poi_recenti(self):
        gamma = issue_github.ordina(GREZZE)[0]
        self.assertEqual([i["numero"] for i in gamma["issue"]], [4, 5, 3])
        self.assertTrue(gamma["issue"][0]["urgente"])
        alpha = issue_github.ordina(GREZZE)[2]
        self.assertEqual([i["numero"] for i in alpha["issue"]], [2, 1])

    def test_etichetta_urgent_senza_maiuscole_fisse(self):
        self.assertTrue(issue_github.urgente({"labels": [{"name": " urgent "}]}))
        self.assertFalse(issue_github.urgente({"labels": [{"name": "urgent-later"}]}))
        self.assertFalse(issue_github.urgente({"labels": None}))

    def test_voci_rotte_scartate(self):
        self.assertEqual(issue_github.ordina([{"number": 1}, {"repository": {"nameWithOwner": "a/b"}}, None or {}]), [])


def pr(repo, numero, titolo, aggiornata="2026-12-01T10:00:00Z"):
    return dict(issue(repo, numero, titolo, aggiornata=aggiornata), tipo="pr")


class TestCosaTiAspetta(unittest.TestCase):
    """#148: anche le PR da approvare e le URGENT non assegnate."""

    def test_urgenti_poi_pr_poi_issue(self):
        gruppi = issue_github.ordina([
            issue("acme/alpha", 1, "Plain issue", aggiornata="2026-12-15T10:00:00Z"),
            pr("acme/alpha", 9, "Old PR", aggiornata="2026-11-01T10:00:00Z"),
            pr("acme/alpha", 8, "New PR", aggiornata="2026-12-10T10:00:00Z"),
            issue("acme/alpha", 3, "Fire", ["URGENT"], aggiornata="2026-10-01T10:00:00Z"),
        ])
        alpha = gruppi[0]
        self.assertEqual([(i["tipo"], i["numero"]) for i in alpha["issue"]],
                         [("issue", 3), ("pr", 8), ("pr", 9), ("issue", 1)])

    def test_trovata_da_due_ricerche_compare_una_volta(self):
        assegnata = issue("acme/beta", 4, "Fire", ["URGENT"])
        gruppi = issue_github.ordina([assegnata, dict(assegnata), pr("acme/beta", 5, "A PR"),
                                      pr("Acme/Beta", 5, "A PR")])
        self.assertEqual([i["numero"] for i in gruppi[0]["issue"]], [4, 5])
        self.assertEqual(gruppi[0]["urgenti"], 1)

    def test_senza_tipo_e_una_issue(self):
        self.assertEqual(issue_github.ordina([issue("acme/gamma", 1, "x")])[0]["issue"][0]["tipo"], "issue")


class TestAggiorna(unittest.TestCase):
    def setUp(self):
        with issue_github._lock:
            issue_github._stato.update(disponibile=False, aggiornato=0, progetti=[], totale=0, urgenti=0)

    def test_senza_gh_il_box_non_compare(self):
        self.assertFalse(issue_github.aggiorna(lettore=lambda: None))
        self.assertFalse(issue_github._stato["disponibile"])

    def test_lettura_buona_poi_guasto_tiene_i_dati(self):
        self.assertTrue(issue_github.aggiorna(lettore=lambda: GREZZE))
        self.assertEqual(issue_github._stato["totale"], 6)
        self.assertEqual(issue_github._stato["urgenti"], 2)
        self.assertFalse(issue_github.aggiorna(lettore=lambda: None))
        self.assertTrue(issue_github._stato["disponibile"])
        self.assertEqual(issue_github._stato["totale"], 6)

    def test_nessuna_issue(self):
        self.assertTrue(issue_github.aggiorna(lettore=lambda: []))
        self.assertTrue(issue_github._stato["disponibile"])
        self.assertEqual(issue_github._stato["progetti"], [])


if __name__ == "__main__":
    unittest.main()


class TestQuadroPerIlCervello(unittest.TestCase):
    """#170: the brain sees what waits on GitHub and the open issues of every repository."""

    def setUp(self):
        issue_github._stato.update(disponibile=False, aggiornato=0, progetti=[], totale=0,
                                   urgenti=0, aperte={})

    tearDown = setUp

    def test_senza_dati_lo_dice(self):
        self.assertIn("non disponibile", issue_github.quadro())
        self.assertIn("not available", issue_github.quadro(en=True))

    def test_voci_e_conteggi_di_tutti_i_repository(self):
        conteggi = {"acme/alpha": 12, "acme/beta": 3, "other-org/delta": 7}
        self.assertTrue(issue_github.aggiorna(lettore=lambda: GREZZE, contatore=lambda: conteggi))
        testo = issue_github.quadro()
        self.assertIn("- acme/beta#7 URGENT Beta fire", testo)
        self.assertIn("- acme/alpha#2 New alpha", testo)
        self.assertIn("22 in 3 repository", testo)
        # più issue aperte prima
        self.assertLess(testo.index("acme/alpha: 12"), testo.index("other-org/delta: 7"))
        self.assertLess(testo.index("other-org/delta: 7"), testo.index("acme/beta: 3"))

    def test_conteggio_guasto_tiene_quello_buono(self):
        issue_github.aggiorna(lettore=lambda: [], contatore=lambda: {"acme/alpha": 2})
        issue_github.aggiorna(lettore=lambda: [], contatore=lambda: None)
        self.assertEqual(issue_github._stato["aperte"], {"acme/alpha": 2})

    def test_elenco_lungo_tagliato(self):
        molte = [issue("acme/alpha", n, "Item %d" % n) for n in range(1, 41)]
        issue_github.aggiorna(lettore=lambda: molte, contatore=lambda: {})
        testo = issue_github.quadro()
        self.assertEqual(testo.count("\n- acme/alpha#"), issue_github.VOCI_NEL_QUADRO)
        self.assertIn("e altre 15", testo)

    def test_aggiorna_ora_usa_il_lettore(self):
        chiamate = []
        attivo, issue_github.ATTIVO = issue_github.ATTIVO, True   # anche con CIRO_ISSUE=0 nell'ambiente
        try:
            issue_github.aggiorna_ora(lettore=lambda: chiamate.append(1) or [], contatore=lambda: {})
        finally:
            issue_github.ATTIVO = attivo
        self.assertEqual(chiamate, [1])
        self.assertFalse(issue_github.vecchio())


class TestConteggio(unittest.TestCase):
    def test_conta_per_repository_di_tutti_i_proprietari(self):
        risposte = {"user": {"login": "me"}, "user/orgs": [{"login": "acme"}]}
        visti = []

        def finto(gh, argomenti):
            if argomenti[0] == "api":
                return risposte[argomenti[1]]
            visti.append(argomenti)
            return [{"repository": {"nameWithOwner": "acme/alpha"}},
                    {"repository": {"nameWithOwner": "acme/alpha"}},
                    {"repository": {"nameWithOwner": "me/beta"}}, {}]

        vero_gh, vero_json = issue_github.trova_gh, issue_github._gh_json
        issue_github.trova_gh, issue_github._gh_json = (lambda: "/bin/gh"), finto
        try:
            self.assertEqual(issue_github.conta_aperte(), {"acme/alpha": 2, "me/beta": 1})
        finally:
            issue_github.trova_gh, issue_github._gh_json = vero_gh, vero_json
        self.assertIn("--owner=me", visti[0])
        self.assertIn("--owner=acme", visti[0])
        self.assertIn("--state=open", visti[0])


class TestInCoda(unittest.TestCase):
    """#174: one click moves a whole project to the bottom of the box, and back."""

    def dati(self):
        return {"disponibile": True, "progetti": issue_github.ordina(GREZZE)}

    def test_progetto_in_fondo_gli_altri_restano_in_ordine(self):
        prima = [g["repo"] for g in self.dati()["progetti"]]
        dopo = issue_github.in_coda(self.dati(), ["ACME/beta"])["progetti"]
        self.assertEqual([g["repo"] for g in dopo], [r for r in prima if r != "acme/beta"] + ["acme/beta"])
        self.assertEqual([g["in_coda"] for g in dopo], [False] * (len(prima) - 1) + [True])

    def test_senza_scelte_niente_cambia(self):
        dati = self.dati()
        self.assertEqual([g["repo"] for g in issue_github.in_coda(dati, None)["progetti"]],
                         [g["repo"] for g in dati["progetti"]])
        self.assertNotIn("in_coda", dati["progetti"][0])   # i dati in memoria restano com'erano

    def test_cambia_coda(self):
        elenco = issue_github.cambia_coda([], "acme/beta", True)
        self.assertEqual(elenco, ["acme/beta"])
        elenco = issue_github.cambia_coda(elenco, "acme/alpha", True)
        self.assertEqual(elenco, ["acme/beta", "acme/alpha"])
        self.assertEqual(issue_github.cambia_coda(elenco, "ACME/BETA", False), ["acme/alpha"])
        self.assertEqual(issue_github.cambia_coda(["acme/alpha"], "acme/alpha", True), ["acme/alpha"])

    def test_repository_non_valido(self):
        for repo in ("", None, "solo-nome", "a/" + "x" * 300):
            with self.assertRaises(ValueError):
                issue_github.cambia_coda([], repo, True)
