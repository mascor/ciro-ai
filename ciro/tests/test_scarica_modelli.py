"""#15: the model download script, with fake models (nothing is downloaded from the internet).
Run from ciro/: python3 -m unittest tests.test_scarica_modelli"""

import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "scarica_modelli", Path(__file__).resolve().parent.parent / "strumenti" / "scarica_modelli.py")
scarica_modelli = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(scarica_modelli)

CONTENUTO = {"https://finto/a.bin": b"modello a", "https://finto/b.bin": b"modello b"}
MODELLI = [("whisper-cpp", "a.bin", "https://finto/a.bin", hashlib.sha256(b"modello a").hexdigest()),
           ("kokoro", "b.bin", "https://finto/b.bin", hashlib.sha256(b"modello b").hexdigest())]


class TestScaricaModelli(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp())
        self.scaricati, self.righe = [], []

    def finto_scarica(self, url, destinazione):
        self.scaricati.append(url)
        Path(destinazione).write_bytes(self.contenuto.get(url, b""))

    def prepara(self, solo_controllo=False, contenuto=CONTENUTO):
        self.contenuto = contenuto
        return scarica_modelli.prepara(MODELLI, self.base, solo_controllo=solo_controllo,
                                       scrivi=self.righe.append, scaricatore=self.finto_scarica)

    def test_scarica_e_poi_salta(self):
        self.assertTrue(self.prepara())
        self.assertEqual((self.base / "whisper-cpp/a.bin").read_bytes(), b"modello a")
        self.assertEqual((self.base / "kokoro/b.bin").read_bytes(), b"modello b")
        self.assertEqual(len(self.scaricati), 2)
        self.assertTrue(self.prepara())              # second run: nothing downloaded
        self.assertEqual(len(self.scaricati), 2)

    def test_solo_controllo(self):
        self.assertFalse(self.prepara(solo_controllo=True))
        self.assertEqual(self.scaricati, [])
        self.assertIn("MISSING  whisper-cpp/a.bin", self.righe)
        self.assertFalse((self.base / "whisper-cpp").exists())

    def test_rovinato_si_riscarica(self):
        (self.base / "whisper-cpp").mkdir(parents=True)
        (self.base / "whisper-cpp/a.bin").write_bytes(b"troncato")
        self.assertFalse(self.prepara(solo_controllo=True))
        self.assertIn("DAMAGED  whisper-cpp/a.bin", self.righe)
        self.assertTrue(self.prepara())
        self.assertEqual((self.base / "whisper-cpp/a.bin").read_bytes(), b"modello a")

    def test_checksum_sbagliato_non_lascia_file(self):
        sbagliato = dict(CONTENUTO, **{"https://finto/a.bin": b"altro"})
        self.assertFalse(self.prepara(contenuto=sbagliato))
        self.assertFalse((self.base / "whisper-cpp/a.bin").exists())
        self.assertFalse((self.base / "whisper-cpp/a.bin.part").exists())
        self.assertTrue(any(r.startswith("FAILED   whisper-cpp/a.bin: wrong checksum") for r in self.righe))
        self.assertEqual((self.base / "kokoro/b.bin").read_bytes(), b"modello b")   # the others go on

    def test_errore_di_rete(self):
        def rete_giu(url, destinazione):
            raise OSError("network down")
        self.assertFalse(scarica_modelli.prepara(MODELLI, self.base, scrivi=self.righe.append,
                                                 scaricatore=rete_giu))
        self.assertTrue(any("network down" in r for r in self.righe))
        self.assertEqual(list(self.base.rglob("*.part")), [])

    def test_elenco_dei_modelli_veri(self):
        nomi = [m[1] for m in scarica_modelli.MODELLI]
        self.assertEqual(nomi, ["ggml-large-v3-turbo-q5_0.bin", "ggml-silero-v5.1.2.bin", "ggml-base-q5_1.bin",
                                "kokoro-v1.0.onnx", "voices-v1.0.bin"])
        for _, _, url, atteso in scarica_modelli.MODELLI + [scarica_modelli.PICCOLO]:
            self.assertTrue(url.startswith("https://"), url)
            self.assertEqual(len(atteso), 64)


if __name__ == "__main__":
    unittest.main()
