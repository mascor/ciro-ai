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
