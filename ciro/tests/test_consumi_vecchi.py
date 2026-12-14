"""Old usage readings (issue #23): marked after 15 minutes. Since #98 the page does not show
usage and Ciro never talks about it.

Run from ciro/: python3 -m unittest tests.test_consumi_vecchi
"""

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

QUI = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(QUI))
_TEMP = tempfile.mkdtemp()
os.environ.setdefault("FACCIA_CONTESTO", os.path.join(_TEMP, "contesto.json"))

import server  # noqa: E402


def lettura(fonte, account, eta):
    return {"fonte": fonte, "account": account, "saldo": None, "nota": None,
            "voci": [{"nome": "5 ore", "percentuale": 40, "reset": ""}],
            "aggiornato": int(time.time()) - eta}


class TestConsumiVecchi(unittest.TestCase):
    def setUp(self):
        self.originali = (server.leggi_consumi, server.consumo_claude_code,
                          server.consumo_deepseek_api, server.NOMI_ACCOUNT, server._in_coda, server.registra)
        server.registra = lambda *a, **k: None   # never write to the real log
        server.NOMI_ACCOUNT = {}
        server.consumo_claude_code = lambda: None
        server.consumo_deepseek_api = lambda: None
        self.detti = []
        server._in_coda = self.detti.append

    def tearDown(self):
        (server.leggi_consumi, server.consumo_claude_code,
         server.consumo_deepseek_api, server.NOMI_ACCOUNT, server._in_coda, server.registra) = self.originali

    def metti(self, *letture):
        server.leggi_consumi = lambda: {l["fonte"] + "|" + l["account"]: l for l in letture}

    def test_vecchio_dopo_quindici_minuti(self):
        self.metti(lettura("claude.ai", "Ironworks", 14 * 60), lettura("opencode-go", "Contoso", 16 * 60))
        vecchi = {c["account"]: c["vecchio"] for c in server.consumi()}
        self.assertEqual(vecchi, {"Ironworks": False, "Contoso": True})

    def test_i_consumi_non_arrivano_al_pannello(self):
        """#98: no usage in the panel data, even with an old reading."""
        self.metti(lettura("claude.ai", "Ironworks", 20 * 60))
        originali = (server.modulo_cervello.leggi_sessioni, server.attese)
        server.modulo_cervello.leggi_sessioni = lambda: []
        server.attese = lambda sessioni=None: []
        try:
            self.assertNotIn("consumi", server.quadro())
        finally:
            server.modulo_cervello.leggi_sessioni, server.attese = originali
        self.assertEqual(self.detti, [])


if __name__ == "__main__":
    unittest.main()
