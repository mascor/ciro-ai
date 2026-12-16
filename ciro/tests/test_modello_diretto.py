"""Direct DeepSeek call with fallback to OpenCode. Run from ciro/: python3 -m unittest tests.test_modello_diretto

No network: urllib and the Keychain are replaced by fakes.
"""

import io
import json
import os
import unittest
import urllib.error
from unittest import mock

from tests.test_consumi import server  # noqa: F401  (sets FACCIA_CONTESTO before import)
import cervello


DEEPSEEK = "https://api.deepseek.com/chat/completions"


class Risposta(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *argomenti):
        return False


class TestModelloDiretto(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "chiave-finta-123",
                                                "CIRO_DEEPSEEK_DIRETTO": "1"})
        self.env.start()
        cervello._chiave_cache.update({"valore": None, "letta": 0})
        self.chiamate_opencode = []
        self.esegui_prima = cervello._esegui

        def finto_esegui(comando, timeout):
            self.chiamate_opencode.append(comando)
            return "da opencode", "", 0
        cervello._esegui = finto_esegui

    def tearDown(self):
        cervello._esegui = self.esegui_prima
        self.env.stop()

    def test_usa_deepseek_diretto(self):
        richieste = []

        def finto_urlopen(richiesta, timeout):
            richieste.append(richiesta)
            corpo = {"choices": [{"message": {"content": "Ciao dal diretto"}}]}
            return Risposta(json.dumps(corpo).encode())
        with mock.patch("urllib.request.urlopen", finto_urlopen):
            uscita, errore, codice = cervello.chiedi_modello("domanda", 30)
        self.assertEqual((uscita, codice), ("Ciao dal diretto", 0))
        self.assertEqual(self.chiamate_opencode, [])
        self.assertEqual(richieste[0].get_header("Authorization"), "Bearer chiave-finta-123")
        self.assertEqual(json.loads(richieste[0].data)["messages"][0]["content"], "domanda")

    def test_errore_torna_a_opencode_senza_chiave_nel_registro(self):
        registrate = []
        with mock.patch("urllib.request.urlopen", side_effect=OSError("rete giu chiave-finta-123")), \
                mock.patch.object(cervello, "registra", registrate.append):
            uscita, _, codice = cervello.chiedi_modello("domanda", 30)
        self.assertEqual((uscita, codice), ("da opencode", 0))
        self.assertEqual(len(self.chiamate_opencode), 1)
        self.assertNotIn("chiave-finta-123", json.dumps(registrate))

    def test_senza_chiave_usa_opencode(self):
        os.environ.pop("DEEPSEEK_API_KEY")
        with mock.patch("subprocess.run") as finto_run, mock.patch("urllib.request.urlopen") as rete:
            finto_run.return_value = mock.Mock(returncode=44, stdout="")
            uscita, _, _ = cervello.chiedi_modello("domanda", 30)
        self.assertEqual(uscita, "da opencode")
        rete.assert_not_called()

    def test_spento_con_variabile(self):
        os.environ["CIRO_DEEPSEEK_DIRETTO"] = "0"
        with mock.patch("urllib.request.urlopen") as rete:
            cervello.chiedi_modello("domanda", 30)
        rete.assert_not_called()
        self.assertEqual(len(self.chiamate_opencode), 1)

    def risposte(self, *contenuti):
        """A fake DeepSeek answering in turn; a dict is (content, finish_reason), an int an HTTP error."""
        richieste = []
        coda = list(contenuti)

        def finto_urlopen(richiesta, timeout):
            richieste.append(json.loads(richiesta.data))
            contenuto, motivo = coda.pop(0)
            if isinstance(contenuto, int):
                raise urllib.error.HTTPError(DEEPSEEK, contenuto, "errore", {}, None)
            corpo = {"choices": [{"message": {"content": contenuto}, "finish_reason": motivo}]}
            return Risposta(json.dumps(corpo).encode())
        return richieste, finto_urlopen

    def test_senza_ragionamento(self):                                # issue 163
        richieste, finto = self.risposte(("Ciao", "stop"))
        with mock.patch("urllib.request.urlopen", finto):
            self.assertEqual(cervello.chiedi_modello("domanda", 30)[0], "Ciao")
        self.assertEqual(richieste[0]["thinking"], {"type": "disabled"})

    def test_risposta_vuota_riprova_con_piu_spazio(self):              # issue 163
        richieste, finto = self.risposte(("", "length"), ("Eccomi", "stop"))
        with mock.patch("urllib.request.urlopen", finto), mock.patch.object(cervello, "registra"):
            uscita, _, codice = cervello.chiedi_modello("domanda", 30, 800)
        self.assertEqual((uscita, codice), ("Eccomi", 0))
        self.assertEqual([r["max_tokens"] for r in richieste], [800, 1600])
        self.assertEqual(self.chiamate_opencode, [])

    def test_due_risposte_vuote_non_dicono_che_manca_il_modello(self):  # issue 163
        _, finto = self.risposte(("", "length"), ("", "length"))
        cervello._esegui = lambda comando, timeout: ("", "Error: Model unavailable: deepseek", 1)
        with mock.patch("urllib.request.urlopen", finto), mock.patch.object(cervello, "registra"):
            esito = cervello.chiedi_modello("domanda", 30)
        self.assertEqual(esito, ("", cervello.MODELLO_MUTO, 1))
        c = cervello.Cervello()
        with mock.patch.object(cervello, "chiedi_modello", return_value=esito):
            risposta = c._rispondi("raccontami una barzelletta sui gatti")["risposta"]
        self.assertNotIn("/connect", risposta)
        self.assertIn("DeepSeek", risposta)

    def test_modello_che_non_conosce_thinking(self):                   # issue 163
        richieste, finto = self.risposte((400, None), ("Ciao", "stop"))
        with mock.patch("urllib.request.urlopen", finto), mock.patch.object(cervello, "registra"):
            self.assertEqual(cervello.chiedi_modello("domanda", 30)[0], "Ciao")
        self.assertIn("thinking", richieste[0])
        self.assertNotIn("thinking", richieste[1])

    def test_ragionamento_riacceso_con_variabile(self):                # issue 163
        os.environ["CIRO_DEEPSEEK_RAGIONA"] = "1"
        richieste, finto = self.risposte(("Ciao", "stop"))
        with mock.patch("urllib.request.urlopen", finto):
            cervello.chiedi_modello("domanda", 30)
        self.assertNotIn("thinking", richieste[0])


if __name__ == "__main__":
    unittest.main()
