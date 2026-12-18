"""«Ehi Ciro»: is Ciro being called? (docs: README, "Using it").

By default Ciro answers only when called by name. Whisper's fast model often
mangles the name («e il giro», «ehi, tiro!», «quacca»), so a call is recognised:
- by the name (and its usual misspellings) at the start of the sentence;
- by the variants learned for THIS voice: in the calibration («Ehi Ciro» three
  times) and in use (a failed try followed within 10 s by a recognised call);
  a form far from «Ciro» is learned only when it comes back a second time (#39);
- for a short sentence alone, by sounding like «Ehi Ciro» (edit distance).
"""

import re

import cervello

NOME_RE = re.compile(r"^\W*(?:(?:ehi|ehy|hey|ei|ok|okay|oh)\W+)?(?:ciro|kiro|chiro|cyro|ciroo|cirò)\b'?[\s,.:;!?]*", re.I)
NOME_DOPO_EHI_RE = re.compile(r"^\W*(?:ehi|ehy|hey|hei|ei|eh|e)\W+(?:il\W+)?(?:tiro|giro|siro|piro|ciro|kiro|chiro)\b'?[\s,.:;!?]*", re.I)
CHIAMATE = ("ehiciro", "heyciro", "eiciro", "okciro", "ciro")
CHIAMATE_EHI = ("ehiciro", "heyciro", "eiciro", "okciro")   # long enough for a sound-alike at the start
# never learned as a name: answers and short words said to Ciro anyway
MAI_NOME = {"si", "sì", "no", "uno", "due", "tre", "ok", "okay", "grazie", "yes", "one", "two", "three",
            "basta", "stop", "fermati", "annulla"}
MAX_VARIANTI = 20
QUASI_NOME = 2   # a phrase whose start is this close to a call, not taken: a near miss to log (#184)


def compatta(testo):
    return re.sub(r"[^a-zàèéìòù]", "", (testo or "").lower())


def _distanza(a, b):
    riga = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prima, riga[0] = riga[0], i
        for j, cb in enumerate(b, 1):
            prima, riga[j] = riga[j], min(riga[j] + 1, riga[j - 1] + 1, prima + (ca != cb))
    return riga[-1]


_sentite_una_volta = set()   # far-off forms heard once, waiting for a second time


def somiglia_al_nome(forma):
    """Close to a call: at most half the letters of «ciro» / «ehi ciro» changed."""
    return any(_distanza(forma, c) <= len(c) // 2 for c in CHIAMATE)


def distanza_dal_nome(testo):
    """How far the first one to three words are from a call (edit distance, letters only)."""
    parole = (testo or "").split()
    forme = [compatta(" ".join(parole[:quante])) for quante in (1, 2, 3) if len(parole) >= quante]
    forme = [f for f in forme if len(f) >= 3]
    if not forme:
        return 99
    return min(_distanza(f, c) for f in forme for c in CHIAMATE)


def varianti():
    return list(cervello.profilo_voce().get("nomi_sentiti") or [])


def impara_variante(testo):
    """How whisper wrote «Ehi Ciro» for this voice: from now on it is a call. False if unusable."""
    parole = (testo or "").split()
    forma = compatta(testo)
    if not parole or len(parole) > 3 or len(forma) < 3 or forma in MAI_NOME:
        return False
    if togli_nome(testo + " dimmi tutto")[0]:
        return True           # already recognised, also before a request
    # («Siro» alone sounds like the name, but «Siro, come va?» did not wake him: learned, #182)
    if not somiglia_al_nome(forma):
        # far from «Ciro» («A e Q», #39): learned only when the same form comes back a second time
        if forma not in _sentite_una_volta:
            _sentite_una_volta.add(forma)
            return False
        _sentite_una_volta.discard(forma)
    tutte = [v for v in varianti() if v != forma] + [forma]
    cervello.aggiorna_profilo(nomi_sentiti=tutte[-MAX_VARIANTI:])
    return True


def dimentica_variante(testo):
    """A normal phrase was taken as a call because of a learned variant at its start: forget it
    (name training, #182). Returns the form removed, or None (a fixed rule matched, not a variant)."""
    parole = (testo or "").split()
    apprese = varianti()
    for quante in (3, 2, 1):
        forma = compatta(" ".join(parole[:quante]))
        if len(parole) >= quante and forma in apprese:
            cervello.aggiorna_profilo(nomi_sentiti=[v for v in apprese if v != forma])
            return forma
    return None


def togli_nome(testo):
    """(chiamato, resto): «Ciro, come va?» -> (True, «come va?»)."""
    testo = (testo or "").strip()
    trovato = NOME_RE.match(testo) or NOME_DOPO_EHI_RE.match(testo)
    if trovato:
        return True, testo[trovato.end():].strip()
    parole = testo.split()
    apprese = set(varianti())
    for quante in (3, 2, 1):   # a learned variant at the start
        if len(parole) >= quante and compatta(" ".join(parole[:quante])) in apprese:
            return True, " ".join(parole[quante:]).strip()
    # «Eishiro, uno, due»: the first word (or two) sounds like «Ehi Ciro», the rest is the request
    for quante in (2, 1):
        if len(parole) > quante:
            forma = compatta(" ".join(parole[:quante]))
            if len(forma) >= 5 and "siri" not in forma and min(_distanza(forma, c) for c in CHIAMATE_EHI) <= 2:
                return True, " ".join(parole[quante:]).strip(" ,.:;!?")
    # only the name, said badly: up to 3 words that sound like «Ehi Ciro»
    if 0 < len(parole) <= 3:
        forma = compatta(testo)
        soglia = 1 if len(forma) <= 5 else 2
        if forma and min(_distanza(forma, c) for c in CHIAMATE) <= soglia:
            return True, ""
    return False, testo
