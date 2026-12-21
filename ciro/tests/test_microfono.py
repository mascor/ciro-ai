"""Issue #111: which microphone the page opens (ciro/microfono.js, run with node)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

MODULO = Path(__file__).resolve().parent.parent / "microfono.js"

AIRPODS = {"kind": "audioinput", "deviceId": "a", "label": "AirPods Pro (Bluetooth)"}
USB = {"kind": "audioinput", "deviceId": "u", "label": "USB Speakerphone (1234:5678)"}
WEBCAM = {"kind": "audioinput", "deviceId": "w", "label": "HD Pro Webcam C920 (046d:08e5)"}
TEAMS = {"kind": "audioinput", "deviceId": "t", "label": "Microsoft Teams Audio Device (Virtual)"}
CASSE = {"kind": "audiooutput", "deviceId": "c", "label": "Mac mini Speakers (Built-in)"}


def predefinito(ingresso):
    return {"kind": "audioinput", "deviceId": "default", "label": "Default - " + ingresso["label"]}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestScegliMicrofono(unittest.TestCase):
    def scelto(self, *ingressi):
        programma = ("const { scegliMicrofono } = require(process.argv[1]);"
                     "const s = scegliMicrofono(JSON.parse(process.argv[2]));"
                     "console.log(JSON.stringify(s && s.deviceId));")
        uscita = subprocess.run(["node", "-e", programma, str(MODULO), json.dumps(ingressi)],
                                capture_output=True, text=True, timeout=30, check=True)
        return json.loads(uscita.stdout)

    def test_segue_quello_scelto_dal_mac(self):
        self.assertEqual(self.scelto(predefinito(USB), AIRPODS, USB), "u")
        self.assertEqual(self.scelto(predefinito(WEBCAM), USB, WEBCAM), "w")

    def test_cuffia_bluetooth_solo_se_non_ce_altro(self):
        # #191: il microfono degli AirPods mette la cuffia in modo telefono
        self.assertEqual(self.scelto(predefinito(AIRPODS), USB, AIRPODS, TEAMS, CASSE), "u")
        self.assertEqual(self.scelto(predefinito(AIRPODS), AIRPODS, WEBCAM), "w")
        self.assertEqual(self.scelto(predefinito(AIRPODS), AIRPODS, TEAMS), "a")
        self.assertEqual(self.scelto(AIRPODS), "a")

    def test_mai_quello_finto_di_teams(self):
        self.assertEqual(self.scelto(predefinito(TEAMS), TEAMS, USB, CASSE), "u")

    def test_nessun_microfono_vero(self):
        self.assertIsNone(self.scelto(predefinito(TEAMS), TEAMS, CASSE))
        self.assertIsNone(self.scelto())


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestSogliaInterruzione(unittest.TestCase):
    """Issue #161: how loud you must speak to stop Ciro while he talks."""

    def soglia(self, ascolto, eco, livello_voce):
        programma = ("const { sogliaInterruzione } = require(process.argv[1]);"
                     "console.log(JSON.stringify(sogliaInterruzione(...JSON.parse(process.argv[2]))));")
        uscita = subprocess.run(["node", "-e", programma, str(MODULO), json.dumps([ascolto, eco, livello_voce])],
                                capture_output=True, text=True, timeout=30, check=True)
        return json.loads(uscita.stdout)

    def test_stanza_silenziosa_basta_la_voce_normale(self):
        # log of 16/12: echo 0.002, the user's voice reached 0.018 and did not stop Ciro (floor 0.03)
        soglia = self.soglia(0.011, 0.002, 0.2)
        self.assertAlmostEqual(soglia, 0.0165, places=4)
        self.assertLess(soglia, 0.018)

    def test_senza_calibrazione_vale_la_soglia_predefinita(self):
        self.assertAlmostEqual(self.soglia(None, 0, 0), 0.0165, places=4)

    def test_stanza_rumorosa_la_soglia_sale(self):
        # background noise 0.01 raises the listening threshold to 0.03
        self.assertAlmostEqual(self.soglia(0.03, 0.002, 0.2), 0.045, places=4)

    def test_eco_forte_la_soglia_sale(self):
        # speakers loud and close: Ciro's own voice comes back at 0.3 x 0.25 = 0.075
        soglia = self.soglia(0.011, 0.3, 0.25)
        self.assertAlmostEqual(soglia, 0.135, places=4)
        self.assertGreater(soglia, 0.3 * 0.25)
