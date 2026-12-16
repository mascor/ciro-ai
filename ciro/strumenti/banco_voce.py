#!/usr/bin/env python3
"""Voice test bench: how well and how fast each whisper setting understands YOUR voice.

Uses the phrases recorded during «Ciro, calibrati» (~/.config/faccia/collaudi/audio,
labels in etichette.json) and compares whisper models and options.

    python3 strumenti/banco_voce.py                      # all models found
    python3 strumenti/banco_voce.py --modelli small      # only some
    python3 strumenti/banco_voce.py --modelli apple base large-v3-turbo --audio <folder>

"apple" is the macOS 26 speech recognition (SpeechAnalyzer), through ciro/macos/ascolta
(built from ascolta.swift, #166). Besides the phrases understood, the bench prints the
word error rate (WER): wrong, missing and extra words over the words expected.

A phrase counts as understood when it matches the expected one, or when a single
letter is heard as one of its known aliases ("Ah" for A), like Ciro does.
"""

import argparse
import json
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import piattaforma  # noqa: E402

AUDIO = Path.home() / ".config/faccia/collaudi/audio"
MODELLI = Path.home() / ".local/share/whisper-cpp"
VAD = MODELLI / "ggml-silero-v5.1.2.bin"
WHISPER = piattaforma.programma("whisper-cli")
ASCOLTA = Path(__file__).resolve().parent.parent / "macos" / "ascolta"   # #166
CANDIDATI = {
    "apple": None,
    "large-v3-turbo": "ggml-large-v3-turbo-q5_0.bin",
    "medium": "ggml-medium-q5_0.bin",
    "small": "ggml-small-q5_1.bin",
    "base": "ggml-base-q5_1.bin",
}


def corrisponde(attesa, sentita, alias):
    from collaudo import normalizza
    a, s = normalizza(attesa), normalizza(sentita)
    if a == s:
        return True
    return len(a) == 1 and (alias.get(s) == a or (len(s) <= 3 and " " not in s and s.startswith(a)))


def parole_sbagliate(attesa, sentita):
    """(errori, parole attese): sostituite, mancanti e in piu', parola per parola."""
    from collaudo import normalizza
    a, s = normalizza(attesa).split(), normalizza(sentita).split()
    riga = list(range(len(s) + 1))
    for i, parola in enumerate(a, 1):
        nuova = [i]
        for j, sentita_j in enumerate(s, 1):
            nuova.append(min(riga[j] + 1, nuova[j - 1] + 1, riga[j - 1] + (parola != sentita_j)))
        riga = nuova
    return riga[-1], len(a)


def trascrivi_apple(files, lingua="it-IT"):
    """{file: (secondi, testo)} con il riconoscimento di macOS, un solo processo per tutti."""
    esito = subprocess.run([str(ASCOLTA), "--lingua", lingua, *map(str, files)],
                           capture_output=True, text=True, timeout=600)
    if esito.returncode != 0:
        raise RuntimeError("ascolta: " + esito.stderr.strip()[-300:])
    risultati = {}
    for riga in esito.stdout.splitlines():
        dato = json.loads(riga)
        risultati[dato["file"]] = (dato["secondi"], " ".join(dato["testo"].split()))
    return risultati


def trascrivi(modello, file):
    comando = [WHISPER, "-m", str(modello), "-l", "it", "-nt", "-np", "-f", str(file)]
    if VAD.is_file():
        comando[5:5] = ["--vad", "-vm", str(VAD), "-vspd", "80", "-vp", "200"]
    inizio = time.time()
    esito = subprocess.run(comando, capture_output=True, text=True, timeout=120)
    return time.time() - inizio, " ".join(esito.stdout.split())


def banco_ciro():
    """The same transcription Ciro uses (server.trascrivi), on every recording."""
    import os
    import tempfile
    os.environ.setdefault("FACCIA_CONTESTO", str(Path(tempfile.mkdtemp()) / "contesto.json"))
    import cervello
    import server
    alias = dict(cervello.LETTERE_SENTITE)
    alias.update(cervello.leggi_impostazioni().get("alias_lettere") or {})
    etichette = json.loads((AUDIO / "etichette.json").read_text(encoding="utf-8"))
    tempi, giuste = [], 0
    for file, attesa in sorted(etichette.items()):
        inizio = time.time()
        sentita = server.trascrivi((AUDIO / file).read_bytes())
        tempi.append(time.time() - inizio)
        ok = corrisponde(attesa, sentita, alias)
        giuste += ok
        print("    %-3s %-16s -> %-20r %.2f s" % ("OK" if ok else "NO", attesa, sentita, tempi[-1]))
    print("CIRO %d/%d capite, %.2f s a frase (mediana)" % (giuste, len(tempi), statistics.median(tempi)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--modelli", nargs="*", default=list(CANDIDATI))
    parser.add_argument("--audio", help="folder with the recordings and etichette.json "
                                        "(default: the calibration phrases)")
    parser.add_argument("--ciro", action="store_true",
                        help="only the real chain of Ciro (short audio: base, long: turbo)")
    args = parser.parse_args(argv)
    if args.ciro:
        return banco_ciro()
    import cervello
    alias = dict(cervello.LETTERE_SENTITE)
    alias.update(cervello.leggi_impostazioni().get("alias_lettere") or {})
    audio = Path(args.audio) if args.audio else AUDIO
    etichette = json.loads((audio / "etichette.json").read_text(encoding="utf-8"))
    presenti = [(audio / file, attesa) for file, attesa in sorted(etichette.items()) if (audio / file).is_file()]
    righe = []
    for nome in args.modelli:
        if nome == "apple":
            if platform.system() != "Darwin" or not ASCOLTA.is_file():
                print("%-15s manca %s (swiftc -O -parse-as-library ascolta.swift -o ascolta)" % (nome, ASCOLTA))
                continue
            apple = trascrivi_apple([file for file, _ in presenti])
            sentite = [apple.get(str(file), (0.0, "")) for file, _ in presenti]
        else:
            modello = MODELLI / CANDIDATI[nome]
            if not modello.is_file():
                print("%-15s manca %s" % (nome, modello.name))
                continue
            sentite = [trascrivi(modello, file) for file, _ in presenti]
        tempi, giuste, errori, parole, dettagli = [], 0, 0, 0, []
        for (file, attesa), (secondi, sentita) in zip(presenti, sentite):
            ok = corrisponde(attesa, sentita, alias)
            sbagliate, attese = parole_sbagliate(attesa, sentita)
            tempi.append(secondi)
            giuste += ok
            errori += sbagliate
            parole += attese
            dettagli.append("    %-3s %-30s -> %r (%.2f s)" % ("OK" if ok else "NO", attesa[:30], sentita, secondi))
        wer = 100.0 * errori / parole if parole else 0.0
        righe.append((nome, giuste, len(tempi), wer, statistics.median(tempi) if tempi else 0))
        print("%-15s %2d/%d capite, WER %.1f%%, %.2f s a frase (mediana)" % righe[-1])
        print("\n".join(dettagli), flush=True)
    print("\nRIEPILOGO")
    for nome, giuste, totale, wer, mediana in righe:
        print("  %-15s %2d/%d  WER %5.1f%%  %.2f s" % (nome, giuste, totale, wer, mediana))
    return 0


if __name__ == "__main__":
    sys.exit(main())
