"""Ciro answers about GitHub by himself (#170): the brain prompt has a GitHub section,
and a request to check GitHub reads it again before the answer.

Run from ciro/: python3 -m unittest tests.test_github_nel_cervello
No network and no gh: the GitHub reads are fake.
"""

import time

import issue_github
from tests.test_coordinamento_ciro import BaseCiro, modulo_cervello, server


class TestGithubNelCervello(BaseCiro):
    def setUp(self):
        super().setUp()
        self.originali_gh = (issue_github._filo, issue_github.aggiorna_ora)
        self.letture = []
        issue_github._filo = object()   # come se il pannello avesse avviato il giro
        issue_github.aggiorna_ora = lambda: self.letture.append(1) or True
        issue_github._stato.update(disponibile=True, aggiornato=int(time.time()), urgenti=1, totale=1,
                                   progetti=[{"nome": "alpha", "repo": "acme/alpha", "urgenti": 1,
                                              "issue": [{"numero": 4, "titolo": "Fire", "url": "",
                                                         "urgente": True, "tipo": "issue",
                                                         "aggiornata": ""}]}],
                                   aperte={"acme/alpha": 9, "acme/beta": 2})
        self.c = server._cervello

    def tearDown(self):
        issue_github._filo, issue_github.aggiorna_ora = self.originali_gh
        issue_github._stato.update(disponibile=False, aggiornato=0, progetti=[], totale=0,
                                   urgenti=0, aperte={})
        super().tearDown()

    def test_il_prompt_contiene_github(self):
        prompt = self.c._prompt("come va?")
        self.assertIn("GitHub:", prompt)
        self.assertIn("- acme/alpha#4 URGENT Fire", prompt)
        self.assertIn("11 in 2 repository", prompt)
        self.assertIn("senza proporre di chiederlo a una sessione", prompt)

    def test_ricontrolla_rilegge_github(self):
        self.c._prompt("ricontrolla le issue assegnate a me su github")
        self.assertEqual(self.letture, [1])

    def test_domanda_su_github_con_dati_freschi_non_rilegge(self):
        self.c._prompt("quante issue ho su github?")
        self.assertEqual(self.letture, [])

    def test_dati_vecchi_si_rileggono(self):
        issue_github._stato["aggiornato"] = int(time.time()) - 3 * issue_github.OGNI
        self.c._prompt("quante issue ho?")
        self.assertEqual(self.letture, [1])

    def test_altre_domande_non_toccano_github(self):
        self.c._prompt("controlla le sessioni")
        self.assertEqual(self.letture, [])

    def test_senza_giro_avviato_non_legge(self):
        issue_github._filo = None
        self.c._prompt("ricontrolla le issue su github")
        self.assertEqual(self.letture, [])

    def test_in_inglese(self):
        modulo_cervello.imposta("lingua", "en")
        try:
            prompt = self.c._prompt("check my GitHub issues")
        finally:
            modulo_cervello.imposta("lingua", "it")
        self.assertIn("without offering to ask a session", prompt)
        self.assertIn("11 in 2 repositories", prompt)
        self.assertEqual(self.letture, [1])
