"""Word error rate of the voice test bench (#166). Run from ciro/: python3 -m unittest tests.test_banco_voce"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "strumenti"))
import banco_voce  # noqa: E402


class TestParoleSbagliate(unittest.TestCase):
    def test_uguale_a_meno_di_maiuscole_e_punti(self):
        self.assertEqual(banco_voce.parole_sbagliate("Sì, va bene, procedi.", "si va bene procedi"), (0, 4))

    def test_sostituita_mancante_e_in_piu(self):
        self.assertEqual(banco_voce.parole_sbagliate("leggi la prossima domanda", "legge la prossima"), (2, 4))
        self.assertEqual(banco_voce.parole_sbagliate("annulla", "a nulla"), (2, 1))

    def test_niente_sentito(self):
        self.assertEqual(banco_voce.parole_sbagliate("A", ""), (1, 1))


if __name__ == "__main__":
    unittest.main()
