#!/usr/bin/env python3
"""Record your voice reading test phrases, for the voice test bench (#166).

Each phrase: press Enter, read it aloud as you would say it to Ciro, press Enter again.
The recordings and etichette.json go to ~/.config/faccia/collaudi/frasi (or --cartella),
ready for:  python3 strumenti/banco_voce.py --audio ~/.config/faccia/collaudi/frasi

Needs sox (`rec`). Nothing leaves the Mac.
"""

import argparse
import json
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

CARTELLA = Path.home() / ".config/faccia/collaudi/frasi"
FRASI = [
    "Ciro, come stanno le sessioni oggi?",
    "Di' a ironworks di aspettare la mia risposta prima di fare il merge.",
    "Domanda tre, rispondi B.",
    "Leggimi le domande che tengono fermo qualcuno.",
    "Spegni i monitor del Mac mini.",
    "Cosa mi sono perso nell'ultima ora?",
    "Ricordami alle cinque di chiamare il commercialista.",
    "Manda a ciro-ai il messaggio: procedi pure con la pull request.",
    "Annulla, non mandarlo.",
    "Quanto ho speso oggi con Claude e con DeepSeek?",
    "Sì, va bene, procedi.",
    "Spiegami meglio la domanda due.",
    "Metti in pausa il progetto atlas fino a domani.",
    "Chiudi la sessione di posta sessioni.",
    "Leggi la prossima domanda.",
]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cartella", default=str(CARTELLA))
    args = parser.parse_args(argv)
    rec = shutil.which("rec")
    if not rec:
        print("Manca sox: brew install sox")
        return 1
    cartella = Path(args.cartella)
    cartella.mkdir(parents=True, exist_ok=True)
    file_etichette = cartella / "etichette.json"
    etichette = json.loads(file_etichette.read_text(encoding="utf-8")) if file_etichette.is_file() else {}
    print("%d frasi. Per ognuna: Invio, leggila ad alta voce, Invio. Ctrl-C per smettere.\n" % len(FRASI))
    for numero, frase in enumerate(FRASI, 1):
        input("[%d/%d] «%s»  — Invio per registrare" % (numero, len(FRASI), frase))
        nome = "frase-%s-%02d.wav" % (time.strftime("%Y%m%d-%H%M%S"), numero)
        # registra alla frequenza del microfono (AirPods: 24 kHz) e converte a 16 kHz, come vuole whisper
        processo = subprocess.Popen([rec, "-q", "-V1", "-c", "1", "-b", "16", str(cartella / nome), "rate", "16k"])
        input("      registro... Invio per fermare")
        processo.send_signal(signal.SIGINT)
        processo.wait(timeout=10)
        etichette[nome] = frase
        file_etichette.write_text(json.dumps(etichette, ensure_ascii=False, indent=1), encoding="utf-8")
    print("\nFatto: %d registrazioni in %s" % (len(FRASI), cartella))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nFermato: le frasi già registrate restano salvate.")
        sys.exit(0)
