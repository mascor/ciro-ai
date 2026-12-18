"""Name bench (#183): which engine hears «Ehi Ciro» best, measured on the user's own recordings.

The name training (#182) keeps each capture with its label in `<calibration audio>/nome/`
(`etichette.json`: file -> {frase, chiamata, condizione}). Each base engine transcribes every
file once; the candidates are each engine alone and each pair «first, then the second when the
first heard nothing» (today's path is Apple, then whisper large). A candidate is judged by the
name rules of nome.py: calls heard out of the calls, normal phrases taken as a call, median time.
The best one (fewest false calls, then most calls heard, then fastest) goes into the voice
profile as `motore_nome`. Everything stays on the Mac.
"""

import itertools
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

import nome as modulo_nome


def leggi_etichette(cartella):
    """{file: label} for the recordings that still exist; {} if there are none."""
    cartella = Path(cartella)
    try:
        etichette = json.loads((cartella / "etichette.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {f: e for f, e in etichette.items() if isinstance(e, dict) and (cartella / f).is_file()}


def trascrivi_tutto(cartella, etichette, motori, prepara=lambda p: p, orologio=time.time):
    """{motore: {file: (testo or None, secondi)}}: every base engine on every file, once."""
    cartella = Path(cartella)
    sentiti = {nome: {} for nome in motori}
    for file in etichette:
        percorso = prepara(cartella / file)
        for nome, trascrivi in motori.items():
            inizio = orologio()
            try:
                testo = trascrivi(percorso)
            except Exception:  # noqa: BLE001  an engine that fails counts as not hearing
                testo = None
            sentiti[nome][file] = (testo, orologio() - inizio)
    return sentiti


def candidati(nomi):
    """Each engine alone, then each ordered pair (the second only when the first heard nothing)."""
    return [(n,) for n in nomi] + list(itertools.permutations(nomi, 2))


def misura(etichette, sentiti, ordine):
    """The scores of one candidate (an ordered tuple of engines)."""
    sentite = falsi = 0
    tempi = []
    for file, voce in etichette.items():
        testo, secondi = "", 0.0
        for motore in ordine:
            parziale, durata = sentiti[motore][file]
            secondi += durata
            if parziale:
                testo = parziale
                break
        tempi.append(secondi)
        chiamato = modulo_nome.togli_nome(testo)[0] if testo else False
        if voce.get("chiamata"):
            sentite += chiamato
        else:
            falsi += chiamato
    chiamate = sum(1 for v in etichette.values() if v.get("chiamata"))
    return {"sentite": sentite, "chiamate": chiamate, "falsi": falsi, "normali": len(etichette) - chiamate,
            "secondi": round(statistics.median(tempi), 2) if tempi else 0.0}


def scegli(risultati):
    """The best candidate: fewest false calls, then most calls heard, then fastest; None if empty."""
    if not risultati:
        return None
    return min(risultati, key=lambda o: (risultati[o]["falsi"], -risultati[o]["sentite"], risultati[o]["secondi"]))


def banco(cartella, motori, prepara=lambda p: p, orologio=time.time):
    """(risultati {ordine: punteggi}, scelta) on the recordings in `cartella`; ({}, None) if none."""
    etichette = leggi_etichette(cartella)
    if not etichette or not motori:
        return {}, None
    sentiti = trascrivi_tutto(cartella, etichette, motori, prepara, orologio)
    # an engine that never answered (not on this Mac) is left out
    vivi = [n for n in motori if any(testo is not None for testo, _ in sentiti[n].values())]
    risultati = {ordine: misura(etichette, sentiti, ordine) for ordine in candidati(vivi)}
    return risultati, scegli(risultati)


def rapporto(cartella_rapporti, risultati, scelta, adesso=None):
    """A short text report next to the calibration reports; returns its path."""
    cartella_rapporti = Path(cartella_rapporti)
    cartella_rapporti.mkdir(parents=True, exist_ok=True)
    adesso = adesso or datetime.now()
    righe = ["BANCO DEL NOME DI CIRO", "Fatto: %s" % adesso.strftime("%Y-%m-%d %H:%M:%S"), "",
             "Scelto: %s" % (" poi ".join(scelta) if scelta else "nessuno (niente registrazioni)"), ""]
    for ordine, r in sorted(risultati.items(), key=lambda kv: (kv[1]["falsi"], -kv[1]["sentite"], kv[1]["secondi"])):
        righe.append("  %-32s chiamate %2d/%-2d  sveglie sbagliate %d/%d  %.2f s" % (
            " poi ".join(ordine), r["sentite"], r["chiamate"], r["falsi"], r["normali"], r["secondi"]))
    percorso = cartella_rapporti / ("banco-nome-%s.txt" % adesso.strftime("%Y%m%d-%H%M%S"))
    percorso.write_text("\n".join(righe) + "\n", encoding="utf-8")
    return percorso
