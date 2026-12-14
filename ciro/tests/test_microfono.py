"""Issue #111: which microphone the page opens (ciro/microfono.js, run with node)."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

MODULO = Path(__file__).resolve().parent.parent / "microfono.js"

AIRPODS = {"kind": "audioinput", "deviceId": "a", "label": "AirPods Pro (Bluetooth)"}
USB = {"kind": "audioinput", "deviceId": "u", "label": "USB Speakerphone (1234:5678)"}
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
        self.assertEqual(self.scelto(predefinito(AIRPODS), USB, AIRPODS, TEAMS, CASSE), "a")
        self.assertEqual(self.scelto(predefinito(USB), AIRPODS, USB), "u")

    def test_mai_quello_finto_di_teams(self):
        self.assertEqual(self.scelto(predefinito(TEAMS), TEAMS, USB, CASSE), "u")

    def test_nessun_microfono_vero(self):
        self.assertIsNone(self.scelto(predefinito(TEAMS), TEAMS, CASSE))
        self.assertIsNone(self.scelto())


if __name__ == "__main__":
    unittest.main()
