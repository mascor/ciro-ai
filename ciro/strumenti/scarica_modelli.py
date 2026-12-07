#!/usr/bin/env python3
"""Downloads the speech and voice models Ciro needs and checks their SHA-256 (#15).

    python3 ciro/strumenti/scarica_modelli.py               download what is missing or damaged
    python3 ciro/strumenti/scarica_modelli.py --check       only check, download nothing
    python3 ciro/strumenti/scarica_modelli.py --with-small  also the "small" whisper model
                                                            (compared during the calibration)

Safe to run again: a model already there with the right checksum is skipped. A download
goes to a ".part" file and takes the real name only after the checksum matches.
Exit code: 0 all the models are there, 1 something is missing or damaged.
"""

import argparse
import hashlib
import os
import sys
import urllib.request
from pathlib import Path

HF = "https://huggingface.co"
KOKORO = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0"

# (folder under ~/.local/share, file, URL, SHA-256). Whisper checksums: the ones Hugging Face
# publishes; Kokoro: computed on the release files (GitHub publishes only their size).
MODELLI = [
    ("whisper-cpp", "ggml-large-v3-turbo-q5_0.bin", HF + "/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin",
     "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"),
    ("whisper-cpp", "ggml-silero-v5.1.2.bin", HF + "/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin",
     "29940d98d42b91fbd05ce489f3ecf7c72f0a42f027e4875919a28fb4c04ea2cf"),
    ("whisper-cpp", "ggml-base-q5_1.bin", HF + "/ggerganov/whisper.cpp/resolve/main/ggml-base-q5_1.bin",
     "422f1ae452ade6f30a004d7e5c6a43195e4433bc370bf23fac9cc591f01a8898"),
    ("kokoro", "kokoro-v1.0.onnx", KOKORO + "/kokoro-v1.0.onnx",
     "7d5df8ecf7d4b1878015a32686053fd0eebe2bc377234608764cc0ef3636a6c5"),
    ("kokoro", "voices-v1.0.bin", KOKORO + "/voices-v1.0.bin",
     "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d"),
]
PICCOLO = ("whisper-cpp", "ggml-small-q5_1.bin", HF + "/ggerganov/whisper.cpp/resolve/main/ggml-small-q5_1.bin",
           "ae85e4a935d7a567bd102fe55afc16bb595bdb618e11b2fc7591bc08120411bb")


def sha256(percorso):
    impronta = hashlib.sha256()
    with open(percorso, "rb") as file:
        for blocco in iter(lambda: file.read(1 << 20), b""):
            impronta.update(blocco)
    return impronta.hexdigest()


def scarica(url, destinazione):
    with urllib.request.urlopen(url, timeout=60) as risposta, open(destinazione, "wb") as file:
        while True:
            blocco = risposta.read(1 << 20)
            if not blocco:
                break
            file.write(blocco)


def prepara(modelli, base, solo_controllo=False, scrivi=print, scaricatore=scarica):
    """Checks each model and downloads what is missing or damaged. True if all are there."""
    tutti = True
    for cartella, nome, url, atteso in modelli:
        percorso = Path(base) / cartella / nome
        if percorso.is_file():
            if sha256(percorso) == atteso:
                scrivi("ok       %s/%s" % (cartella, nome))
                continue
            stato = "DAMAGED"
        else:
            stato = "MISSING"
        if solo_controllo:
            scrivi("%-8s %s/%s" % (stato, cartella, nome))
            tutti = False
            continue
        scrivi("download %s/%s" % (cartella, nome))
        percorso.parent.mkdir(parents=True, exist_ok=True)
        parziale = percorso.with_name(nome + ".part")
        try:
            scaricatore(url, parziale)
            if sha256(parziale) != atteso:
                raise ValueError("wrong checksum")
            os.replace(parziale, percorso)
            scrivi("ok       %s/%s" % (cartella, nome))
        except Exception as errore:  # noqa: BLE001
            parziale.unlink(missing_ok=True)
            scrivi("FAILED   %s/%s: %s (try again later, or download it by hand: %s)"
                   % (cartella, nome, errore, url))
            tutti = False
    return tutti


def main(argomenti=None):
    analizzatore = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    analizzatore.add_argument("--check", action="store_true", help="only check, download nothing")
    analizzatore.add_argument("--with-small", action="store_true", help='also the "small" whisper model')
    scelte = analizzatore.parse_args(argomenti)
    base = Path(os.environ.get("CIRO_MODELLI_BASE") or Path.home() / ".local/share")
    modelli = MODELLI + ([PICCOLO] if scelte.with_small else [])
    if prepara(modelli, base, solo_controllo=scelte.check):
        print("All the models are there.")
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
