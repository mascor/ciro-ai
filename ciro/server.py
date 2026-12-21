#!/usr/bin/env python3
# Faccia parlante - server locale.
# Gira solo su 127.0.0.1: serve la pagina della faccia, sintetizza la voce con
# Kokoro (voce italiana maschile Nicola, tutto in locale) e trascrive il
# microfono con whisper-cli. Nessun dato esce dal Mac.
#
# Avvio: ./avvia.command   oppure   ./server.py [porta]

import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import atexit
import signal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cervello as modulo_cervello
from testi import lingua, t  # noqa: E402
import calendario as modulo_calendario
import chat as modulo_chat
import nome as modulo_nome
import banco_nome as modulo_banco_nome
import numeri as numeri_parlati
import testi as modulo_testi  # noqa: E402
import ascolto_apple  # noqa: E402
import whisper_caricato  # noqa: E402

# domande strutturate: registro, coordinatore e posta (stessa cartella di posta.py)
sys.path.insert(0, str(modulo_cervello.POSTA_SCRIPT.parent))
import coordinatore  # noqa: E402
import piattaforma  # noqa: E402
import domande  # noqa: E402
import issue_github  # noqa: E402
sys.path.insert(0, str(modulo_cervello.STATO_SCRIPT.parent))
from claude_stato import estrai_fermo  # noqa: E402
import posta as modulo_posta  # noqa: E402

CARTELLA = Path(__file__).resolve().parent
KOKORO_DIR = Path.home() / ".local/share/kokoro"
MODELLO_KOKORO = KOKORO_DIR / "kokoro-v1.0.onnx"
VOCI_KOKORO = KOKORO_DIR / "voices-v1.0.bin"
CACHE = KOKORO_DIR / "cache-faccia"
MODELLO_WHISPER = Path.home() / ".local/share/whisper-cpp/ggml-large-v3-turbo-q5_0.bin"
# riconoscitore di voce (Silero) dentro whisper: il rumore e il silenzio non vengono
# trascritti, quindi niente "Grazie a tutti" inventati (misurato il 19/11/2026)
MODELLO_VAD = Path(os.environ.get("CIRO_MODELLO_VAD") or
                   Path.home() / ".local/share/whisper-cpp/ggml-silero-v5.1.2.bin")
WHISPER = piattaforma.programma("whisper-cli")
FFMPEG = piattaforma.programma("ffmpeg")
# Hex (github.com/anomalyco/hex) trascrive le frasi lunghe con parakeet_v3: stesso
# risultato di whisper sull'audio vero ma molto piu' veloce. Se manca o risponde
# male (laboratorio «Transcribe files» spento) si usa whisper come sempre.
HEX = piattaforma.programma_hex()
MODELLO_HEX = os.environ.get("CIRO_MODELLO_HEX") or "parakeet_v3"

CONFIG_FACCIA = Path.home() / ".config/faccia"
FILE_CLAUDE_CODE = CONFIG_FACCIA / "claude-code.json"   # scritto da barra-stato.py
FILE_CONSUMI = CONFIG_FACCIA / "consumi.json"           # mandato dall'estensione Chrome

VOCE = os.environ.get("FACCIA_VOCE") or "im_nicola"
VELOCITA = float(os.environ.get("FACCIA_VELOCITA") or 1.1)   # 1.25 era troppo veloce (19/11)
LINGUA = os.environ.get("FACCIA_LINGUA") or "it"

# names that mean "the user" in the sessions' waiting lines (CIRO_NOMI_UTENTE=Mario,Mario Rossi)
NOMI_UTENTE = [n.strip() for n in (os.environ.get("CIRO_NOMI_UTENTE") or os.environ.get("CIRO_UTENTE")
                                   or "").split(",") if n.strip()] + ["l'utente", "utente"]
NOMI_UTENTE_RE = "|".join(re.escape(n) for n in NOMI_UTENTE)

_coda = []            # messaggi da far dire alla faccia
_coda_lock = threading.Lock()
_consegnati = {}       # id -> messaggio dato alla pagina, la voce non l'ha ancora cominciato (#132)
_annunci_lock = threading.RLock()   # chi decide cosa annunciare: un filo alla volta (mai dentro _coda_lock)
_cervello = modulo_cervello.Cervello()
_cervello.chiudi_chat = lambda chiave: _chat.chiudi(chiave)
_cervello.ignora_chat = lambda chiave: _chat.ignora(chiave)
_cervello.conferma_calendario = lambda chiave: conferma_calendario(chiave)
_cervello.nascondi = lambda chiave: nascondi(chiave)
_cervello.riassunto_perso = lambda dal: frase_perso(dal)
_cervello.materiale = lambda chiave: materiale_domanda(chiave)
_cervello.numera = lambda: attese()
# «leggi»/«prossima» non rileggono cio' che la pagina ha gia' e sta per dire (#154); quelle ancora in coda
# si possono leggere: filtra_coda poi le salta
_cervello.in_volo = lambda: alla_pagina()
# senza chiamare attese(): il cervello e' sotto lucchetto e attese() rinumera le domande
_cervello.non_leggibili = lambda voci: set(_senza_voce) | {v["chiave"] for v in voci if in_pausa(v.get("progetto"))}
_cervello_lock = threading.Lock()
_kokoro = None
_kokoro_lock = threading.Lock()
_credito = {"quando": 0.0, "valore": None}
_credito_lock = threading.Lock()
_consumi_lock = threading.Lock()
FONTI_CONSUMI = ("claude.ai", "opencode-go", "deepseek")

# frasi che whisper "sente" nel silenzio o nel rumore: non sono parole tue
ALLUCINAZIONI = ("sottotitoli", "amara.org", "grazie per la visione", "iscriviti al canale",
                 "grazie per l'attenzione", "a tutti per la visione",
                 "grazie a tutti", "buona visione", "alla prossima",
                 "thanks for watching", "thank you for watching", "please subscribe", "subtitles by")


def log(riga):
    print(time.strftime("%H:%M:%S ") + riga, flush=True)


def registra(tipo, **campi):
    """Registro completo per capire i bug: ~/.config/faccia/conversazioni.log"""
    modulo_cervello.registra({"ora": time.strftime("%Y-%m-%d %H:%M:%S"), "tipo": tipo, **campi})


def kokoro():
    global _kokoro
    if _kokoro is None:
        from kokoro_onnx import Kokoro
        log("carico la voce Kokoro...")
        _kokoro = Kokoro(str(MODELLO_KOKORO), str(VOCI_KOKORO))
        log("voce Kokoro pronta")
    return _kokoro


FILE_MUTO = CONFIG_FACCIA / "muto"   # contiene l'ora (epoch) fino a cui Ciro sta zitto


AVVIO_SERVER = int(time.time())
FILE_PAGINA = ("index.html", "testi.js", "microfono.js", "faccia.js", "stile.css")


def versione():
    """Cambia quando si riavvia il server o cambia un file della pagina:
    la pagina la controlla e si ricarica da sola."""
    cartella = Path(__file__).resolve().parent
    ultimi = 0
    for nome in FILE_PAGINA:
        try:
            ultimi = max(ultimi, int((cartella / nome).stat().st_mtime))
        except OSError:
            pass
    return "%d-%d" % (AVVIO_SERVER, ultimi)


def muto():
    try:
        return time.time() < float(FILE_MUTO.read_text().strip() or 0)
    except (OSError, ValueError):
        return False


LETTERE_DETTE = {"A": "a", "B": "bi", "C": "ci", "D": "di", "E": "e"}


def voce_attuale():
    """(voce Kokoro, lingua Kokoro) per la lingua di Ciro; FACCIA_VOCE vale per l'italiano."""
    if lingua() == "it":
        return VOCE, LINGUA
    return modulo_testi.VOCI[lingua()], modulo_testi.KOKORO[lingua()]


def lingua_whisper():
    return modulo_testi.WHISPER[lingua()]


def cartella_audio():
    """Gli audio delle calibrazioni (banco di prova), separati per lingua."""
    return CONFIG_FACCIA / "collaudi" / ("audio" if lingua() == "it" else "audio-" + lingua())


def per_voce(testo):
    """Le lettere delle opzioni dette come nomi («B» -> «bi»): una lettera isolata
    letta da Kokoro non si capisce. Parole e sigle restano come sono."""
    if lingua() != "it":
        return testo or ""
    return re.sub(r"(?<![\w'])([A-E])(?![\w'])", lambda m: LETTERE_DETTE[m.group(1)], testo or "")


def parla_wav(testo, velocita=None):
    """Restituisce i byte del WAV con la voce che legge il testo."""
    testo = " ".join(senza_link(testo).split())[:4000]   # #79: nessun link arriva alla voce
    if not testo:
        raise ValueError("testo vuoto")
    velocita = float(velocita or VELOCITA)
    testo = per_voce(testo)
    voce, lingua_kokoro = voce_attuale()
    chiave = hashlib.sha256((voce + "|%.2f|" % velocita + testo).encode("utf-8")).hexdigest()[:32]
    CACHE.mkdir(parents=True, exist_ok=True)
    percorso = CACHE / (chiave + ".wav")
    if percorso.exists():
        return percorso.read_bytes()
    import soundfile as sf
    with _kokoro_lock:
        campioni, frequenza = kokoro().create(testo, voice=voce, speed=velocita, lang=lingua_kokoro)
    dati = io.BytesIO()
    sf.write(dati, campioni, frequenza, format="WAV", subtype="PCM_16")
    byte_wav = dati.getvalue()
    try:
        percorso.write_bytes(byte_wav)
    except OSError:
        pass
    return byte_wav


# Due modelli (misurati sulla voce vera il 19/11): per l'audio breve (risposte,
# lettere, sì/no) il modello base capisce come il turbo ed e' 7 volte piu' veloce
# (0,2 s invece di 1,5 s); per le frasi lunghe e libere resta il turbo.
MODELLO_RAPIDO = Path(os.environ.get("CIRO_MODELLO_RAPIDO") or
                      Path.home() / ".local/share/whisper-cpp/ggml-base-q5_1.bin")
AUDIO_BREVE = float(os.environ.get("CIRO_AUDIO_BREVE") or 3.5)   # secondi (un «sì» registrato dura ~3,1 s)


CARTELLA_MODELLI = Path.home() / ".local/share/whisper-cpp"
MODELLI_CANDIDATI = {"base": "ggml-base-q5_1.bin", "small": "ggml-small-q5_1.bin",
                     "large-v3-turbo": "ggml-large-v3-turbo-q5_0.bin"}


def modello_rapido():
    """Il modello per l'audio breve: quello scelto dal banco di prova dopo la
    calibrazione (profilo voce), altrimenti MODELLO_RAPIDO."""
    scelto = modulo_cervello.profilo_voce().get("modello_breve")
    if scelto and (CARTELLA_MODELLI / MODELLI_CANDIDATI.get(scelto, "")).is_file():
        return CARTELLA_MODELLI / MODELLI_CANDIDATI[scelto]
    return MODELLO_RAPIDO


def scegli_modello(risultati):
    """{nome: (capite, secondi)} -> il piu' veloce che capisce quanto il grande, o None."""
    riferimento = risultati.get("large-v3-turbo", (0, 0))[0]
    buoni = [(secondi, nome) for nome, (capite, secondi) in risultati.items()
             if nome != "large-v3-turbo" and capite >= riferimento]
    return min(buoni)[1] if buoni else None


def scegli_modello_in_sottofondo():
    """Dopo una calibrazione: prova i modelli sulle frasi brevi registrate (banco di
    prova) e salva nel profilo il piu' veloce che non perde precisione."""
    def lavora():
        try:
            cartella = cartella_audio()
            etichette = json.loads((cartella / "etichette.json").read_text(encoding="utf-8"))
            alias = dict(modulo_cervello.LETTERE_SENTITE)
            alias.update(modulo_cervello.leggi_impostazioni().get("alias_lettere") or {})
            brevi = {f: e for f, e in etichette.items() if (cartella / f).is_file()
                     and ((cartella / f).stat().st_size - 44) / 32000.0 <= AUDIO_BREVE * 1.5}
            risultati = {}
            for nome, file_modello in MODELLI_CANDIDATI.items():
                percorso = CARTELLA_MODELLI / file_modello
                if not percorso.is_file():
                    continue
                capite, tempi = 0, []
                for file, attesa in brevi.items():
                    inizio = time.time()
                    esito = subprocess.run([WHISPER, "-m", str(percorso), "-l", lingua_whisper(), "-nt", "-np",
                                            "--vad", "-vm", str(MODELLO_VAD), "-vspd", "80", "-vp", "200",
                                            "-f", str(cartella / file)], capture_output=True, text=True,
                                           timeout=120)
                    tempi.append(time.time() - inizio)
                    sentita = pulisci_trascrizione(esito.stdout)
                    a, s = modulo_collaudo.normalizza(attesa), modulo_collaudo.normalizza(sentita)
                    capite += a == s or (len(a) == 1 and alias.get(s) == a)
                risultati[nome] = (capite, sorted(tempi)[len(tempi) // 2] if tempi else 0)
            scelto = scegli_modello(risultati)
            if scelto:
                modulo_cervello.aggiorna_profilo(modello_breve=scelto)
            registra("modello-scelto", scelto=scelto, risultati=risultati, frasi=len(brevi))
        except Exception as errore:  # noqa: BLE001
            registra("errore-modello", errore=repr(errore)[:300])
    threading.Thread(target=lavora, daemon=True).start()


# ultime frasi trascritte con il loro audio: se l'utente corregge una risposta
# capita male, quell'audio va nel banco di prova con l'etichetta giusta
import collections  # noqa: E402
_ultimi_audio = collections.deque(maxlen=6)


def _normale(testo):
    return re.sub(r"[^\w'àèéìòù]+", " ", (testo or "").lower()).strip()


def impara_audio(da_imparare, cartella=None):
    cartella = Path(cartella or cartella_audio())
    for testo, audio in reversed(_ultimi_audio):
        if _normale(testo) == da_imparare.get("sentito"):
            cartella.mkdir(parents=True, exist_ok=True)
            nome = "correzione-%s.wav" % time.strftime("%Y%m%d-%H%M%S")
            (cartella / nome).write_bytes(audio)
            file_etichette = cartella / "etichette.json"
            try:
                etichette = json.loads(file_etichette.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                etichette = {}
            etichette[nome] = da_imparare.get("giusta")
            file_etichette.write_text(json.dumps(etichette, ensure_ascii=False, indent=1), encoding="utf-8")
            registra("impara-audio", sentito=da_imparare.get("sentito"), giusta=da_imparare.get("giusta"))
            return nome
    return None


def passate_whisper(durata, rapido_esiste=None, grande=False):
    """Le passate da provare in ordine: (modello, con VAD). Per l'audio breve,
    se il VAD scarta tutto (una «A» cortissima), una seconda passata senza VAD."""
    if rapido_esiste is None:
        rapido_esiste = modello_rapido().is_file()
    if durata <= AUDIO_BREVE and grande:   # aspetta il nome: il modello grande sbaglia meno i nomi
        return [("preciso", True), ("preciso", False)]
    if durata <= AUDIO_BREVE and rapido_esiste:
        return [("rapido", True), ("rapido", False)]
    return [("preciso", True)]


def pulisci_trascrizione(testo):
    testo = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", testo or "")   # [Musica], (risate)
    testo = testo.replace("*", " ")                                 # *Ahh*
    return " ".join(testo.split())


# un verso da solo (respiro, esitazione, rumore) non e' una frase: whisper lo scrive
# come «e» e il modello rifaceva l'ultima domanda a ogni respiro (19/11)
# anche i sospiri e gli sbuffi («Pfff», «uff»: 19/11); «ah» resta: e' la lettera A
VERSO_RE = re.compile(r"^(?:e+h*|e+h*m+|u+h+|u+h*m+|m+h*|h+m+|p+f+|u+f+|f+|o+h+|s+h+|p+s+t*)$")


# dopo un'interruzione «Ciro, fermati» vuol dire solo: stai zitto (whisper a volte
# scrive «Spero fermati»: fino a due parole prima della parola di stop)
STOP_RE = re.compile(r"^\W*(?:[\w']+\W+){0,2}?(?:fermati|fermo|basta|zitto|stai zitto|taci|silenzio|"
                     r"aspetta|stop|wait|quiet|be quiet|enough|shut up)\W*$", re.I)


def solo_stop(testo):
    return bool(STOP_RE.match(testo or ""))


# «Ehi Ciro»: il riconoscimento del nome sta in nome.py (anche la calibrazione lo usa)
togli_nome = modulo_nome.togli_nome


def conta_sveglia(testo):
    """Prova del nome, conversazione normale: ogni chiamata sentita e' una sveglia sbagliata e non
    apre la conversazione; «Ciro, basta» invece passa, per fermare la prova."""
    chiamato, resto = togli_nome(testo)
    if chiamato and modulo_collaudo.STOP_RE.match(modulo_collaudo.normalizza(resto)):
        return True, resto
    if chiamato:
        _collaudo.sveglia(testo)
        registra("prova-nome-sveglia")
    return False, testo


def salva_audio_etichettato(corpo, voce, del_nome=False, cartella=None):
    """L'audio di una frase della calibrazione (o dell'addestramento del nome, #182) con la sua
    etichetta, per il banco di prova. Resta solo sul Mac, mai nel repository."""
    cartella = Path(cartella or cartella_audio())
    if del_nome:
        cartella = cartella / "nome"
    try:
        cartella.mkdir(parents=True, exist_ok=True)
        nome = "%s-%s.wav" % ("nome" if del_nome else "frase", time.strftime("%Y%m%d-%H%M%S"))
        (cartella / nome).write_bytes(corpo)
        etichette_file = cartella / "etichette.json"
        etichette = json.loads(etichette_file.read_text(encoding="utf-8")) if etichette_file.is_file() else {}
        etichette[nome] = voce if del_nome else voce["frase"]
        etichette_file.write_text(json.dumps(etichette, ensure_ascii=False, indent=1), encoding="utf-8")
        return cartella / nome
    except (OSError, ValueError):
        return None


def nome_in_ascolto(testo):
    """(chiamato, resto) per la pagina. In calibrazione «ehi ciro» e' una frase da ripetere,
    non una chiamata: la pagina la deve mandare alla calibrazione (issue #38)."""
    if _collaudo.attivo:
        return False, testo
    return togli_nome(testo)
_tentativi_nome = collections.deque(maxlen=5)   # frasi non riconosciute mentre aspettava il nome


def nota_ascolto_nome(testo, chiamato, adesso=None):
    """Mentre aspetta il nome: un tentativo non riconosciuto seguito entro 10 s da una
    chiamata riconosciuta era il nome detto male -> diventa una variante di questa voce."""
    adesso = time.time() if adesso is None else adesso
    if not chiamato:
        if testo:
            _tentativi_nome.append((adesso, testo))
            distanza = modulo_nome.distanza_dal_nome(testo)
            if 0 < distanza <= modulo_nome.QUASI_NOME:   # quasi il nome: solo la distanza, mai il testo (#184)
                registra("nome-quasi", distanza=distanza, parole=len(testo.split()))
        return []
    imparate = [t_ for quando, t_ in _tentativi_nome
                if adesso - quando <= 10 and modulo_nome.impara_variante(t_)]
    _tentativi_nome.clear()
    if imparate:
        registra("nome-imparato", varianti=imparate)
    return imparate


# risposte vere che si ripetono («no no no», «sì sì sì»): mai rumore
RISPOSTE_RIPETIBILI = {"s\u00ec", "si", "no", "ok", "yes", "uno", "due", "tre", "a", "b", "c",
                       "dai", "vai", "fai", "ciro", "stop", "basta", "ehi"}


def solo_verso(testo):
    """Un verso («ehm», «pff») o un suono ripetuto («PIP PIP PIP», «bip bip bip»):
    whisper scrive cosi' bip, tasti e colpi. Una parola corta ripetuta 3+ volte e' rumore."""
    parole = re.findall(r"[a-z\u00e0-\u00f9]+", (testo or "").lower())
    if len(parole) >= 3 and len(set(parole)) == 1 and len(parole[0]) <= 4 \
            and parole[0] not in RISPOSTE_RIPETIBILI:
        return True
    return bool(VERSO_RE.match(re.sub(r"[^a-z]", "", (testo or "").lower())))


def trascrivi_hex(percorso):
    """Le frasi lunghe con Hex (parakeet): sull'audio vero capisce come whisper ma
    e' dieci volte piu' veloce (0,15 s invece di 1,9 s su una frase di 5 secondi,
    misurato il 20/11/2026). None se Hex non risponde: si ricade su whisper."""
    if not HEX:
        return None
    comando = [HEX, "transcribe", "--model", MODELLO_HEX,
               "--language", lingua_whisper(), "--json", str(percorso)]
    inizio = time.time()
    try:
        esito = subprocess.run(comando, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as errore:
        registra("hex-fallito", errore=repr(errore)[:200])
        return None
    secondi = round(time.time() - inizio, 2)
    try:
        risposta = json.loads(esito.stdout or "{}")
    except ValueError:
        risposta = {}
    testo = pulisci_trascrizione(risposta.get("text") if isinstance(risposta, dict) else "")
    if esito.returncode != 0 or risposta.get("status") != "transcript" or not testo:
        # laboratorio spento, niente voce nel file o Hex chiuso: decide whisper
        registra("hex-fallito", secondi=secondi, codice=risposta.get("code"),
                 uscita=" ".join((esito.stderr or "").split())[:200])
        return None
    registra("ascolto-hex", secondi=secondi, testo=testo[:120])
    return testo


PAROLE_FISSE = ("Ciro", "Claude", "Claude Code", "DeepSeek", "OpenCode", "GitHub")


def lingua_apple():
    return "en-US" if lingua_whisper() == "en" else "it-IT"


_apple = ascolto_apple.AscoltoApple(lingua_apple, registra)


def parole_note():
    """I nomi che il riconoscimento di macOS deve aspettarsi (#168): progetti delle sessioni,
    quelli scelti nelle impostazioni (parole_ascolto) e i nomi degli strumenti."""
    parole = list(PAROLE_FISSE) + list(modulo_cervello.leggi_impostazioni().get("parole_ascolto") or [])
    for sessione in modulo_cervello.leggi_sessioni() or []:
        progetto = str(sessione.get("progetto") or "").strip()
        if progetto:
            parole.append(progetto)
    return list(dict.fromkeys(parole))[:100]


def trascrivi_apple(percorso):
    """Il riconoscimento di macOS (#168). None se e' spento o non risponde, "" se non ha sentito
    niente: in tutti e due i casi decide whisper, come prima (per esempio una «A» detta da sola)."""
    if not ascolto_apple.scelto(modulo_cervello.leggi_impostazioni()):
        return None
    inizio = time.time()
    sentito = _apple.trascrivi(percorso, parole_note() if _apple.pronto else ())
    if sentito is None:
        return None
    testo = pulisci_trascrizione(sentito)
    registra("ascolto-apple", secondi=round(time.time() - inizio, 2), testo=testo[:120])
    return testo


def _whisper_su_file(percorso_modello, percorso):
    """Un file con un modello di whisper e il VAD: il server gia' caricato, altrimenti whisper-cli."""
    caricato = _whisper_caricati.get(str(percorso_modello))
    sentito = caricato.trascrivi(percorso) if caricato else None
    if sentito is None:
        if not Path(percorso_modello).is_file():
            return None
        esito = subprocess.run([WHISPER, "-m", str(percorso_modello), "-l", lingua_whisper(), "-nt", "-np",
                                *opzioni_vad(), "-f", str(percorso)], capture_output=True, text=True, timeout=180)
        if esito.returncode != 0:
            return None
        sentito = esito.stdout
    return pulisci_trascrizione(sentito)


def motori_nome():
    """I motori che il banco del nome confronta (#183): solo quelli che ci sono su questo Mac."""
    motori = {}
    if ascolto_apple.scelto(modulo_cervello.leggi_impostazioni()) and _apple.pronto:
        motori["apple"] = lambda p: _apple.trascrivi(p, parole_note())
        motori["apple-senza-parole"] = lambda p: _apple.trascrivi(p, ())
    motori["whisper-rapido"] = lambda p: _whisper_su_file(modello_rapido(), p)
    motori["whisper-grande"] = lambda p: _whisper_su_file(MODELLO_WHISPER, p)
    return motori


def banco_nome_in_sottofondo():
    """Dopo l'addestramento del nome (#182): il banco sceglie il motore che sente meglio «Ehi Ciro»
    sulle registrazioni dell'utente e lo salva nel profilo della voce (motore_nome, #183)."""
    def lavora():
        try:
            with tempfile.TemporaryDirectory() as tmp:
                def prepara(percorso):
                    pronto = Path(tmp) / (percorso.stem + "-16k.wav")
                    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(percorso), "-ar", "16000",
                                    "-ac", "1", "-c:a", "pcm_s16le", str(pronto)], check=True, timeout=60)
                    return pronto
                risultati, scelta = modulo_banco_nome.banco(cartella_audio() / "nome", motori_nome(), prepara)
            if scelta:
                modulo_cervello.aggiorna_profilo(motore_nome=list(scelta))
            modulo_banco_nome.rapporto(CONFIG_FACCIA / "collaudi", risultati, scelta)
            registra("banco-nome", scelta=list(scelta or []),
                     risultati={" poi ".join(k): v for k, v in risultati.items()})
        except Exception as errore:  # noqa: BLE001
            registra("errore-banco-nome", errore=repr(errore)[:300])
    threading.Thread(target=lavora, daemon=True).start()


MOTORI_NOME_PREDEFINITI = ("apple", "whisper-grande")   # com'era prima del banco (#168)


def ordine_motori_nome():
    """L'ordine dei motori mentre aspetta il nome: quello scelto dal banco (profilo motore_nome),
    altrimenti Apple e poi whisper grande. Un nome sconosciuto si salta; whisper grande resta
    sempre in fondo, cosi' non si resta mai senza trascrizione."""
    scelto = [m for m in (modulo_cervello.profilo_voce().get("motore_nome") or []) if m in MOTORI_NOME]
    ordine = scelto or list(MOTORI_NOME_PREDEFINITI)
    return ordine if "whisper-grande" in ordine else ordine + ["whisper-grande"]


def _apple_senza_parole(percorso):
    if not ascolto_apple.scelto(modulo_cervello.leggi_impostazioni()):
        return None
    sentito = _apple.trascrivi(percorso, ())
    return None if sentito is None else pulisci_trascrizione(sentito)


MOTORI_NOME = {
    "apple": lambda percorso, durata: trascrivi_apple(percorso),
    "apple-senza-parole": lambda percorso, durata: _apple_senza_parole(percorso),
    "whisper-rapido": lambda percorso, durata: _whisper_su_file(modello_rapido(), percorso),
    "whisper-grande": lambda percorso, durata: trascrivi_whisper(percorso, durata, grande=True),
}


def trascrivi_nome(percorso, durata):
    """Mentre aspetta il nome: il primo motore che sente qualcosa, nell'ordine del banco."""
    for motore in ordine_motori_nome():
        testo = MOTORI_NOME[motore](percorso, durata)
        if testo:
            return testo
    return ""


def accendi_apple():
    if ascolto_apple.scelto(modulo_cervello.leggi_impostazioni()):
        _apple.avvia()


def opzioni_vad():
    # VAD tarato sulla voce vera: con i valori predefiniti una «A» detta da sola
    # (sotto 250 ms) veniva scartata; 80 ms e 200 ms di margine la tengono
    return ["--vad", "-vm", str(MODELLO_VAD), "-vspd", "80", "-vp", "200"] if MODELLO_VAD.is_file() else []


# i modelli tenuti caricati (#77), per percorso del modello: vuoto finche' avvia() non li accende
_whisper_caricati = {}


def accendi_whisper_caricati():
    """In background all'avvio: un whisper-server per il modello rapido e uno per il turbo,
    con il VAD (le passate senza VAD restano a whisper-cli). CIRO_WHISPER_CARICATO=0 lo spegne."""
    if os.environ.get("CIRO_WHISPER_CARICATO") == "0" or not opzioni_vad():
        return
    whisper_caricato.ferma_vecchi()
    for tipo, modello in (("rapido", modello_rapido()), ("preciso", MODELLO_WHISPER)):
        if str(modello) not in _whisper_caricati:
            caricato = whisper_caricato.ServerWhisper(tipo, modello, lingua_whisper, opzioni_vad(), registra)
            _whisper_caricati[str(modello)] = caricato
            caricato.avvia()


def spegni_whisper_caricati():
    for caricato in list(_whisper_caricati.values()):
        caricato.ferma()
    _apple.ferma()


def trascrivi_whisper(percorso, durata, grande=False):
    """whisper.cpp: il modello rapido per l'audio breve, il turbo per il resto.
    Con il VAD prima il modello gia' caricato (#77); se non risponde, whisper-cli come sempre."""
    testo = ""
    for modello, con_vad in passate_whisper(durata, grande=grande):
        vad = opzioni_vad() if con_vad else []
        percorso_modello = modello_rapido() if modello == "rapido" else MODELLO_WHISPER
        caricato = _whisper_caricati.get(str(percorso_modello)) if vad else None
        sentito = caricato.trascrivi(percorso) if caricato else None
        if sentito is not None:
            testo = pulisci_trascrizione(sentito)
            if testo:
                break
            continue
        esito = subprocess.run([WHISPER, "-m", str(percorso_modello), "-l", lingua_whisper(),
                                "-nt", "-np", *vad, "-f", str(percorso)],
                               capture_output=True, text=True, timeout=180)
        if esito.returncode != 0:
            raise RuntimeError("whisper: " + " ".join(esito.stderr.split())[-400:])
        testo = pulisci_trascrizione(esito.stdout)
        if testo:
            break
    return testo


def trascrivi(byte_audio, grande=False):
    """Trascrive un WAV (qualsiasi frequenza) in italiano: Hex per le frasi lunghe,
    whisper.cpp per l'audio breve (lettere, sì/no, dove Hex sbaglia di piu')."""
    if not MODELLO_WHISPER.exists():
        raise RuntimeError("manca il modello whisper in " + str(MODELLO_WHISPER))
    with tempfile.TemporaryDirectory() as tmp:
        grezzo = Path(tmp) / "voce.bin"
        grezzo.write_bytes(byte_audio)
        pronto = Path(tmp) / "voce16.wav"
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(grezzo),
                        "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(pronto)],
                       check=True, timeout=60)
        durata = max(0, pronto.stat().st_size - 44) / 32000.0
        if grande:   # aspetta il nome: i motori nell'ordine scelto dal banco del nome (#184)
            testo = trascrivi_nome(pronto, durata)
        else:
            testo = trascrivi_apple(pronto)   # prima macOS (#168); se non sente niente, come prima
            if not testo:
                testo = None if durata <= AUDIO_BREVE else trascrivi_hex(pronto)
            if not testo:
                testo = trascrivi_whisper(pronto, durata)
        # whisper "sente" queste frasi nel rumore; un "grazie" da solo non chiede
        # comunque nulla a Ciro, quindi si scarta anche quello
        if any(frase in testo.lower() for frase in ALLUCINAZIONI) or \
                re.sub(r"[^a-z]", "", testo.lower()) in ("grazie", "grazieatutti", "grazieate", "thankyou",
                                                         "thanks", "you", "thankyouforwatching", "bye"):
            log("scartata frase inventata da whisper: " + testo[:80])
            registra("ascolto-scartato", testo=testo, motivo="frase inventata da whisper")
            return ""
        if solo_verso(testo):
            registra("ascolto-scartato", testo=testo, motivo="solo un verso")
            return ""
        return testo


def chiave_deepseek():
    """Chiave delle API DeepSeek, se c'e' sul Mac."""
    if os.environ.get("DEEPSEEK_API_KEY"):
        return os.environ["DEEPSEEK_API_KEY"].strip()
    dal_portachiavi = modulo_cervello._chiave_deepseek()   # servizio ciro-deepseek
    if dal_portachiavi:
        return dal_portachiavi
    for percorso in (Path.home() / ".deepseek-key",
                     Path.home() / ".config/deepseek/key",
                     Path.home() / ".config/deepseek/api-key"):
        try:
            if percorso.is_file():
                testo = percorso.read_text(encoding="utf-8").strip()
                if testo:
                    return testo
        except OSError:
            continue
    return None


def credito_deepseek():
    """Saldo DeepSeek, letto al massimo ogni 5 minuti."""
    with _credito_lock:
        if _credito["valore"] is not None and time.time() - _credito["quando"] < 300:
            return _credito["valore"]
        valore = _leggi_credito_deepseek()
        _credito.update(quando=time.time(), valore=valore)
        return valore


def _leggi_credito_deepseek():
    chiave = chiave_deepseek()
    if not chiave:
        return {"disponibile": False, "nota": "chiave non trovata"}
    try:
        import urllib.request
        richiesta = urllib.request.Request(
            "https://api.deepseek.com/user/balance",
            headers={"Authorization": "Bearer " + chiave, "Accept": "application/json"},
        )
        with urllib.request.urlopen(richiesta, timeout=8) as risposta:
            dato = json.loads(risposta.read() or b"{}")
    except Exception as errore:  # noqa: BLE001
        return {"disponibile": False, "nota": str(errore)[:120]}
    saldo = (dato.get("balance_infos") or [{}])[0]
    return {
        "disponibile": bool(dato.get("is_available")),
        "valuta": saldo.get("currency") or "USD",
        "saldo": saldo.get("total_balance") or "0",
        "ricaricato": saldo.get("topped_up_balance") or "0",
        "regalato": saldo.get("granted_balance") or "0",
    }


def _testo(valore, massimo=80):
    return str(valore)[:massimo] if valore is not None else None


def _numero(valore):
    try:
        numero = float(valore)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(100.0, numero))


def pulisci_consumo(dato):
    """Tiene solo i campi attesi, con lunghezze limitate."""
    if not isinstance(dato, dict) or dato.get("fonte") not in FONTI_CONSUMI:
        raise ValueError("fonte non valida")
    voci = []
    for voce in (dato.get("voci") or [])[:6]:
        if isinstance(voce, dict):
            voci.append({"nome": _testo(voce.get("nome"), 30),
                         "percentuale": _numero(voce.get("percentuale")),
                         "reset": _testo(voce.get("reset"), 40)})
    return {
        "fonte": dato["fonte"],
        "account": _testo(dato.get("account"), 60) or "?",
        "voci": voci,
        "saldo": _testo(dato.get("saldo"), 40),
        "nota": _testo(dato.get("nota"), 120),
        "aggiornato": int(time.time()),
        # issue #6: chi l'ha letto, lo sfondo dell'estensione o una scheda aperta
        "via": dato.get("via") if dato.get("via") in VIE_CONSUMO else "?",
    }


def versione_estensione():
    """Issue #56: la versione dell'estensione Chrome nella cartella; l'estensione
    si ricarica da sola quando e' diversa dalla sua. None se il manifest non si legge."""
    try:
        dato = json.loads((CARTELLA / "estensione-chrome" / "manifest.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    versione = dato.get("version") if isinstance(dato, dict) else None
    return versione if isinstance(versione, str) and re.fullmatch(r"\d+(\.\d+){0,3}", versione) else None


VIE_CONSUMO = ("sfondo", "scheda")
CONTEGGIO_VIE_OGNI = 3600   # secondi: una riga di riepilogo all'ora nel registro
_conteggio_vie = {}
_inizio_conteggio_vie = time.time()


def conta_via(consumo, adesso=None):
    """Issue #6: conta i dati arrivati per account e per via; una volta all'ora
    scrive il riepilogo nel registro (consumi-vie) e riparte da zero."""
    global _inizio_conteggio_vie
    adesso = time.time() if adesso is None else adesso
    chiave = consumo["fonte"] + "|" + consumo["account"]
    vie = _conteggio_vie.setdefault(chiave, {})
    vie[consumo["via"]] = vie.get(consumo["via"], 0) + 1
    if adesso - _inizio_conteggio_vie < CONTEGGIO_VIE_OGNI:
        return None
    riepilogo = {chiave: dict(vie) for chiave, vie in _conteggio_vie.items()}
    registra("consumi-vie", minuti=round((adesso - _inizio_conteggio_vie) / 60), vie=riepilogo)
    _conteggio_vie.clear()
    _inizio_conteggio_vie = adesso
    return riepilogo


def leggi_consumi():
    try:
        dati = json.loads(FILE_CONSUMI.read_text(encoding="utf-8"))
        return dati if isinstance(dati, dict) else {}
    except (OSError, ValueError):
        return {}


def salva_consumo(dato):
    pulito = pulisci_consumo(dato)
    with _consumi_lock:
        dati = leggi_consumi()
        dati[pulito["fonte"] + "|" + pulito["account"]] = pulito
        CONFIG_FACCIA.mkdir(parents=True, exist_ok=True)
        temporaneo = FILE_CONSUMI.with_suffix(".tmp")
        temporaneo.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
        os.replace(temporaneo, FILE_CONSUMI)
        conta_via(pulito)


def consumo_claude_code():
    """Limiti ufficiali di Claude Code, salvati dalla barra di stato."""
    try:
        dato = json.loads(FILE_CLAUDE_CODE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    limiti = dato.get("limiti") or {}
    voci = []
    for chiave, nome in (("five_hour", "5 ore"), ("seven_day", "Settimana")):
        limite = limiti.get(chiave) or {}
        if limite.get("used_percentage") is not None:
            voci.append({"nome": nome, "percentuale": _numero(limite.get("used_percentage")),
                         "reset": _testo(limite.get("resets_at"), 40)})
    return {"fonte": "claude-code", "account": _testo(dato.get("account"), 60),
            "voci": voci, "saldo": None, "nota": None,
            "aggiornato": dato.get("aggiornato")}


def consumo_deepseek_api():
    credito = credito_deepseek()
    if not credito.get("saldo"):
        return None
    return {"fonte": "deepseek", "account": "API", "voci": [],
            "saldo": "%s %s" % (credito["saldo"], credito.get("valuta") or "USD"),
            "nota": None, "aggiornato": int(_credito["quando"])}


ORDINE_FONTI = {"claude-code": 0, "claude.ai": 0, "opencode-go": 1, "deepseek": 2}
CONSUMO_VECCHIO = 15 * 60   # issue #23: dopo 15 minuti senza aggiornamento il dato e' vecchio
ORGANIZZAZIONE_RE = re.compile(r"['’]s organi[sz]ation$", re.IGNORECASE)


def _chiave_account(nome):
    """Same key for the same account: Claude Code names the personal
    organisation "<email>'s Organization", the Chrome extension just "<email>"."""
    return ORGANIZZAZIONE_RE.sub("", (nome or "").strip()).strip().lower()


def _nome_account(nome):
    chiave = _chiave_account(nome)
    for originale, breve in NOMI_ACCOUNT.items():
        if _chiave_account(originale) == chiave:
            return breve
    return nome


def _istante_reset(reset):
    """Reset time in seconds since the epoch (number or ISO date), or None."""
    testo = str(reset or "").strip()
    if not testo:
        return None
    if testo.isdigit():
        return float(testo)
    try:
        from datetime import datetime
        return datetime.fromisoformat(testo.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _voce_attuale(voce, adesso):
    """A limit whose reset time has passed is back to 0% used, even if the
    last reading (maybe hours old) said otherwise."""
    istante = _istante_reset(voce.get("reset"))
    if istante is not None and istante <= adesso:
        return dict(voce, percentuale=0.0, reset="")
    return voce


def consumi():
    """Un blocco per account. Se lo stesso account arriva da due strade
    (barra di stato ed estensione, oppure API ed estensione) tengo il piu' recente."""
    candidati = list(leggi_consumi().values())
    for extra in (consumo_claude_code(), consumo_deepseek_api()):
        if extra:
            candidati.append(extra)
    scelti = {}
    for consumo in candidati:
        famiglia = "claude" if consumo.get("fonte") in ("claude-code", "claude.ai") else consumo.get("fonte")
        chiave = famiglia if famiglia == "deepseek" else famiglia + "|" + _chiave_account(consumo.get("account"))
        if chiave not in scelti or (consumo.get("aggiornato") or 0) > (scelti[chiave].get("aggiornato") or 0):
            scelti[chiave] = consumo
    adesso = time.time()
    elenco = []
    for consumo in scelti.values():
        consumo = dict(consumo)
        aggiornato = consumo.get("aggiornato") or 0
        consumo["vecchio"] = bool(aggiornato) and adesso - aggiornato > CONSUMO_VECCHIO
        consumo["account"] = _nome_account(consumo.get("account"))
        consumo["voci"] = [_voce_attuale(voce, adesso) for voce in consumo.get("voci") or []]
        elenco.append(consumo)
    return sorted(elenco, key=lambda v: (ORDINE_FONTI.get(v.get("fonte"), 9), (v.get("account") or "").lower()))


# nomi brevi per gli account (le organizzazioni personali hanno come nome l'email)
# tenuti fuori dal repository: ~/.config/faccia/nomi-account.json {"email": "nome breve"}
try:
    NOMI_ACCOUNT = json.loads((CONFIG_FACCIA / "nomi-account.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    NOMI_ACCOUNT = {}
AZIONI_PER_TE = {"decisione": "decisione", "conferma-server": "conferma sul server",
                 "accesso": "accesso"}
# un messaggio di un progetto senza sessione aperta resta in "Ti aspettano" al massimo
# 2 ore (un agente su un server non ha sessione sul Mac): dopo, chi l'ha mandato non c'e' piu'
SENZA_SESSIONE_MAX = 2 * 3600


# ------------------------------------------- avvisi dal calendario (M6)
# Eventi rossi dei prossimi 35 minuti: letti ogni 60 s in sottofondo (mai dentro attese(),
# che gira ogni 8 s e non deve aspettare la rete). Senza account collegati non legge niente.
# due fonti: la scheda di Google Calendar aperta (estensione, #70) e, se collegato, l'accesso Google (#69)
_fonte_pagina = modulo_calendario.FonteEstensione()
_diagnosi_calendario = {}   # account -> ultima volta registrata (una riga ogni 10 minuti)


def _account_calendario():
    account = modulo_calendario.leggi_configurazione()
    account.update(_fonte_pagina.account())
    return account


def _scarica_calendario(account, calendario, time_min, time_max):
    if calendario == modulo_calendario.PAGINA:
        return _fonte_pagina.scarica(account, calendario, time_min, time_max)
    return modulo_calendario.scarica_google(account, calendario, time_min, time_max)


def ricevi_calendario(dato, adesso=None):
    """Gli eventi della scheda del calendario: nel registro solo i conteggi, mai i titoli."""
    adesso = time.time() if adesso is None else adesso
    account = str((dato or {}).get("account") or "?")
    conteggi = _fonte_pagina.ricevi(account, (dato or {}).get("eventi"), adesso)
    prova = "colore_prova_ciro" in conteggi and account + "|prova" not in _diagnosi_calendario
    if prova:
        _diagnosi_calendario[account + "|prova"] = adesso
    if prova or adesso - _diagnosi_calendario.get(account, 0) > 600:
        _diagnosi_calendario[account] = adesso
        registra("calendario-pagina", account=account.split("@")[0][:3] + "…", **conteggi)
    return conteggi


_calendario = modulo_calendario.Lettore(_scarica_calendario, _account_calendario)
_eventi_calendario = []
_calendario_non_aggiornati = []


def giro_calendario(adesso=None):
    global _eventi_calendario, _calendario_non_aggiornati
    _eventi_calendario = _calendario.leggi(adesso)
    _calendario_non_aggiornati = _calendario.non_aggiornati(adesso)


def sorveglia_calendario():
    while True:
        try:
            giro_calendario()
        except Exception as errore:  # noqa: BLE001
            registra("errore-calendario", errore=repr(errore)[:300])
        time.sleep(60)


# Voce (#28): dalla T-30 e poi ogni 5 minuti finche' non lo confermi (#29: calendario_confermati).
AVVISO_CALENDARIO = 30 * 60
RIPETI_CALENDARIO = 5 * 60
_promemoria_calendario = {}      # chiave evento -> ultima volta detto
CONFERMA_DURA = 24 * 3600


def _file_confermati():
    return Path(modulo_cervello.CONTESTO).with_name("calendario-confermati.json")


def calendario_confermati(adesso=None):
    """{chiave: quando} delle conferme del giorno: restano dopo un riavvio (#29)."""
    adesso = time.time() if adesso is None else adesso
    try:
        dati = json.loads(_file_confermati().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in dati.items() if isinstance(v, (int, float)) and adesso - v < CONFERMA_DURA}


def conferma_calendario(chiave=None, adesso=None):
    """«lo gestisco» o il pulsante: niente piu' avvisi per quell'evento. Senza chiave: l'ultimo
    appuntamento detto a voce. False se non c'e' niente da confermare."""
    adesso = time.time() if adesso is None else adesso
    if chiave is None:
        detti = sorted(_promemoria_calendario.items(), key=lambda kv: kv[1])
        if not detti:
            return False
        chiave = detti[-1][0]
    if chiave not in {e["chiave"] for e in _eventi_calendario}:
        return False
    confermati = calendario_confermati(adesso)
    confermati[chiave] = adesso
    try:
        _file_confermati().write_text(json.dumps(confermati), encoding="utf-8")
    except OSError:
        pass
    _promemoria_calendario.pop(chiave, None)
    registra("calendario-confermato", evento=chiave.split("|")[0][:3] + "…")
    return True


def frase_calendario(voce):
    minuti = voce.get("minuti") or 0
    quando = t("tra un minuto") if minuti <= 1 else t("tra %d minuti") % minuti
    frase = t("Alle %s hai %s, %s. Dimmi «lo gestisco».") % (
        voce.get("ora") or "?", breve(_testo_parlabile(voce.get("testo"))), quando)
    return con_numero(frase, voce.get("numero"), "Appuntamento %s, ")


def giro_calendario_voce(voci, adesso=None):
    """Dice gli appuntamenti rossi da 30 minuti prima, poi ogni 5 minuti; mai quelli confermati."""
    adesso = time.time() if adesso is None else adesso
    eventi = [v for v in voci if v.get("tipo") == "calendario" and not v.get("non_aggiornato")]
    aperti = {v["calendario_id"] for v in eventi}
    for chiave in [k for k in _promemoria_calendario if k not in aperti]:
        del _promemoria_calendario[chiave]
    if in_pausa("calendario") or _cervello.silenzio():
        return   # in silenzio (#117) il promemoria parte al primo giro dopo la ripresa
    for voce in eventi:
        chiave = voce["calendario_id"]
        if voce["inizio"] - adesso > AVVISO_CALENDARIO:
            continue
        ultima = _promemoria_calendario.get(chiave)
        if ultima is not None and adesso - ultima < RIPETI_CALENDARIO:
            continue
        frase = frase_calendario(voce)
        _promemoria_calendario[chiave] = adesso
        _in_coda({"testo": frase, "da": "calendario", "progetto": "calendario", "quando": adesso,
                  "_al_via": lambda frase=frase: _cervello.annota_avviso("calendario", frase, domanda=False)})
        registra("calendario-avviso", evento=chiave.split("|")[0][:3] + "…", ripetuto=ultima is not None)


def voci_calendario(adesso=None):
    """Le righe di «Ti aspettano» per gli eventi rossi (voce e conferma: #28, #29)."""
    adesso = time.time() if adesso is None else adesso
    voci = []
    confermati = calendario_confermati(adesso)
    for evento in _eventi_calendario:
        if evento["inizio"] < adesso or evento["chiave"] in confermati:
            continue   # iniziato o confermato («lo gestisco»): non serve piu' l'avviso
        minuti = max(0, int((evento["inizio"] - adesso) // 60))
        voci.append({"progetto": "calendario", "tipo": "calendario", "a_voce": False,
                     "calendario_id": evento["chiave"], "account": evento["account"],
                     "calendario": evento["calendario"], "ora": time.strftime("%H:%M", time.localtime(evento["inizio"])),
                     "inizio": evento["inizio"], "minuti": minuti, "link": evento.get("link") or "",
                     "testo": (evento.get("titolo") or t("Appuntamento"))[:280], "secondi": 0})
    for account in _calendario_non_aggiornati:
        voci.append({"progetto": "calendario", "tipo": "calendario", "a_voce": False,
                     "calendario_id": "lettura|" + account, "account": account, "non_aggiornato": True,
                     "testo": t("Calendario non aggiornato: non riesco a leggerlo da 10 minuti."), "secondi": 0})
    return voci


def attese(sessioni=None):
    """Cosa aspetta l'utente: sessioni ferme su una sua risposta e
    messaggi della posta che chiedono una decisione, una conferma o un accesso."""
    elenco = []
    if sessioni is None:
        sessioni = modulo_cervello.leggi_sessioni() or []
    adesso_s = time.time()
    # quando ogni progetto si e' mosso l'ultima volta (cambio di stato della sessione)
    mossa = {}
    for sessione in sessioni:
        quando = adesso_s - int(sessione.get("da_secondi") or 0)
        progetto = sessione.get("progetto")
        mossa[progetto] = max(mossa.get(progetto, 0), quando)
    for sessione in sessioni:
        if not sessione.get("aspetta_utente"):
            continue
        # Ciro ha gia' mandato la tua risposta dopo che la sessione si e' fermata:
        # non la ripropone mentre la sessione la legge (torna se chiede di nuovo)
        ferma_dal = adesso_s - int(sessione.get("da_secondi") or 0)
        if _cervello.decisioni_mandate.get(sessione.get("progetto"), 0) > ferma_dal:
            continue
        testo = (sessione.get("domanda") or "").strip()
        a_voce = bool(testo)   # a voce solo le domande vere, non le righe di attesa
        if not testo:
            testo = "; ".join((sessione.get("attese_per_utente") or [])[:1]).strip()
        elenco.append({"progetto": sessione.get("progetto"), "tipo": "domanda", "a_voce": a_voce,
                       "testo": (testo or "aspetta una tua risposta")[:280],
                       "session_id": sessione.get("session_id"), "fermo": sessione.get("fermo") or "",
                       "secondi": int(sessione.get("da_secondi") or 0)})
    try:
        schede = domande.elenca()
    except Exception:  # noqa: BLE001
        schede = []
    con_scheda = {s.get("id") for s in schede}
    for scheda in schede:
        if scheda.get("stato") != "in-attesa":
            continue
        dal = float((scheda.get("storia") or [{}])[0].get("t") or adesso_s)
        elenco.append({"progetto": scheda.get("progetto"), "sessione": scheda.get("sessione"), "tipo": "decisione",
                       "testo": (scheda.get("domanda") or "")[:280],
                       "secondi": int(adesso_s - dal), "domanda_id": scheda.get("id"),
                       "canale": scheda.get("canale"), "fermo": fermo_scheda(scheda),
                       "opzioni": modulo_cervello.opzioni_per_voce(scheda),
                       "operazione": scheda.get("operazione"),
                       "nome_credenziale": nome_credenziale(scheda),
                       "dettaglio": frase_domanda(scheda)})
    try:
        uscita = subprocess.run([sys.executable, str(modulo_cervello.POSTA_SCRIPT), "elenco",
                                 "--casella", modulo_cervello.CASSELLA, "--json"],
                                capture_output=True, text=True, timeout=20)
        posta = json.loads(uscita.stdout or "[]")
    except Exception:  # noqa: BLE001
        posta = []
    adesso = time.time()
    for messaggio in posta if isinstance(posta, list) else []:
        tipo = AZIONI_PER_TE.get(messaggio.get("azione"))
        if not tipo or messaggio.get("id") in con_scheda or messaggio.get("domanda_id"):
            continue  # le domande strutturate le segue il loro registro
        try:
            from datetime import datetime
            inviato = datetime.fromisoformat(messaggio.get("data")).timestamp()
        except Exception:  # noqa: BLE001
            inviato = adesso
        secondi = int(adesso - inviato)
        progetto = messaggio.get("da")
        # gia' gestita: Ciro ha mandato la tua risposta a quel progetto dopo il
        # messaggio, oppure la sessione e' andata avanti (stato cambiato oltre
        # 45 s dopo il messaggio: le hai risposto direttamente)
        if _cervello.decisioni_mandate.get(progetto, 0) > inviato:
            continue
        if mossa.get(progetto, 0) > inviato + 45:
            continue
        if progetto not in mossa and secondi > SENZA_SESSIONE_MAX:
            continue  # vecchio e la sessione non e' aperta: non lo dico e non lo mostro
        elenco.append({"progetto": messaggio.get("da"), "tipo": tipo,
                       # dal testo con le sue righe: su una riga sola «Aspetta:» si perde, o si
                       # porta dietro quello che segue (#130)
                       "fermo": estrai_fermo(modulo_cervello.testo_messaggio(messaggio)),
                       "testo": (messaggio.get("oggetto") or "")[:280], "secondi": secondi,
                       # il corpo porta la domanda completa con le opzioni A/B/C
                       "dettaglio": modulo_cervello._inizio_testo(messaggio)[:3000]})
    for voce in _chat.aperte(adesso_s):
        elenco.append({"progetto": "chat", "tipo": "chat", "chat_id": voce["chiave"],
                       "account": voce.get("account"), "mittente": voce.get("nome"),
                       "diretto": voce.get("diretto"), "urgente": voce.get("urgente"),
                       "risposta": voce.get("risposta"), "motivo": voce.get("motivo"),
                       "testo": (voce.get("testo") or t("Messaggi non letti"))[:280], "a_voce": False,
                       "secondi": int(adesso_s - voce.get("visto", adesso_s))})
    for account, secondi in _chat.silenziosi(adesso_s).items():
        elenco.append({"progetto": "chat", "tipo": "chat", "chat_id": "lettura|" + account,
                       "account": account, "mittente": t("Scheda di Chat chiusa"),
                       "testo": t("Da %d min non arriva niente da questo profilo: riapri la scheda di Google Chat.")
                       % (secondi // 60),
                       "urgente": False, "a_voce": False, "secondi": secondi, "silenzioso": True})
    for account, secondi in _chat.letture_fallite(adesso_s).items():
        # zero messaggi e lettura fallita sono diversi: questa si vede nel pannello
        elenco.append({"progetto": "chat", "tipo": "chat", "chat_id": "lettura|" + account,
                       "account": account, "mittente": t("Lettura non riuscita"),
                       "testo": t("Non riesco a leggere i messaggi non letti: ricarica la scheda di Google Chat."),
                       "urgente": False, "a_voce": False, "secondi": secondi})
    # prima le domande che tengono fermo un cliente o un collega (#119), poi chi aspetta da
    # piu' tempo; i messaggi di Chat non urgenti in fondo
    elenco.sort(key=lambda v: (not v.get("fermo"), v.get("tipo") == "chat" and not v.get("urgente"), -v["secondi"]))
    # gli appuntamenti rossi in cima, il piu' vicino per primo (non si possono spostare)
    elenco = sorted(voci_calendario(adesso_s), key=lambda v: v.get("inizio") or float("inf")) + elenco
    elenco = togli_nascoste(elenco)
    numera(elenco)
    for voce in elenco:
        voce["chiave"] = chiave_numero(voce)   # per la × del pannello
    global _senza_voce   # righe solo per il pannello: «leggi»/«prossima» non le dicono (#154)
    _senza_voce = frozenset(v["chiave"] for v in elenco if v.get("a_voce") is False)   # un passo solo
    return elenco[:40]   # il pannello scorre (19/11/2026): prima 10, e i messaggi di Chat sparivano


_senza_voce = frozenset()   # chiavi delle righe che non si dicono a voce, dall'ultimo attese()


def fermo_scheda(scheda):
    """Chi e' fermo, dalla riga «Aspetta: …» del testo di una domanda strutturata."""
    return estrai_fermo("%s\n%s" % (scheda.get("bloccato") or "", scheda.get("contesto") or ""))


def chiave_numero(voce):
    if voce.get("chat_id"):
        return "chat|" + voce["chat_id"]   # stesso numero finche' la conversazione resta aperta
    if voce.get("calendario_id"):
        return "calendario|" + voce["calendario_id"]
    return voce.get("domanda_id") or _chiave(voce)


# «chiudi cinque» o la × del pannello: la voce sparisce finche' non cambia
# (un testo nuovo nella stessa chat, una nuova domanda della stessa sessione).
_nascoste_lock = threading.Lock()


def _file_nascoste():
    return Path(modulo_cervello.CONTESTO).with_name("nascoste.json")


def _impronta(voce):
    return voce.get("domanda_id") or (voce.get("testo") or "")[:280]


def togli_nascoste(elenco):
    with _nascoste_lock:
        try:
            nascoste = json.loads(_file_nascoste().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            nascoste = {}
        if not nascoste:
            return elenco
        tenute, restano = [], {}
        for voce in elenco:
            chiave = chiave_numero(voce)
            if chiave in nascoste and nascoste[chiave] == _impronta(voce):
                restano[chiave] = nascoste[chiave]
                continue
            tenute.append(voce)
        if restano != nascoste:   # cambiate o sparite: non piu' nascoste
            try:
                _file_nascoste().write_text(json.dumps(restano, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
        return tenute


def nascondi(chiave):
    """Toglie dal pannello la voce con questa chiave. Ritorna la voce (o None)."""
    voce = next((v for v in attese() if chiave_numero(v) == chiave), None)
    if voce is None:
        return None
    if voce.get("chat_id") and not str(voce["chat_id"]).startswith("lettura|"):
        _chat.chiudi(voce["chat_id"])   # Chat: come «letto il …»
        return voce
    with _nascoste_lock:
        try:
            nascoste = json.loads(_file_nascoste().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            nascoste = {}
        nascoste[chiave] = _impronta(voce)
        try:
            _file_nascoste().write_text(json.dumps(nascoste, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    registra("nascosta", chiave=chiave[:120])
    return voce


def numera(elenco):
    """Ogni domanda aperta ha il suo numero («domanda tre»): lo stesso finche' resta aperta."""
    numeri = _cervello.numeri
    for voce in elenco:
        # la frase completa la salva chi la dice (avvisi, domande); qui solo una di riserva
        riserva = t("Da %s: %s") % (voce.get("progetto") or t("una sessione"), _testo_parlabile(voce.get("testo")))
        voce["numero"] = numeri.numero(chiave_numero(voce), predefinite={"frase": riserva},
                                       progetto=voce.get("progetto"), domanda_id=voce.get("domanda_id"),
                                       testo=(voce.get("testo") or "")[:280] or None)
    numeri.allinea({chiave_numero(v) for v in elenco})


def materiale_domanda(chiave):
    """Il testo intero da cui nasce una domanda, per «3 spiega» (#116): l'ultimo messaggio della
    sessione, la domanda strutturata con contesto e opzioni, o il corpo del messaggio di posta."""
    voce = next((v for v in attese() if v.get("chiave") == chiave), None)
    if voce is None:
        return ""
    if voce.get("session_id"):
        return modulo_cervello.messaggio_sessione(voce["session_id"])
    if not voce.get("domanda_id"):
        return voce.get("dettaglio") or ""
    try:
        scheda = domande.leggi(voce["domanda_id"])
    except Exception:  # noqa: BLE001
        return voce.get("dettaglio") or ""
    righe = [scheda.get("oggetto"), scheda.get("contesto"), scheda.get("domanda")]
    opzioni, dette = scheda.get("opzioni") or {}, modulo_cervello.opzioni_per_voce(scheda)
    if dette != opzioni:   # deploy di prova: si spiegano le lettere che Ciro accetta, non quelle scritte (#131)
        righe.append("Le risposte possibili sono solo queste, anche se il testo sopra usa altre lettere:")
        dette["A"] = "%s: %s" % (dette["A"], opzioni[scheda["raccomanda"]])
    righe += ["%s) %s" % (lettera, testo) for lettera, testo in dette.items()]
    if scheda.get("raccomanda") and dette == opzioni:
        righe.append("La sessione consiglia: %s" % scheda["raccomanda"])
    if scheda.get("bloccato"):
        righe.append("Fermo finche' non arriva la risposta: %s" % scheda["bloccato"])
    return "\n".join(str(r) for r in righe if r)


PASSANO_IN_SILENZIO = ("silenzio", "collaudo")   # «Riattivo gli avvisi?» e la calibrazione


def controlla_silenzio(chiavi):
    """La domanda spiegata si e' chiusa senza passare da Ciro (risposta nel terminale): lui
    chiede una volta sola se riattivare gli avvisi, per non restare zitto per sempre (#117)."""
    stato = _cervello.silenzio()
    if not stato or stato.get("chiesto") or stato.get("chiave") in chiavi \
            or time.time() - float(stato.get("dal") or 0) < 20:
        return
    _in_coda({"testo": _cervello.chiedi_riattiva(subito=False), "da": "silenzio", "numero": RIATTIVO})


def segna_viste(numeri):
    """«3,5»: le domande che la pagina sta mostrando. Valgono come dette (#115): «3 S» parte
    subito. Un numero liberato riposa 5 minuti, quindi non puo' indicare un'altra domanda."""
    for numero in str(numeri or "")[:200].split(","):
        voce = _cervello.numeri.cerca(int(numero)) if numero.isascii() and numero.isdigit() and len(numero) < 4 else None
        if voce and not str(voce["chiave"]).startswith(("chat|", "calendario|")):
            _cervello.numeri.segna_detta(voce["chiave"])


def con_numero(frase, numero, parola="Domanda %s, "):
    """«Da alpha: ...» -> «Domanda tre, da alpha: ...» (o «Messaggio tre, ...»)."""
    if not numero:
        return frase
    return t(parola) % numeri_parlati.parola(numero, lingua()) + frase[:1].lower() + frase[1:]


# ----------------------------------------------- avvisi spontanei di Ciro
# Ogni 8 secondi guarda "Ti aspettano": quando compare una domanda nuova di una
# sessione o un messaggio che chiede una decisione, la fa dire a Ciro subito.
_visti = None


def _chiave(voce):
    return "%s|%s|%s" % (voce.get("progetto"), voce.get("tipo"), voce.get("testo"))


# #79: Ciro non legge mai link, percorsi, e-mail, ID o hash; il testo completo resta nel pannello.
_TLD = r"(?:com|net|org|it|ai|io|dev|app|co|eu|info|me|so|sh|ly|gg|tv|xyz|cloud|tech|site)"
_LINK_MD = re.compile(r"\[([^\]]*)\]\(\s*(?:https?://|www\.)[^)\s]*\s*\)", re.I)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_CODA_LINK = r"[^\s<>()\[\]\"']*[^\s<>()\[\]\"'.,;:!?]"   # la punteggiatura dopo il link resta alla frase
_LINK = re.compile(r"(?:https?://|www\.)%s|(?<![\w@.-])(?:[a-z0-9-]+\.)+%s(?::\d+)?(?:/(?:%s)?)?(?![\w-])"
                   % (_CODA_LINK, _TLD, _CODA_LINK), re.I)
_PERCORSO = re.compile(r"~/\S*|(?<![\w.~/])/[\w.@-]+(?:/[\w.@-]+)+/?")   # «/connect» resta: un comando
_ID = re.compile(r"\b(?=[0-9a-f-]*\d)(?=[0-9a-f-]*[a-f])[0-9a-f]{7,}(?:-[0-9a-f]{4,})*\b", re.I)


def senza_link(testo):
    """Toglie link, percorsi, e-mail, ID e hash. Al posto del primo link dice una volta
    «link nel pannello»; i link Markdown lasciano il loro testo."""
    segno = "\0"
    testo = (testo or "").replace(segno, " ")
    testo = _LINK_MD.sub(lambda m: (m.group(1) + " " + segno) if m.group(1).strip() else segno, testo)
    testo = _EMAIL.sub(" ", testo)
    testo = _LINK.sub(segno, testo)
    testo = _PERCORSO.sub(" ", testo)
    testo = _ID.sub(" ", testo)
    testo = re.sub(r"[(<\[]\s*(\0?)\s*[)>\]]", lambda m: m.group(1) or " ", testo)   # parentesi rimaste vuote
    testo = re.sub(r"\b(?:link|url|indirizzo)\s*:?\s*(?=\0)", "", testo, flags=re.I)
    testo = testo.replace(segno, " %s " % t("link nel pannello"), 1).replace(segno, " ")
    testo = re.sub(r"\s+", " ", testo)
    testo = re.sub(r"\s+([,.;:!?])", r"\1", testo)
    return re.sub(r"([,;:])(?:\s*[,;:.])+", r"\1", testo).strip()


PAROLE_RIASSUNTO = 40   # domanda lunga riassunta dal modello: la domanda (15) e le opzioni (5 parole l'una)
PAROLE_AVVISO = 20   # oltre, il dettaglio di un avviso lo riassume il modello
PAROLE_FRASE = 25    # un avviso detto a voce, cornice compresa («Da <progetto>: … Come rispondo?»)


def breve(testo, parole=PAROLE_AVVISO):
    """Al massimo `parole` parole. Taglia alla fine di una frase (tiene l'ultima domanda,
    se c'e', con le frasi prima che ci stanno); se no tra due parole, mai a meta' parola."""
    testo = " ".join((testo or "").split())
    if len(testo.split()) <= parole:
        return testo
    frasi = re.split(r"(?<=[.!?])\s+", testo)
    domande = [i for i, frase in enumerate(frasi) if frase.endswith("?")]
    fine = domande[-1] if domande else None
    if fine is not None and len(frasi[fine].split()) <= parole:
        tenute = [frasi[fine]]
        for frase in reversed(frasi[:fine]):
            if len(" ".join([frase] + tenute).split()) > parole:
                break
            tenute.insert(0, frase)
        return " ".join(tenute)
    tenute = []
    for frase in frasi:
        if len(" ".join(tenute + [frase]).split()) > parole:
            break
        tenute.append(frase)
    if tenute:
        return " ".join(tenute)
    return " ".join(testo.split()[:parole]).rstrip(",;:")


def _dentro(cornice, argomenti, testo):
    """La cornice con il testo accorciato: in tutto al massimo PAROLE_FRASE parole (il testo almeno 8)."""
    vuota = cornice % (tuple(argomenti) + ("",))
    return cornice % (tuple(argomenti) + (breve(testo, max(8, PAROLE_FRASE - len(vuota.split()))),))


def _testo_parlabile(testo):
    """Toglie percorsi di file, link e riferimenti ai messaggi: non si leggono a voce."""
    testo = re.sub(r"\(\s*messaggio:[^)]*\)?", " ", testo or "", flags=re.I)
    testo = senza_link(modulo_cervello.SEGRETO_RE.sub(" ", testo))
    testo = re.sub(r"^\s*(?:%s),?\s*(che\s+)?(deve|devi)\s+" % NOMI_UTENTE_RE, "", testo, flags=re.I)
    testo = re.sub(r"\s+", " ", testo).strip(" .,;:")
    return testo[:1].upper() + testo[1:]


_ultimo_avviso = {}   # progetto -> ora dell'ultimo avviso detto


def _senza_doppio_punto(frase):
    """«Approvi?. Come rispondo?» -> «Approvi? Come rispondo?»"""
    return re.sub(r"([?!])\.(?=\s|$)", r"\1", frase)


def _con_fermo(frase, fermo):
    """«Urgente, aspetta Rossi. Domanda tre, da alpha: …» (#119)"""
    return t("Urgente, aspetta %s. %s") % (breve(_testo_parlabile(fermo), 6), frase) if fermo else frase


def _frase_avviso(voce):
    return _senza_doppio_punto(_frase_avviso_grezza(voce))


def _frase_avviso_grezza(voce):
    progetto = voce.get("progetto") or t("una sessione")
    testo = _testo_parlabile(voce.get("testo"))
    if voce.get("tipo") == "domanda":
        return _dentro(t("Da %s: %s. Come rispondo?"), (progetto,), senza_dettagli(testo))
    serve = t("Da %s, serve una %s: %s. Come rispondo?")
    dettaglio = _testo_parlabile(voce.get("dettaglio") or "")
    if len(dettaglio.split()) > PAROLE_AVVISO:  # lunga: la riassume il modello (domanda + opzioni)
        riassunto = breve(_testo_parlabile(modulo_cervello.domanda_per_voce(dettaglio)), PAROLE_RIASSUNTO)
        if riassunto:
            return t("Da %s: %s. Come rispondo?") % (progetto, riassunto)
    elif dettaglio:
        return _dentro(serve, (progetto, t(voce.get("tipo") or "")), dettaglio)
    return _dentro(serve, (progetto, t(voce.get("tipo") or "")), testo)


# -------------------------------------------------------------- Google Chat
# L'estensione «Ciro Agente» manda i non letti di ogni profilo; solo i messaggi
# diretti vanno al modello per l'urgenza. Ciro dice quelli urgenti che aspettano
# una risposta e li ricorda ogni 15 minuti finche' restano non letti.
# accanto al contesto di Ciro (~/.config/faccia): un Ciro di prova ha il suo
_chat = modulo_chat.Chat(lambda: Path(modulo_cervello.CONTESTO).with_name("chat.json"))
_promemoria_chat = {}   # chiave -> ultima volta che Ciro l'ha detto
_frasi_chat = []        # le ultime frasi di Chat dette: il loro testo non va nel registro (impostazione)


def _chiedi_urgenza(prompt):
    uscita, _, codice = modulo_cervello.chiedi_modello(prompt, 8)
    return uscita if codice == 0 else ""


def _giudica(voci):
    for voce in voci:
        if voce.get("diretto"):
            _chat.imposta_urgenza(voce["chiave"], modulo_chat.valuta_urgenza(
                voce, _chiedi_urgenza, inglese=lingua() == "en"))


def ricevi_chat(dato, in_sottofondo=True):
    if dato.get("conversazioni") is None:   # l'elenco non e' nella pagina: solo conteggi, per capire dove sta
        if (dato.get("diagnosi") or {}).get("cornice") != "interna":
            # lettura fallita, non «zero messaggi» (le cornici di Chat dentro Gmail non hanno l'elenco: normale)
            _chat.lettura_fallita(dato.get("account"))
        try:
            file_diagnosi = Path(modulo_cervello.CONTESTO).with_name("chat-diagnosi.json")
            vecchie = json.loads(file_diagnosi.read_text(encoding="utf-8")) if file_diagnosi.exists() else []
            vecchie = (vecchie + [dict(dato.get("diagnosi") or {}, ora=time.strftime("%H:%M:%S"))])[-30:]
            file_diagnosi.write_text(json.dumps(vecchie, ensure_ascii=False, indent=1), encoding="utf-8")
        except (OSError, ValueError):
            pass
        return
    nuove = _chat.aggiorna(dato.get("account"), dato.get("conversazioni") or [])
    if not nuove or not modulo_cervello.leggi_impostazioni().get("chat_al_modello", True):
        return   # impostazione spenta: nessun messaggio al modello, restano nel pannello
    if in_sottofondo:
        threading.Thread(target=_giudica, args=(nuove,), daemon=True).start()
    else:
        _giudica(nuove)


def testo_per_registro(testo):
    """Una frase di Chat detta da Ciro: nel registro solo se l'impostazione lo permette."""
    pulito = (testo or "").strip()
    if len(pulito) >= 8 and any(pulito in frase or frase in pulito for frase in _frasi_chat):
        return "[messaggio di Google Chat: testo non registrato]"
    return testo


def giro_chat(adesso=None):
    """Dice i messaggi urgenti che aspettano una risposta; li ricorda ogni 15 minuti."""
    adesso = time.time() if adesso is None else adesso
    voci = [v for v in attese() if v.get("tipo") == "chat"]
    aperte = {v["chat_id"] for v in voci}
    for chiave in [k for k in _promemoria_chat if k not in aperte]:
        del _promemoria_chat[chiave]
    if in_pausa("chat") or _cervello.silenzio():
        return
    for voce in voci:
        if not (voce.get("urgente") and voce.get("risposta")):
            continue
        ultima = _promemoria_chat.get(voce["chat_id"])
        if ultima is not None and adesso - ultima < modulo_chat.PROMEMORIA:
            continue
        testo = _testo_parlabile(voce.get("testo"))
        numero = numeri_parlati.parola(voce.get("numero") or 0, lingua())
        if ultima is None:
            frase = con_numero(_senza_doppio_punto(_dentro(t("Da %s: %s. Come rispondo?"),
                                                           (voce.get("mittente") or "?",), testo)),
                               voce.get("numero"), "Messaggio %s, ")
        else:
            frase = _senza_doppio_punto(_dentro(t("Ti ricordo il messaggio %s, da %s: %s."),
                                                (numero, voce.get("mittente") or "?"), testo))
        _promemoria_chat[voce["chat_id"]] = adesso
        _in_coda({"testo": frase, "da": "chat", "progetto": "chat", "quando": adesso,
                  "_al_via": lambda frase=frase: _cervello.annota_avviso("chat", frase, domanda=False)})
        if modulo_cervello.leggi_impostazioni().get("chat_nel_registro"):
            registra("chat-avviso", testo=frase)
        else:
            _frasi_chat.append(frase)
            del _frasi_chat[:-20]
            registra("chat-avviso", chat_id=voce["chat_id"].split("|")[0] + "|…", promemoria=ultima is not None)


# #118: a voce subito solo cio' che tiene fermo qualcuno; le altre domande insieme, una volta
# ogni ora. La stessa domanda non si dice due volte: gli annunci fatti stanno su file, cosi'
# un riavvio o una voce che sparisce e torna non la ripetono.
RIPETUTA = 15 * 60       # stessa domanda, sessione ripartita e rifermata entro questo tempo: gia' detta
MEMORIA_ANNUNCI = 24 * 3600
NOMINATE = 6             # oltre, «e altre N»


def avvisi_ogni():
    """Minuti tra un annuncio e l'altro delle domande non urgenti; 0 = subito, una per una."""
    try:
        return max(0, int(modulo_cervello.leggi_impostazioni().get("avvisi_ogni") or 0))
    except (TypeError, ValueError):
        return 0


def _file_annunci():
    return Path(modulo_cervello.CONTESTO).with_name("annunci.json")


def leggi_annunci():
    try:
        dati = json.loads(_file_annunci().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        dati = {}
    dati = dati if isinstance(dati, dict) else {}
    return {"ultimo": float(dati.get("ultimo") or 0), "detti": dict(dati.get("detti") or {})}


def scrivi_annunci(dati, adesso):
    dati["detti"] = {k: t_ for k, t_ in dati["detti"].items() if adesso - t_ < MEMORIA_ANNUNCI}
    provvisorio = _file_annunci().with_suffix(".tmp")
    try:
        provvisorio.write_text(json.dumps(dati, ensure_ascii=False), encoding="utf-8")
        provvisorio.replace(_file_annunci())
    except OSError:
        pass


def segna_annunciate(chiavi, adesso=None):
    adesso = time.time() if adesso is None else adesso
    with _annunci_lock:
        dati = leggi_annunci()
        dati["detti"].update({chiave: adesso for chiave in chiavi})
        scrivi_annunci(dati, adesso)


def gia_annunciata(voce, detti, adesso):
    detta = detti.get(chiave_numero(voce))
    if detta is None:
        return False
    # la stessa frase chiesta di nuovo piu' tardi («Procedo?») e' una domanda nuova
    return detta >= adesso - (voce.get("secondi") or 0) or adesso - detta < RIPETUTA


def alla_pagina():
    """Le domande gia' date alla pagina e non ancora cominciate dalla voce."""
    with _coda_lock:
        messaggi = [c["messaggio"] for c in _consegnati.values()]
    return {chiave for m in messaggi for chiave in m.get("_chiavi") or m.get("chiavi") or ()}


def in_volo(con_trattenute=True):
    """Le domande il cui annuncio e' in coda o gia' alla pagina, ma non ancora cominciato; con
    con_trattenute anche quelle che aspettano la risposta alla domanda letta (#154)."""
    with _coda_lock:
        messaggi = _coda + [c["messaggio"] for c in _consegnati.values()] + (_trattenute if con_trattenute else [])
    return {chiave for m in messaggi for chiave in m.get("_chiavi") or m.get("chiavi") or ()}


def giro_gruppo(voci, adesso=None):
    """Una volta ogni ora mette in coda le domande mai dette, tutte insieme."""
    with _annunci_lock:
        _giro_gruppo(voci, time.time() if adesso is None else adesso)


def _giro_gruppo(voci, adesso):
    ogni = avvisi_ogni()
    if not ogni or _cervello.silenzio():
        return
    dati = leggi_annunci()
    if dati["ultimo"] and 0 <= adesso - dati["ultimo"] < ogni * 60:
        return
    primo, dati["ultimo"] = not dati["ultimo"], adesso
    altrove = in_volo()   # un'urgente che sta per essere detta da sola, o un elenco non ancora cominciato
    nuove = [] if primo else [v for v in voci if v.get("tipo") not in ("chat", "calendario")
                              and v.get("a_voce") is not False and not in_pausa(v.get("progetto"))
                              and chiave_numero(v) not in altrove
                              and not gia_annunciata(v, dati["detti"], adesso)]
    scrivi_annunci(dati, adesso)   # dette lo diventano quando la voce comincia (#132)
    if not nuove:
        return
    chiavi = [chiave_numero(v) for v in nuove]
    with _coda_lock:   # la pagina dormiva: un annuncio solo, con tutte
        for vecchia in [m for m in _coda if m.get("da") == "raggruppate"]:
            chiavi = vecchia["chiavi"] + [c for c in chiavi if c not in vecchia["chiavi"]]
            _coda.remove(vecchia)
        _coda.append({"testo": "", "da": "raggruppate", "chiavi": chiavi, "quando": adesso})
    registra("avviso-orario", domande=len(chiavi))


# «numero» di una frase che nomina piu' domande insieme: quando la voce la comincia, la pagina lo
# dice a /api/sentita e le domande lette prima non contano piu' come «l'ultima sentita» (#128)
NESSUNA_DOMANDA = 0
RIATTIVO = -1   # «Riattivo gli avvisi?»: il tempo per rispondere parte quando la voce lo dice (#129)


CONSEGNATO_MAX = 10 * 60   # oltre, la pagina l'ha perso (chiusa, ricaricata): la domanda si ridice


def messaggi_per_la_pagina():
    """I messaggi da dire adesso. Restano in _consegnati finche' la voce non li comincia: solo
    allora una domanda vale come annunciata e sentita (#132)."""
    with _annunci_lock:
        zitto = _cervello.silenzio()   # #117: gli avvisi aspettano in coda
        with _coda_lock:
            persi = [k for k, c in _consegnati.items() if time.time() - c["quando"] > CONSEGNATO_MAX]
            persi = [_consegnati.pop(k)["messaggio"] for k in persi]
        # una domanda, o «Riattivo gli avvisi?»: senza, Ciro resterebbe zitto (#138)
        _rimetti_in_coda([m for m in persi if m.get("_chiavi") or m.get("da") == "silenzio"])
        with _coda_lock:
            presi = [m for m in _coda if not zitto or m.get("da") in PASSANO_IN_SILENZIO]
            _coda[:] = [m for m in _coda if not any(m is p for p in presi)]
        presi = trattieni_mentre_aspetta(presi)
        pronti = filtra_coda(presi) if presi else []
        if not zitto and _cervello.silenzio():   # «3 spiega» e' arrivato mentre li preparavo
            fermi = [m for m in pronti if m.get("da") not in PASSANO_IN_SILENZIO]
            pronti = [m for m in pronti if not any(m is f for f in fermi)]
            _rimetti_in_coda(fermi)
        usciti = []
        with _coda_lock:
            adesso = time.time()
            for messaggio in pronti:
                identificativo = uuid.uuid4().hex[:12]
                _consegnati[identificativo] = {"messaggio": messaggio, "quando": adesso}
                usciti.append(dict({k: v for k, v in messaggio.items() if not k.startswith("_")},
                                   id=identificativo, passa=messaggio.get("da") in PASSANO_IN_SILENZIO))
    return usciti


_trattenute_viste = set()   # domande trattenute gia' guardate: un'urgente si annuncia una volta sola
_trattenute = []   # domande che aspettano la risposta a quella letta: fuori da _coda, non ne riempiono i posti


def _e_domanda(messaggio):
    return messaggio.get("tipo") == "domanda" or messaggio.get("da") in ("avvisi", "raggruppate")


def _trattenibile(messaggio):
    """Una domanda che puo' aspettare: non il permesso di un hook, che scade in un minuto."""
    if not _e_domanda(messaggio):
        return False
    if messaggio.get("domanda_id"):
        try:
            return domande.leggi(messaggio["domanda_id"]).get("canale") != "hook"
        except Exception:  # noqa: BLE001
            return True
    return True


def trattieni_mentre_aspetta(presi):
    """#154: una domanda alla volta. Finche' Ciro aspetta la risposta a quella letta, le altre domande
    restano in coda (il pannello le mostra subito); un'urgente si annuncia con una riga sola."""
    if not _cervello.attende_risposta():
        with _coda_lock:   # risposto, o «prossima», o passati 2 minuti: tornano davanti
            tornano, _trattenute[:] = list(_trattenute), []
        if tornano and _cervello.silenzio():   # «3 spiega»: aspettano in coda come gli altri avvisi
            _rimetti_in_coda(tornano)
            return presi
        return tornano + presi
    trattenute = [m for m in presi if _trattenibile(m)]
    if not trattenute:
        return presi
    with _coda_lock:   # non in _coda: i suoi limiti restano per gli avvisi nuovi (#153)
        _trattenute.extend(o for m in trattenute for o in m.get("_originali") or [m])
        del _trattenute[:-50]
    presi = [m for m in presi if not any(m is r for r in trattenute)]
    nuove = {c for m in trattenute for c in m.get("_chiavi") or m.get("chiavi") or ()} - _trattenute_viste
    if not nuove:
        return presi
    try:
        fermi = {v.get("chiave"): v for v in attese() if v.get("fermo")}
    except Exception:  # noqa: BLE001
        fermi = {}
    for messaggio in trattenute:
        urgenti = [c for c in messaggio.get("_chiavi") or messaggio.get("chiavi") or () if c in fermi and c in nuove]
        if urgenti:
            progetto = fermi[urgenti[0]].get("progetto") or t("una sessione")
            presi.append({"testo": t("È arrivata una domanda urgente da %s. Di' «prossima» per sentirla.") % progetto,
                          "da": "urgente-in-attesa", "quando": time.time()})
    _trattenute_viste.update(nuove)
    return presi


def _rimetti_in_coda(messaggi):
    """Davanti agli altri, come erano prima di filtra_coda: si ricontrollano quando ripartono."""
    originali = [o for m in messaggi for o in m.get("_originali") or [m]]
    with _coda_lock:
        _coda[:0] = [o for o in originali if not any(o is m for m in _coda)]


def rimetti(identificativi):
    """La pagina ridà gli avvisi che non ha cominciato a dire (silenzio, o Ciro spento)."""
    with _annunci_lock:
        with _coda_lock:
            tornati = [_consegnati.pop(str(i), None) for i in (identificativi or [])[:50]]
        _rimetti_in_coda([c["messaggio"] for c in tornati if c])


_cominciate = []   # (arrivata, numero, id) da /api/sentita, non ancora applicate (#158)
_cominciate_lock = threading.Lock()


def registra_cominciata(numero, identificativo=None, arrivata=None):
    """Annota l'ora d'arrivo di /api/sentita prima di aspettare il cervello (#158)."""
    with _cominciate_lock:
        _cominciate.append((time.time() if arrivata is None else arrivata, numero, identificativo))


def applica_cominciate(fino_a=None):
    """Applica in ordine d'arrivo le voci cominciate arrivate entro fino_a (tutte se None).
    Chi chiama tiene _cervello_lock e _annunci_lock (#158): una risposta arrivata dopo l'inizio
    di una domanda la trova gia' segnata come sentita, anche se ha preso il cervello per prima."""
    with _cominciate_lock:
        pronte = sorted((c for c in _cominciate if fino_a is None or c[0] <= fino_a), key=lambda c: c[0])
        _cominciate[:] = [c for c in _cominciate if not (fino_a is None or c[0] <= fino_a)]
    for arrivata, numero, identificativo in pronte:
        _applica_cominciata(numero, identificativo, arrivata)


def voce_cominciata(numero, identificativo=None, arrivata=None):
    """La pagina ha cominciato a dire questo messaggio: da adesso vale come detto.
    Tutto in un passo (#139): giro_gruppo non vede la domanda ne' in volo ne' annunciata, e il
    cervello non cambia stato mentre pensa a una risposta. Ordine dei lucchetti: cervello,
    annunci, coda (come /api/cervello). L'ora che conta e' quella d'arrivo (#158)."""
    registra_cominciata(numero, identificativo, arrivata)
    with _cervello_lock, _annunci_lock:
        applica_cominciate()


def _applica_cominciata(numero, identificativo, arrivata):
    """Una voce cominciata: la toglie dalle consegnate e segna la domanda come sentita."""
    with _coda_lock:
        consegnato = _consegnati.pop(str(identificativo), None) if identificativo else None
    if consegnato and consegnato["messaggio"].get("_al_via"):
        consegnato["messaggio"]["_al_via"]()
    if not isinstance(numero, int) or isinstance(numero, bool):
        return
    if numero == NESSUNA_DOMANDA:
        _cervello.dimentica_sentite()
    elif numero == RIATTIVO:
        _cervello.riattiva_detta()
    else:   # con l'ora di consegna: partito prima di «3 spiega» non cambia la risposta (#139)
        _cervello.segna_sentita(numero, consegnato["quando"] if consegnato else None, arrivata)


def risposta_cervello(testo, dato, arrivato):
    """Una frase detta a Ciro. arrivato: quando la richiesta e' arrivata, prima di aspettare il
    cervello (#158). Prima si applicano le voci cominciate arrivate prima di lei, poi l'inizio
    della frase si conta da arrivato, non da quando il cervello si libera."""
    with _cervello_lock:
        with _annunci_lock:
            applica_cominciate(arrivato)
        _cervello.ultimo_livello = dato.get("livello")
        _cervello.ultime_pause = dato.get("pause")
        parlato = dato.get("parlato")   # secondi da quando hai cominciato a parlare (#136)
        if isinstance(parlato, (int, float)) and not isinstance(parlato, bool):
            _cervello.inizio_frase = arrivato - min(max(float(parlato), 0.0), 60.0)
        esito = _cervello.chiedi(testo)
        if _cervello.da_imparare:   # una correzione: l'audio capito male va nel banco
            impara_audio(_cervello.da_imparare)
            _cervello.da_imparare = None
    return esito


def frase_gruppo(chiavi, voci):
    """Il messaggio da dire adesso con le domande ancora aperte (None se non ce ne sono piu')."""
    aperte = [v for v in voci if v.get("chiave") in chiavi]
    if not aperte:
        return None
    if len(aperte) == 1:   # una sola: si dice intera, e si puo' rispondere subito
        voce = aperte[0]
        messaggio = {"da": "raggruppate", "numero": voce.get("numero"), "progetto": voce.get("progetto"),
                     "quando": time.time()}
        if voce.get("domanda_id"):
            return _messaggio_domanda(domande.leggi(voce["domanda_id"]))
        frase = _frase_avviso(voce)
        _cervello.numeri.numero(voce["chiave"], frase=frase)
        frase = con_numero(frase, voce.get("numero"))
        return dict(messaggio, testo=frase, _chiavi=[voce["chiave"]],
                    _al_via=lambda: _domanda_detta(voce["chiave"], voce, frase))
    elenco = "; ".join("%s %s, %s" % (t("la"), numeri_parlati.parola(v["numero"], lingua()),
                                      v.get("progetto") or t("una sessione")) for v in aperte[:NOMINATE])
    if len(aperte) > NOMINATE:
        elenco += t(" e altre %d") % (len(aperte) - NOMINATE)
    frase = t("%d domande ti aspettano: %s. Per sentirne una, di' «domanda» e il numero.") % (len(aperte), elenco)
    chiavi = [v["chiave"] for v in aperte]
    return {"testo": frase, "da": "raggruppate", "numero": NESSUNA_DOMANDA, "quando": time.time(),
            "_chiavi": chiavi, "_al_via": lambda: _elenco_detto(chiavi, frase)}


def _domanda_detta(chiave, voce, frase):
    """La voce ha cominciato questa domanda: e' annunciata, e le si puo' rispondere."""
    segna_annunciate([chiave])
    _cervello.numeri.segna_detta(chiave)
    _cervello.annota_avviso(voce.get("progetto"), frase, domanda=voce.get("tipo") in ("domanda", "decisione"))


def _elenco_detto(chiavi, frase):
    """La voce ha cominciato una frase con piu' domande: un «sì» adesso non va a nessuna."""
    segna_annunciate(chiavi)
    _cervello.annota_avviso(None, frase, domanda=False)
    _cervello.dimentica_sentite()


def giro_avvisi():
    """Un giro: dice le domande nuove delle sessioni e della posta."""
    global _visti
    voci = attese()
    chiavi = {_chiave(v): v for v in voci}
    controlla_silenzio({v.get("chiave") for v in voci})
    if _visti is None:
        _visti = set(chiavi)  # all'avvio: quelle gia' presenti le dice se glielo chiedi
    adesso, detti = time.time(), leggi_annunci()["detti"]
    for chiave, voce in chiavi.items():
        if chiave in _visti or voce.get("domanda_id"):
            continue  # le domande strutturate le annuncia sorveglia_domande
        if voce.get("a_voce") is False:
            continue  # una riga di attesa, non una domanda: resta solo nel pannello
        progetto = voce.get("progetto")
        if in_pausa(progetto):
            _in_pausa.append(progetto)
            segna_annunciate([chiave_numero(voce)])   # la nomina la frase di ripresa
            continue
        if avvisi_ogni() and not voce.get("fermo"):
            continue  # la dice giro_gruppo, insieme alle altre
        if gia_annunciata(voce, detti, adesso) or chiave_numero(voce) in in_volo():
            continue
        if time.time() - _ultimo_avviso.get(progetto, 0) < 90:
            continue  # stessa sessione appena annunciata (sessione e posta insieme)
        _ultimo_avviso[progetto] = time.time()
        frase = _frase_avviso(voce)
        _cervello.numeri.numero(chiave_numero(voce), frase=frase)
        frase = _con_fermo(con_numero(frase, voce.get("numero")), voce.get("fermo"))
        with _coda_lock:
            if len(_coda) < 10:
                _coda.append({"testo": frase, "da": "avvisi", "chiave": chiave, "numero": voce.get("numero"),
                              "progetto": progetto, "quando": time.time(), "_chiavi": [chiave_numero(voce)],
                              "_al_via": lambda voce=voce, frase=frase: _domanda_detta(chiave_numero(voce), voce, frase)})
        registra("avviso", testo=frase)
    _visti = set(chiavi)
    giro_gruppo(voci)
    giro_chat()
    giro_calendario_voce(voci)


def sorveglia_attese():
    while True:
        try:
            giro_avvisi()
        except Exception as errore:  # noqa: BLE001
            registra("errore-avvisi", errore=repr(errore)[:300])
        time.sleep(8)


# --------------------------------------------- coda al risveglio
# Mentre Ciro dorme gli avvisi si accumulano: quando la pagina li prende, Ciro
# dice solo quelli ancora aperti; se le domande sono piu' di una, una frase sola con quante sono e
# quante tengono fermo qualcuno, poi aspetta «leggi» (#153).
ETA_MASSIMA_CODA = 15 * 60
DOMANDE_DA_LEGGERE = 1


def filtra_coda(voci, attuali=None, adesso=None):
    adesso = time.time() if adesso is None else adesso
    tenute = []
    for voce in voci:
        if voce.get("da") == "raggruppate" and voce.get("chiavi"):
            try:   # la frase si scrive ora: con le domande ancora aperte, anche dopo ore di sonno
                messaggio = frase_gruppo(voce["chiavi"], attese())
            except Exception as errore:  # noqa: BLE001
                registra("errore-avvisi", errore=repr(errore)[:300])
                messaggio = None
            if messaggio:
                messaggio["_originali"] = [voce]
                tenute.append(messaggio)
                registra("avviso", testo=messaggio["testo"])
            continue
        chiavi_voce = voce.get("_chiavi") or ()
        if chiavi_voce and _e_domanda(voce) and all(
                _cervello.lette.get(c, 0) >= float(voce.get("quando") or adesso)
                or adesso - _cervello.proposte.get(c, 0) < modulo_cervello.PROPOSTA_SECONDI for c in chiavi_voce):
            continue   # letta, o data alla voce, nel frattempo con «leggi» o «prossima» (#154)
        if voce.get("domanda_id") and voce.get("tipo") == "domanda":
            try:
                aperta = domande.leggi(voce["domanda_id"]).get("stato") == "in-attesa"
            except Exception:  # noqa: BLE001
                aperta = False
        elif voce.get("da") == "avvisi" and voce.get("chiave"):
            if attuali is None:
                try:
                    attuali = {_chiave(v) for v in attese()}
                except Exception:  # noqa: BLE001
                    attuali = set()
            aperta = voce["chiave"] in attuali
        elif voce.get("da") == "silenzio":   # solo se aspetta ancora una risposta, anche dopo ore
            aperta = bool((_cervello.silenzio() or {}).get("chiesto"))
        else:
            aperta = adesso - float(voce.get("quando") or adesso) <= ETA_MASSIMA_CODA
        if aperta:
            tenute.append(voce)
    # il permesso di un hook scade in un minuto: si legge da solo, mai dentro il riassunto (#153)
    da_decidere = [v for v in tenute if (v.get("tipo") == "domanda" or v.get("da") == "avvisi") and _trattenibile(v)]
    if len(da_decidere) > DOMANDE_DA_LEGGERE:
        # l'elenco orario arrivato mentre dormiva entra nella stessa frase
        da_decidere += [v for v in tenute if v.get("da") == "raggruppate" and v not in da_decidere]
        chiavi = list(dict.fromkeys(c for v in da_decidere for c in v.get("_chiavi") or ()))
        frase = frase_riassunto(chiavi)
        tenute = [v for v in tenute if v not in da_decidere] + [
            {"testo": frase, "da": "riassunto", "numero": NESSUNA_DOMANDA, "quando": adesso, "_chiavi": chiavi,
             "_originali": [o for v in da_decidere for o in v.get("_originali") or [v]],
             "_al_via": lambda: _elenco_detto(chiavi, frase)}]
        registra("coda-riassunta", testo=frase)
    return tenute


def frase_riassunto(chiavi):
    """«Hai 5 domande, 2 tengono fermo qualcuno. Di' «leggi» per sentirle.» (#153)"""
    try:
        fermi = sum(1 for v in attese() if v.get("fermo") and v.get("chiave") in chiavi)
    except Exception:  # noqa: BLE001
        fermi = 0
    if fermi == 1:
        quanti = t("Hai %d domande, una tiene fermo qualcuno.") % len(chiavi)
    elif fermi:
        quanti = t("Hai %d domande, %d tengono fermo qualcuno.") % (len(chiavi), fermi)
    else:
        quanti = t("Hai %d domande.") % len(chiavi)
    return quanti + " " + t("Di' «leggi» per sentirle.")


# ------------------------------------------------- domande strutturate
# Ogni 2 secondi: le domande nuove (posta.py chiedi) passano dal coordinatore.
# Se una regola risponde, la risposta parte subito; altrimenti Ciro dice la
# domanda. Il modello serve solo per le preferenze ed e' in sottofondo.
INTERVALLO_DOMANDE = 2.0
ATTESA_MODELLO = 2.0   # oltre, la domanda si dice comunque
# parole troppo comuni per dire che una preferenza riguarda una domanda
PAROLE_VUOTE = {"sempre", "quando", "prima", "dopo", "della", "delle", "degli", "dello", "questo",
                "questa", "quello", "quella", "sessione", "sessioni", "utente", "domanda",
                "domande", "risposta", "risposte", "rispondi", "chiedi", "chiedimi", "agente",
                "agenti", "parola", "parole", "breve", "chiaro", "chiara", "opzioni", "ancora"}


def _parole(testo):
    import unicodedata
    testo = unicodedata.normalize("NFKD", (testo or "").lower())
    testo = "".join(c for c in testo if not unicodedata.combining(c))
    return {p for p in re.findall(r"[a-z0-9]{5,}", testo) if p not in PAROLE_VUOTE}


def preferenze_pertinenti(preferenze, scheda):
    """Solo le preferenze che hanno parole in comune con la domanda: le altre
    non possono coprirla, e il modello si risparmia (e Ciro non aspetta)."""
    domanda = _parole(" ".join([scheda.get("domanda") or "", scheda.get("oggetto") or "",
                                scheda.get("progetto") or ""] + list((scheda.get("opzioni") or {}).values())))
    return [p for p in preferenze if _parole(p) & domanda]


def _come_scritto(testo):
    """Parlabile, ma con l'iniziale come l'ha scritta la sessione."""
    pulito = _testo_parlabile(testo)
    originale = (testo or "").strip()
    if pulito and originale[:1].islower():
        pulito = pulito[:1].lower() + pulito[1:]
    return pulito


def nome_da_dire(scheda):
    """«test, OPENCODE-SKILLS» se la sessione ha un nome dato con /rename, se no il progetto."""
    progetto = scheda.get("progetto") or t("una sessione")
    sessione = (scheda.get("sessione") or "").strip()
    return "%s, %s" % (sessione, progetto) if sessione and sessione.lower() != progetto.lower() else progetto


# #194: a voce niente dettagli tecnici (parentesi, codice, nomi_con_trattini) e niente
# lettere davanti alle opzioni («S Unisci (consigliata)» -> «unisci», consigliata a parte)
CONSIGLIATA_RE = re.compile(r"\s*\((?:consigliat[ao]|raccomandat[ao]|recommended|suggested)\)", re.I)
PARENTESI_RE = re.compile(r"\s*\([^()]*\)")
TECNICO_RE = re.compile(r"`[^`]*`|\b\w*_\w*\b")
LETTERA_DAVANTI_RE = re.compile(r"^(?:[A-Za-z]\s*[).:=\-]\s+|[A-Z]\s+(?=[A-ZÀ-Ý]))")


def senza_dettagli(testo):
    """«Approvi il merge (import zip + colonna blurred_key)?» -> «Approvi il merge?»"""
    pulito = PARENTESI_RE.sub("", testo or "")
    pulito = TECNICO_RE.sub("", pulito).replace(" + ", " e ")
    pulito = re.sub(r"\s+([?.!,;:])", r"\1", re.sub(r"\s+", " ", pulito)).strip(" ,;:")
    return pulito if len(pulito.split()) >= 2 else (testo or "").strip()


def opzione_parlata(testo):
    """Un'opzione come si dice: -> (testo, consigliata)."""
    consigliata = bool(CONSIGLIATA_RE.search(testo or ""))
    pulito = senza_dettagli(CONSIGLIATA_RE.sub("", testo or "").strip())
    pulito = LETTERA_DAVANTI_RE.sub("", pulito).strip() or pulito
    return _come_scritto(pulito[:1].lower() + pulito[1:]), consigliata


def frase_domanda(scheda):
    domanda = breve(senza_dettagli(_testo_parlabile(scheda.get("domanda") or scheda.get("oggetto") or "")))
    if domanda and domanda[-1] not in "?.!":
        domanda += "."
    dette = modulo_cervello.opzioni_per_voce(scheda)
    # a voce le opzioni sono numeri («uno, procedi; due, fermati»): le lettere si confondono
    parlate = {lettera: opzione_parlata(testo) for lettera, testo in dette.items()}
    opzioni = "; ".join("%s, %s" % (modulo_cervello.nome_opzione(lettera), testo)
                        for lettera, (testo, _) in parlate.items())
    frase = t("Da %s: %s") % (nome_da_dire(scheda), domanda)
    if scheda.get("operazione") == "credenziali":
        return frase + t(" Scrivila nel campo protetto della pagina.")
    if opzioni:
        frase += " %s." % opzioni
    consigliata = next((lettera for lettera, (_, si) in parlate.items() if si), None)
    if scheda.get("raccomanda") and dette == scheda.get("opzioni"):
        frase += t(" Consiglia %s.") % modulo_cervello.nome_opzione(scheda["raccomanda"])
    elif consigliata:
        frase += t(" Consiglia %s.") % modulo_cervello.nome_opzione(consigliata)
    return frase + t(" Come rispondo?")


# -------------------------------------------------------- pausa progetti
# Durante i test (o quando vuoi concentrarti) Ciro non annuncia le sessioni,
# tranne i progetti permessi; le domande restano nel pannello e alla ripresa
# Ciro dice in una frase cosa e' arrivato.
_in_pausa = []   # progetti di cui non ha detto le domande durante la pausa


def stato_pausa():
    impostazioni = modulo_cervello.leggi_impostazioni()
    return {"attiva": bool(impostazioni.get("pausa_progetti")),
            "solo": list(impostazioni.get("solo_progetti") or [])}


def in_pausa(progetto):
    stato = stato_pausa()
    return stato["attiva"] and progetto not in stato["solo"]


def imposta_pausa(attiva, solo=None):
    modulo_cervello.imposta("pausa_progetti", bool(attiva))
    modulo_cervello.imposta("solo_progetti", [str(p) for p in (solo or []) if str(p).strip()][:10])
    registra("pausa-progetti", attiva=bool(attiva), solo=solo or [])
    return stato_pausa()


def frase_ripresa():
    if stato_pausa()["attiva"] or not _in_pausa:
        return ""
    progetti = list(_in_pausa)
    _in_pausa.clear()
    return (t("Durante la pausa sono arrivate %d domande: da %s. Le trovi a sinistra.")
            % (len(progetti), _elenco(progetti)))


def _in_coda(voce):
    voce.setdefault("quando", time.time())
    with _coda_lock:
        if len(_coda) < 20:
            _coda.append(voce)


def _metti_in_attesa(scheda):
    with _annunci_lock:   # giro_gruppo non la vede finche' il suo annuncio non e' in coda (#132)
        _annuncia_scheda(scheda)


def _annuncia_scheda(scheda):
    try:
        scheda = domande.passa(scheda["id"], "in-attesa", "ciro", "detta a voce")
    except (domande.PassaggioNonAmmesso, domande.SchedaNonTrovata):
        return  # nel frattempo e' cambiata (annullata dalla sessione)
    if in_pausa(scheda.get("progetto")):
        _in_pausa.append(scheda.get("progetto"))
        segna_annunciate([scheda["id"]])
        registra("domanda-in-pausa", domanda_id=scheda["id"])
        return  # resta nel pannello, la dira' il riassunto alla ripresa
    # un hook tiene ferma la sessione e aspetta un minuto: si dice subito come le urgenti
    if avvisi_ogni() and scheda.get("canale") != "hook" and not fermo_scheda(scheda):
        _cervello.aggiungi_domanda(scheda)
        registra("domanda-raggruppata", domanda_id=scheda["id"])
        return  # nel pannello subito, a voce con giro_gruppo
    _cervello.aggiungi_domanda(scheda)
    messaggio = _messaggio_domanda(scheda)
    _in_coda(messaggio)
    registra("domanda", domanda_id=scheda["id"], testo=messaggio["testo"])


def _messaggio_domanda(scheda):
    """La domanda strutturata da dire. Le risposte brevi vanno a lei da quando la voce la comincia."""
    numero = _cervello.numeri.numero(scheda["id"], progetto=scheda.get("progetto"), domanda_id=scheda["id"],
                                     frase=frase_domanda(scheda))
    frase = _con_fermo(con_numero(frase_domanda(scheda), numero), fermo_scheda(scheda))

    def al_via():
        segna_annunciate([scheda["id"]])
        _cervello.numeri.segna_detta(scheda["id"])
        _cervello.annota_domanda(scheda, frase)
    return {"_al_via": al_via, "_chiavi": [scheda["id"]], "testo": frase, "da": "domande",
            "tipo": "domanda", "progetto": scheda.get("progetto"), "numero": numero,
            "domanda_id": scheda["id"], "opzioni": modulo_cervello.opzioni_per_voce(scheda),
            "operazione": scheda.get("operazione"), "nome_credenziale": nome_credenziale(scheda)}


def _consegna_automatica(scheda, esito):
    motivo = "regola:%s" % re.sub(r"[^A-Za-z0-9_-]", "-", str(esito.get("regola") or "preferenza"))
    try:
        modulo_posta.rispondi_domanda(scheda["id"], esito["scelta"], None, motivo[:88], "opencode")
    except modulo_posta.ErroreStato:
        return
    except Exception as errore:  # noqa: BLE001
        registra("errore-domande", domanda_id=scheda["id"], errore=repr(errore)[:300])
        _in_coda({"testo": t("Non riesco a consegnare la risposta a %s.") % scheda.get("progetto"),
                  "da": "domande"})
        return
    if in_pausa(scheda.get("progetto")):
        registra("risposta-automatica", domanda_id=scheda["id"], scelta=esito["scelta"],
                 regola=esito.get("regola"), in_pausa=True)
        return
    frase = t("Ho risposto %s a %s, per la tua regola: %s.") % (
        esito["scelta"], scheda.get("progetto"), _testo_parlabile(esito.get("motivo") or ""))
    _in_coda({"testo": frase, "da": "domande", "tipo": "automatica",
              "progetto": scheda.get("progetto"), "domanda_id": scheda["id"],
              "_al_via": lambda: _cervello.annota_automatica(scheda, frase)})
    registra("risposta-automatica", domanda_id=scheda["id"], scelta=esito["scelta"],
             regola=esito.get("regola"))


def _valuta_con_modello(scheda, preferenze, autorizzazioni):
    """Il modello confronta le preferenze; se ci mette troppo decide l'utente."""
    risultato = {}

    def lavora():
        risultato["esito"] = coordinatore.valuta(scheda, preferenze, autorizzazioni,
                                                 _cervello.chiedi_preferenze)
    filo = threading.Thread(target=lavora, daemon=True)
    filo.start()
    filo.join(ATTESA_MODELLO)
    esito = risultato.get("esito") if not filo.is_alive() else None
    if esito and esito["esito"] == "automatica":
        _consegna_automatica(scheda, esito)
    else:
        _metti_in_attesa(scheda)


def giro_domande():
    """Un giro sul registro. Ritorna i fili avviati per il modello (per i test)."""
    fili = []
    domande.sblocca_ferme(120)
    for scheda in domande.elenca("ricevuta"):
        try:
            scheda = domande.passa(scheda["id"], "in-valutazione", "ciro")
        except (domande.PassaggioNonAmmesso, domande.SchedaNonTrovata):
            continue  # la sta valutando un altro giro
        if scheda.get("canale") == "hook":
            _metti_in_attesa(scheda)   # dagli hook delle sessioni: risponde solo l'utente
            continue
        autorizzazioni = coordinatore.carica_autorizzazioni()
        esito = coordinatore.valuta(scheda, [], autorizzazioni, None)
        preferenze = preferenze_pertinenti(modulo_cervello.leggi_regole(), scheda)
        if esito["esito"] == "automatica":
            _consegna_automatica(scheda, esito)
        elif scheda.get("operazione") == "scelta" and preferenze:
            filo = threading.Thread(target=_valuta_con_modello,
                                    args=(scheda, preferenze, autorizzazioni), daemon=True)
            filo.start()
            fili.append(filo)
        else:
            _metti_in_attesa(scheda)
    return fili


# ------------------------------------------------- hook delle sessioni
# «Ciro connect» (docs/hooks-design.md): Claude Code manda a /hooks/claude le
# richieste di permesso e le domande a scelta. Ciro le fa diventare domande
# numerate (solo registro, niente posta), aspetta la risposta dell'utente e la
# restituisce alla sessione. Se Ciro e' spento, zitto o in pausa, o se l'utente
# non risponde in tempo, risposta vuota: la sessione chiede nel terminale.
ATTESA_HOOK = 60          # secondi; il timeout dell'hook in settings.json e' 75
PAGINA_SVEGLIA = 15       # la pagina sveglia chiede i messaggi ogni pochi secondi
_pagina = {"sveglia": 0.0}


def segna_pagina_sveglia():
    _pagina["sveglia"] = time.time()


def pagina_sveglia():
    return time.time() - _pagina["sveglia"] <= PAGINA_SVEGLIA


def _corto(testo, massimo=120):
    testo = re.sub(r"\s+", " ", str(testo or "")).strip()
    return testo if len(testo) <= massimo else testo[:massimo - 1].rstrip() + "…"


def riassunto_permesso(strumento, ingresso):
    """Cosa vuole fare la sessione, in una frase breve da dire a voce."""
    ingresso = ingresso if isinstance(ingresso, dict) else {}
    if strumento == "Bash":
        return t("vuole eseguire: %s") % _corto(ingresso.get("command"), 100)
    if strumento in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return t("vuole modificare il file %s") % os.path.basename(
            str(ingresso.get("file_path") or ingresso.get("notebook_path") or "?"))
    if strumento in ("WebFetch", "WebSearch"):
        dove = urlparse(str(ingresso.get("url") or "")).hostname or _corto(ingresso.get("query"), 60)
        return t("vuole consultare il web: %s") % dove
    if strumento.startswith("mcp__"):
        parti = strumento.split("__")
        return t("vuole usare %s di %s") % (parti[-1], parti[1] if len(parti) > 2 else "?")
    return t("vuole usare %s") % strumento


def titolo_sessione(percorso, massimo=20_000_000):
    """Il nome dato alla sessione con /rename (riga «custom-title» del transcript), o ""."""
    titolo = ""
    try:
        if not percorso or Path(percorso).stat().st_size > massimo:
            return ""
        with open(percorso, encoding="utf-8", errors="ignore") as ingresso:
            for riga in ingresso:
                if '"custom-title"' not in riga:
                    continue
                try:
                    voce = json.loads(riga)
                except ValueError:
                    continue
                if voce.get("type") == "custom-title":
                    titolo = str(voce.get("customTitle") or "").strip()
    except OSError:
        return ""
    return _corto(titolo, 60)


def _domanda_da_hook(dato):
    """(progetto, oggetto, domanda, opzioni, operazione, risposta) o None se non la gestiamo.
    `risposta(scelta)` costruisce l'uscita dell'hook per la lettera scelta."""
    evento = dato.get("hook_event_name")
    progetto = os.path.basename(str(dato.get("cwd") or "").rstrip("/")) or "sessione"
    strumento = str(dato.get("tool_name") or "")
    ingresso = dato.get("tool_input") if isinstance(dato.get("tool_input"), dict) else {}
    if strumento == "AskUserQuestion" and evento in ("PreToolUse", "PermissionRequest"):
        # issue #151: anche la richiesta di permesso per AskUserQuestion porta la domanda vera,
        # mai «Vuole usare AskUserQuestion. Consento?», a cui non si sa cosa rispondere
        domande_hook = ingresso.get("questions") or []
        if len(domande_hook) != 1 or domande_hook[0].get("multiSelect"):
            return None   # piu' domande o scelta multipla: nel terminale
        domanda = domande_hook[0]
        etichette = [str(o.get("label") or "") for o in (domanda.get("options") or []) if o.get("label")]
        if not 2 <= len(etichette) <= 5:
            return None
        opzioni = {chr(65 + i): etichetta for i, etichetta in enumerate(etichette)}

        def risposta(scelta):
            nuovo = dict(ingresso, answers={str(domanda.get("question") or ""): opzioni[scelta]})
            if evento == "PermissionRequest":
                return {"hookSpecificOutput": {"hookEventName": "PermissionRequest",
                                               "decision": {"behavior": "allow", "updatedInput": nuovo}}}
            return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "allow",
                                           "updatedInput": nuovo}}
        return (progetto, str(domanda.get("header") or "domanda"), _corto(domanda.get("question"), 280),
                opzioni, "scelta", risposta)
    if evento == "PermissionRequest" and strumento:
        frase = riassunto_permesso(strumento, ingresso)

        def risposta(scelta):
            decisione = {"behavior": "allow"} if scelta == "S" else {
                "behavior": "deny", "message": "Negato da %s tramite Ciro." % modulo_cervello.NOME_UTENTE}
            return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": decisione}}
        return (progetto, t("Permesso: %s") % strumento, frase[:1].upper() + frase[1:] + ". " + t("Consento?"),
                {"S": t("consenti"), "N": t("nega")}, "permesso", risposta)
    return None


def gestisci_hook(dato, attesa=None, adesso=time.time):
    """Claude Code: l'uscita per l'hook (dict) o None: «chiedi nel terminale come sempre»."""
    if not isinstance(dato, dict) or muto() or not pagina_sveglia():
        return None
    pronta = _domanda_da_hook(dato)
    if pronta is None:
        return None
    return _chiedi_e_aspetta(pronta, titolo_sessione(dato.get("transcript_path")),
                             dato.get("hook_event_name"), attesa, adesso)


# OpenCode: il plugin ciro.js manda «permission.asked»; la domanda compare anche
# nel terminale, e se l'utente risponde li' il plugin lo dice (/hooks/opencode/risposto).
_richieste_opencode = {}   # requestID di OpenCode -> ID della domanda
_lock_richieste = threading.Lock()


def riassunto_opencode(permesso, schemi):
    schemi = [str(s) for s in (schemi or []) if s]
    primo = schemi[0] if schemi else ""
    if permesso == "bash":
        return t("vuole eseguire: %s") % _corto(primo or "?", 100)
    if permesso in ("edit", "write", "patch"):
        return t("vuole modificare il file %s") % os.path.basename(primo.rstrip("/") or "?")
    if permesso == "webfetch":
        return t("vuole consultare il web: %s") % (urlparse(primo).hostname or _corto(primo, 60))
    return t("vuole il permesso %s: %s") % (permesso or "?", _corto(", ".join(schemi), 80) or "?")


def gestisci_opencode(dato, attesa=None, adesso=time.time):
    """{"reply": "once"|"reject"} o None (l'utente risponde nel terminale di OpenCode)."""
    if not isinstance(dato, dict) or muto() or not pagina_sveglia() or not dato.get("requestID"):
        return None
    # i task delegati (oc-task.sh li chiama «oc-…») non chiedono a voce; e mai una domanda vuota
    if str(dato.get("title") or "").startswith("oc-"):
        return None
    progetto = os.path.basename(str(dato.get("directory") or "").rstrip("/")) or "opencode"
    permesso = str(dato.get("permission") or dato.get("type") or "")
    if not dato.get("patterns") and dato.get("pattern"):
        dato = dict(dato, patterns=dato["pattern"] if isinstance(dato["pattern"], list) else [dato["pattern"]])
    if not permesso:
        registra("hook-opencode-vuoto", chiavi=sorted(dato)[:20])
        return None
    frase = riassunto_opencode(permesso, dato.get("patterns"))

    def risposta(scelta):
        return {"reply": "once" if scelta == "S" else "reject"}
    pronta = (progetto, t("Permesso: %s") % (permesso or "?"), frase[:1].upper() + frase[1:] + ". " + t("Consento?"),
              {"S": t("consenti"), "N": t("nega")}, "permesso", risposta)
    return _chiedi_e_aspetta(pronta, _corto(dato.get("title"), 60), "opencode " + permesso, attesa, adesso,
                             richiesta=str(dato["requestID"]))


def opencode_risposto(dato):
    """L'utente ha risposto nel terminale di OpenCode: la domanda di Ciro si chiude."""
    identificativo = _richieste_opencode.pop(str((dato or {}).get("requestID") or ""), None)
    if not identificativo:
        return False
    try:
        domande.passa(identificativo, "annullata", "ciro", "risposto nel terminale",
                      solo_da=("ricevuta", "in-valutazione", "in-attesa"))
        return True
    except (domande.PassaggioNonAmmesso, domande.SchedaNonTrovata):
        return False


def _chiedi_e_aspetta(pronta, sessione, evento, attesa, adesso, richiesta=None):
    progetto, oggetto, testo, opzioni, operazione, risposta = pronta
    if in_pausa(progetto):
        return None
    with _lock_richieste:   # controllo e registrazione insieme: le copie arrivano nello stesso istante
        if richiesta and richiesta in _richieste_opencode:
            # OpenCode carica il plugin in piu' processi: la stessa richiesta arriva piu' volte,
            # la domanda resta una sola (e chi arriva dopo non la chiude)
            identificativo, richiesta = _richieste_opencode[richiesta], None
        else:
            try:
                identificativo = modulo_posta.chiedi_da_hook(progetto, oggetto, testo, opzioni, operazione,
                                                             sessione=sessione)
            except Exception as errore:  # noqa: BLE001
                registra("errore-hook", errore=repr(errore)[:300])
                return None
            if richiesta:
                _richieste_opencode[richiesta] = identificativo
    registra("hook", evento=evento, domanda_id=identificativo)
    if attesa is None:   # impostabile: «attesa_hook» in impostazioni.json (secondi, al massimo 70)
        attesa = min(70, max(5, int(modulo_cervello.leggi_impostazioni().get("attesa_hook") or ATTESA_HOOK)))
    fine = adesso() + attesa
    try:
        while True:
            scheda = domande.leggi(identificativo)
            # (recepita/risolta: un'altra copia della stessa richiesta l'ha gia' restituita)
            if scheda.get("stato") in ("risposta-consegnata", "recepita", "risolta"):
                break
            if scheda.get("stato") != "in-attesa" and scheda.get("stato") not in ("ricevuta", "in-valutazione"):
                return None   # annullata: risposto nel terminale
            if adesso() >= fine:
                try:
                    domande.passa(identificativo, "annullata", "ciro", "passata al terminale",
                                  solo_da=("ricevuta", "in-valutazione", "in-attesa"))
                    registra("hook-scaduto", domanda_id=identificativo)
                    return None
                except domande.PassaggioNonAmmesso:
                    continue   # la risposta e' arrivata proprio adesso: rileggo
            time.sleep(0.2)
    finally:
        if richiesta:
            _richieste_opencode.pop(richiesta, None)
    esito = scheda.get("risposta") or {}
    scelta = str(esito.get("scelta") or "")
    if esito.get("motivo") != "utente" or scelta not in opzioni:
        return None   # solo una risposta dell'utente consente qualcosa
    for stato in ("recepita", "risolta"):
        try:
            domande.passa(identificativo, stato, "ciro", "restituita alla sessione dall'hook")
        except (domande.PassaggioNonAmmesso, domande.SchedaNonTrovata):
            pass
    registra("hook-risposto", domanda_id=identificativo, scelta=scelta)
    return risposta(scelta)


# ------------------------------------------------------------ credenziali
# Il valore arriva dal campo protetto della pagina e va solo nel Portachiavi:
# mai negli argomenti di un comando (visibili a tutti i processi), nei log,
# nella posta, nel contesto di Ciro. `security -i` legge il comando da stdin.
NOME_CREDENZIALE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")


def nome_credenziale(scheda):
    """Nome proposto per la voce del Portachiavi: dall'oggetto della domanda."""
    if scheda.get("operazione") != "credenziali":
        return None
    return modulo_posta.slug(scheda.get("oggetto") or "credenziale")


def salva_credenziale(domanda_id, nome, valore):
    """Salva nel Portachiavi come ciro-<progetto>-<nome> e risponde alla sessione.
    ValueError per richieste non valide; RuntimeError se il Portachiavi rifiuta."""
    try:
        scheda = domande.leggi(str(domanda_id or ""))
    except (domande.SchedaNonTrovata, ValueError):
        raise ValueError("domanda non trovata")
    if scheda.get("operazione") != "credenziali" or scheda.get("stato") not in ("in-attesa", "in-valutazione"):
        raise ValueError("questa domanda non aspetta una credenziale")
    nome = str(nome or "").strip()
    if not NOME_CREDENZIALE_RE.match(nome):
        raise ValueError("nome non valido: solo minuscole, numeri e trattini")
    if not isinstance(valore, str) or not valore or len(valore) > 4096 or any(c in valore for c in "\r\n\0"):
        raise ValueError("valore non valido (vuoto, troppo lungo o su piu' righe)")
    progetto = str(scheda.get("progetto") or "").lower()
    servizio = "ciro-%s-%s" % (progetto, nome)
    try:
        piattaforma.salva_segreto(servizio, progetto, valore)
    except RuntimeError:
        registra("errore-credenziale", domanda_id=scheda["id"], nome=nome)
        raise RuntimeError("il Portachiavi non ha accettato la credenziale")
    opzioni = scheda.get("opzioni") or {}
    scelta = scheda.get("raccomanda") if scheda.get("raccomanda") in opzioni else next(iter(opzioni))
    modulo_posta.rispondi_domanda(scheda["id"], scelta,
                                  "Credenziale salvata nel Portachiavi: servizio %s" % servizio,
                                  "utente", "opencode")
    _cervello.domande_in_attesa.pop(scheda["id"], None)
    _cervello.risposte_recenti[scheda["id"]] = (time.time(), scheda, scelta)
    registra("credenziale", domanda_id=scheda["id"], nome=nome)
    return servizio


# ------------------------------------------------------ calibrazione guidata
import collaudo as modulo_collaudo  # noqa: E402

_collaudo = modulo_collaudo.Collaudo(
    dire=lambda frase, **extra: _in_coda({"testo": frase, "da": "collaudo", **extra}),
    stato_pausa=stato_pausa, imposta_pausa=imposta_pausa,
    cartella=CONFIG_FACCIA / "collaudi",
    righe_registro=lambda dal: _righe_registro(dal),
    dopo_calibrazione=lambda: scegli_modello_in_sottofondo(),
    dopo_nome=lambda: banco_nome_in_sottofondo())
_cervello.collaudo = _collaudo


def _righe_registro(dal):
    righe = []
    try:
        for riga in modulo_cervello.REGISTRO.read_text(encoding="utf-8").splitlines()[-3000:]:
            try:
                voce = json.loads(riga)
            except ValueError:
                continue
            if voce.get("ora", "") >= dal:
                righe.append(voce)
    except OSError:
        pass
    return righe


# ---------------------------------------------------------------- riepilogo
# Ogni 30 minuti (impostabile a voce), solo se ci sono novita': sessioni
# ripartite o domande risolte, risposte date dalle sue regole, domande che
# aspettano lui da oltre 30 minuti (una volta sola). Al massimo due frasi.
SOLLECITO_SECONDI = 30 * 60
_riepilogo = {}


def azzera_riepilogo(adesso=None):
    adesso = time.time() if adesso is None else adesso
    _riepilogo.clear()
    _riepilogo.update({"ultimo": adesso, "avvio": adesso, "riportate": set(), "sollecitate": set()})


azzera_riepilogo()


def _elenco(nomi):
    nomi = sorted(set(n for n in nomi if n))
    return ", ".join(nomi[:-1]) + t(" e ") + nomi[-1] if len(nomi) > 1 else (nomi[0] if nomi else "")


def riepilogo_se_serve(adesso=None):
    """La frase del riepilogo, se e' ora e ci sono novita' (e la mette in coda)."""
    adesso = time.time() if adesso is None else adesso
    minuti = int(modulo_cervello.leggi_impostazioni().get("riepilogo") or 0)
    if minuti > 0:
        minuti = max(minuti, avvisi_ogni())   # #118: mai piu' spesso delle domande
    if minuti <= 0 or stato_pausa()["attiva"] or adesso - _riepilogo["ultimo"] < minuti * 60:
        return None
    _riepilogo["ultimo"] = adesso
    ripartiti, risolti, automatiche, ferme = [], [], 0, []
    for scheda in domande.elenca():
        for passo in scheda.get("storia") or []:
            chiave = (scheda.get("id"), passo.get("stato"), passo.get("t"))
            if (passo.get("t") or 0) < _riepilogo["avvio"] or chiave in _riepilogo["riportate"]:
                continue
            if passo.get("stato") == "recepita":
                ripartiti.append(scheda.get("progetto"))
            elif passo.get("stato") == "risolta":
                risolti.append(scheda.get("progetto"))
            elif passo.get("stato") == "risposta-consegnata" and \
                    str((scheda.get("risposta") or {}).get("motivo") or "").startswith("regola:"):
                automatiche += 1
            else:
                continue
            _riepilogo["riportate"].add(chiave)
        if not avvisi_ogni() and scheda.get("stato") == "in-attesa" \
                and scheda.get("id") not in _riepilogo["sollecitate"]:   # raggruppate: gia' dette da giro_gruppo
            dal = float((scheda.get("storia") or [{}])[-1].get("t") or adesso)
            if adesso - dal > SOLLECITO_SECONDI:
                ferme.append(scheda.get("progetto"))
                _riepilogo["sollecitate"].add(scheda.get("id"))
    parti = []
    if ripartiti:
        parti.append(t("ripartito %s") % _elenco(ripartiti))
    if risolti:
        parti.append(t("risolto %s") % _elenco(risolti))
    if automatiche:
        parti.append(t("%d %s con le tue regole") % (automatiche, t("risposta data") if automatiche == 1 else t("risposte date")))
    frasi = []
    if parti:
        frasi.append(t("Riepilogo: %s.") % "; ".join(parti))
    if ferme:
        frasi.append(t("Aspettano te da oltre mezz'ora: %s.") % _elenco(ferme))
    if not frasi:
        return None
    frase = " ".join(frasi)
    _in_coda(dict({"testo": frase, "da": "riepilogo"}, **({"numero": NESSUNA_DOMANDA} if ferme else {})))
    registra("riepilogo", testo=frase)
    return frase


def frase_perso(dal, adesso=None):
    """«Ciro, cosa mi sono perso?»: cosa e' successo da `dal` e chi ti aspetta adesso."""
    adesso = time.time() if adesso is None else adesso
    arrivate, da_chi, ripartiti, risolti, automatiche = 0, [], [], [], 0
    for scheda in domande.elenca():
        for passo in scheda.get("storia") or []:
            if float(passo.get("t") or 0) < dal:
                continue
            stato = passo.get("stato")
            if stato == "ricevuta":
                arrivate += 1
                da_chi.append(scheda.get("progetto"))
            elif stato == "recepita":
                ripartiti.append(scheda.get("progetto"))
            elif stato == "risolta":
                risolti.append(scheda.get("progetto"))
            elif stato == "risposta-consegnata" and \
                    str((scheda.get("risposta") or {}).get("motivo") or "").startswith("regola:"):
                automatiche += 1
    elenco = attese()
    aspettano = [v for v in elenco if v.get("tipo") != "chat" and v.get("numero")]
    urgenti = [v for v in elenco if v.get("tipo") == "chat" and v.get("urgente") and v.get("risposta")]

    ora = time.strftime("%H:%M", time.localtime(dal))
    parti = []
    if arrivate:
        parti.append((t("una domanda nuova da %s") if arrivate == 1 else t("%d domande nuove da %s") % (
            arrivate, "%s")) % _elenco(da_chi))
    if ripartiti:
        parti.append(t("ripartito %s") % _elenco(ripartiti))
    if risolti:
        parti.append(t("risolto %s") % _elenco(risolti))
    if automatiche:
        parti.append(t("%d %s con le tue regole") % (
            automatiche, t("risposta data") if automatiche == 1 else t("risposte date")))
    frasi = [t("Dalle %s: %s.") % (ora, "; ".join(parti))] if parti else []
    if aspettano:
        voci = "; ".join("%s %s, %s" % (t("la"), numeri_parlati.parola(v["numero"], lingua()),
                                        v.get("progetto") or "?") for v in aspettano[:5])
        if len(aspettano) > 5:
            voci += t("; e altre %d") % (len(aspettano) - 5)
        frasi.append(t("Ti aspettano: %s.") % voci)
    if urgenti:
        frasi.append(t("In Chat, un messaggio urgente.") if len(urgenti) == 1
                     else t("In Chat, %d messaggi urgenti.") % len(urgenti))
    if not frasi:
        return t("Niente di nuovo dalle %s, e nessuno ti aspetta.") % ora
    if not parti:
        frasi.insert(0, t("Niente di nuovo dalle %s.") % ora)
    frase = " ".join(frasi)
    registra("perso", dal=ora, arrivate=arrivate, aspettano=len(aspettano), urgenti=len(urgenti))
    return frase


def sorveglia_domande(ferma=None):
    ferma = ferma or threading.Event()
    while not ferma.is_set():
        try:
            giro_domande()
            _collaudo.tick()
            riepilogo_se_serve()
            ripresa = frase_ripresa()
            if ripresa:
                _in_coda({"testo": ripresa, "da": "ripresa"})
        except Exception as errore:  # noqa: BLE001
            registra("errore-domande", errore=repr(errore)[:300])
        ferma.wait(INTERVALLO_DOMANDE)


# -------------------------------------------- colonna destra: le sessioni
# Una scheda per sessione Claude Code aperta, con una riga di sintesi presa
# dai dati dello stato (niente modello: istantanea e gratis).
SINTESI_MASSIMA = 140
ORDINE_STATI = {"aspetta te": 0, "al lavoro": 1}


def _una_riga_pulita(testo):
    testo = re.sub(r"^\s*(\[[^\]]{1,40}\]\s*)+", "", testo or "")   # [Claude · Opus 5.5]
    testo = re.sub(r"[*_#`]+", "", testo)
    testo = re.sub(r"\s*\((?:messaggio|log|file)\s*:[^)]*\)?", "", testo, flags=re.I)
    return re.sub(r"\s+", " ", testo).strip()


def _accorcia(testo, massimo=SINTESI_MASSIMA):
    if len(testo) <= massimo:
        return testo
    return testo[:massimo - 1].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


def _sintesi(sessione):
    if sessione.get("aspetta_utente") and (sessione.get("domanda") or "").strip():
        return _accorcia(_una_riga_pulita(sessione["domanda"]))
    anteprima = _una_riga_pulita(sessione.get("anteprima"))
    if anteprima:
        return _accorcia(anteprima)
    prima = _una_riga_pulita((sessione.get("attesa") or "").split(" · ")[0])
    if prima:
        prima = re.sub(r"^(?:%s),?\s*(che\s+)?deve\s+" % NOMI_UTENTE_RE, "te: deve ", prima, flags=re.I)
        return _accorcia("Aspetta " + prima)
    return ""


REPO_RE = re.compile(r"[:/]([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
_repo_cache = {}   # cartella -> (ora, (proprietario, repo) | None)
_repo_lock = threading.Lock()


def proprietario_repo(url):
    """("proprietario", "repo") da un indirizzo git (https o ssh), altrimenti None."""
    trovato = REPO_RE.search((url or "").strip())
    if not trovato or "/" not in (url or "") and ":" not in (url or ""):
        return None
    return trovato.group(1), trovato.group(2)


def repo_di(cartella):
    """Proprietario e nome del repository della cartella (origin), con 5 minuti di cache."""
    if not cartella:
        return None
    with _repo_lock:
        dato = _repo_cache.get(cartella)
        if dato and time.time() - dato[0] < 300:
            return dato[1]
    try:
        esito = subprocess.run(["git", "-C", str(cartella), "remote", "get-url", "origin"],
                               capture_output=True, text=True, timeout=2)
        valore = proprietario_repo(esito.stdout) if esito.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        valore = None
    with _repo_lock:
        _repo_cache[cartella] = (time.time(), valore)
    return valore


# Gruppi delle sessioni (issue #100): di base il proprietario del repository, oppure
# quello scelto dall'utente per il progetto. Nomi e scelte stanno solo in
# ~/.config/faccia/gruppi-sessioni.json, fuori dal repository:
#   {"nomi": {"acme": "Acme Inc", "my-user": ""}, "progetti": {"acme/site": "Website"}}
# "nomi": come si chiama il gruppo di un proprietario, in ordine ("" = «Altre»);
# "progetti": le scelte fatte dalla pagina ("" = «Altre»).
FILE_GRUPPI = CONFIG_FACCIA / "gruppi-sessioni.json"
GRUPPO_MASSIMO = 30
_gruppi_lock = threading.Lock()


def _gruppi_dal_file():
    """Come nel file; ValueError se c'e' ma non e' leggibile."""
    try:
        dati = json.loads(FILE_GRUPPI.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"nomi": {}, "progetti": {}}
    if not isinstance(dati, dict) or not all(isinstance(dati.get(c, {}), dict) for c in ("nomi", "progetti")):
        raise ValueError("gruppi-sessioni.json non valido")
    return {**dati, "nomi": dati.get("nomi", {}), "progetti": dati.get("progetti", {})}


def leggi_gruppi():
    """Per la pagina: un file rovinato vale come vuoto (valgono i gruppi automatici)."""
    try:
        return _gruppi_dal_file()
    except (OSError, ValueError):
        return {"nomi": {}, "progetti": {}}


def _nome_gruppo(testo):
    return re.sub(r"\s+", " ", str(testo or "")).strip()[:GRUPPO_MASSIMO].strip()


def imposta_gruppo(titolo, gruppo):
    """Sposta un progetto (titolo della scheda) in un gruppo; None = di nuovo quello automatico.
    Un file rovinato non si sovrascrive: ValueError."""
    chiave = str(titolo or "").strip().lower()
    if not chiave:
        raise ValueError("progetto mancante")
    with _gruppi_lock:
        dati = _gruppi_dal_file()
        if gruppo is None:
            dati["progetti"].pop(chiave, None)
        else:
            dati["progetti"][chiave] = _nome_gruppo(gruppo)
        FILE_GRUPPI.parent.mkdir(parents=True, exist_ok=True)
        temporaneo = FILE_GRUPPI.with_suffix(".tmp")
        temporaneo.write_text(json.dumps(dati, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(temporaneo, FILE_GRUPPI)


def elenco_gruppi(gruppi, schede=()):
    """I nomi dei gruppi senza doppioni: prima quelli di "nomi" nel loro ordine, poi gli altri
    in ordine alfabetico. Non dipende dallo stato delle sessioni: i gruppi non saltano."""
    primi = [_nome_gruppo(n) for n in gruppi["nomi"].values()]
    altri = [_nome_gruppo(n) for n in gruppi["progetti"].values()]
    altri += [g for s in schede for g in (s["gruppo"], s["gruppo_automatico"])]
    visti = {}
    for nome in primi + sorted(altri, key=str.lower):
        if nome:
            visti.setdefault(nome.lower(), nome)
    return list(visti.values())


def schede_sessioni(sessioni, repo_di=repo_di, gruppi=None):
    """Una scheda per sessione, titolo proprietario/repo, riunite per gruppo («Altre» in fondo);
    in ogni gruppo prima chi aspetta te, poi chi lavora."""
    gruppi = leggi_gruppi() if gruppi is None else gruppi
    nomi = {str(p).lower(): _nome_gruppo(n) for p, n in gruppi["nomi"].items()}
    scelti = {str(p).lower(): _nome_gruppo(n) for p, n in gruppi["progetti"].items()}
    schede = []
    for sessione in sessioni or []:
        stato = "aspetta te" if sessione.get("aspetta_utente") else (sessione.get("stato") or "?")
        progetto = sessione.get("progetto") or "?"
        proprietario, repo = repo_di(sessione.get("cwd")) or ("", "")
        titolo = "%s/%s" % (proprietario, repo) if proprietario else progetto
        automatico = nomi.get(proprietario.lower(), proprietario)
        schede.append({"progetto": progetto, "nome": sessione.get("nome") or "",
                       "proprietario": proprietario, "repo": repo, "titolo": titolo,
                       "gruppo": scelti.get(titolo.lower(), automatico), "gruppo_automatico": automatico,
                       "gruppo_scelto": titolo.lower() in scelti,
                       "stato": stato, "secondi": int(sessione.get("da_secondi") or 0),
                       "sintesi": _sintesi(sessione)})
    # "acme" e "Acme" sono lo stesso gruppo: vale il primo nome dell'elenco
    ordine = {nome.lower(): (i, nome) for i, nome in enumerate(elenco_gruppi(gruppi, schede))}
    for scheda in schede:
        scheda["gruppo"] = ordine.get(scheda["gruppo"].lower(), (0, ""))[1]
    schede.sort(key=lambda s: (ordine.get(s["gruppo"].lower(), (len(ordine), ""))[0],
                               ORDINE_STATI.get(s["stato"], 2), s["titolo"].lower()))
    return schede


_gruppo_noto = {}   # progetto -> ultimo gruppo visto: vale anche a sessione chiusa


def completa_attese(voci, schede):
    """Per i box di «Ti aspettano» (issue #104): lo stesso gruppo della sessione e un testo
    senza link, percorsi e nome dell'utente. "testo" resta intero: da li' vengono chiave e numero."""
    for scheda in schede:
        _gruppo_noto[scheda["progetto"]] = scheda["gruppo"]
    for voce in voci:
        if voce.get("tipo") in ("chat", "calendario"):
            continue
        voce["gruppo"] = _gruppo_noto.get(voce.get("progetto"), "")
        senza = re.sub(r"\(\s*https?://[^)\s]*\s*\)?|https?://\S+", " ", voce.get("testo") or "")
        voce["testo_breve"] = _testo_parlabile(senza) or voce.get("testo") or ""
    return voci


DIALOGO_MASSIMO = 8
RISPOSTA_BREVE = 4   # parole: «cinque, sì» ha bisogno della domanda sopra


def dialogo_recente(storico, massimo=DIALOGO_MASSIMO):
    """Gli ultimi scambi tra l'utente e Ciro (issue #107), per riempire la pagina appena aperta:
    ogni tua frase e la risposta subito dopo. Degli annunci, gia' nei box, solo quello
    a cui hai risposto in poche parole."""
    righe, atteso, annuncio = [], False, None
    for chi, testo in storico:
        if chi == "io":
            if annuncio and len(testo.split()) <= RISPOSTA_BREVE:
                righe.append({"chi": "lui", "testo": annuncio})
            annuncio = None
            righe.append({"chi": "io", "testo": testo})
            atteso = True
        elif atteso:
            righe.append({"chi": "lui", "testo": testo})
            atteso = False
        else:
            annuncio = testo
    return righe[-massimo:]


def quadro():
    """Dati per i pannelli: chi ti aspetta e le sessioni aperte (i consumi non si mostrano piu', #98)."""
    sessioni = modulo_cervello.leggi_sessioni() or []
    gruppi = leggi_gruppi()
    schede = schede_sessioni(sessioni, gruppi=gruppi)
    return {"attese": completa_attese(attese(sessioni), schede), "sessioni": schede, "gruppi": elenco_gruppi(gruppi, schede),
            "dialogo": dialogo_recente(list(_cervello.storico)),
            "pausa": stato_pausa(), "silenzio": bool(_cervello.silenzio()), "avvisi_ogni": avvisi_ogni(), "collaudo": _collaudo.fase, "guida": _collaudo.stato_guida(),
            "calibrato": bool(modulo_cervello.leggi_impostazioni().get(modulo_cervello.chiave_lingua("calibrato"))),
            "lingua": lingua(),
            "issue": issue_github.in_coda(issue_github.leggi(),
                                          modulo_cervello.leggi_impostazioni().get("issue_in_coda")),
            "microfono": {"soglia": modulo_cervello.leggi_impostazioni().get("soglia_microfono"),
                          "fine_frase_ms": modulo_cervello.profilo_voce().get("fine_frase_ms"),
                          "eco": modulo_cervello.profilo_voce().get("eco")}}



class Gestore(BaseHTTPRequestHandler):
    server_version = "Faccia/1.0"

    def log_message(self, formato, *argomenti):
        pass  # niente righe di log per ogni richiesta

    def _invia(self, codice, corpo, tipo="application/json; charset=utf-8"):
        if isinstance(corpo, str):
            corpo = corpo.encode("utf-8")
        self.send_response(codice)
        self.send_header("Content-Type", tipo)
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(corpo)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _errore(self, codice, messaggio):
        self._invia(codice, json.dumps({"errore": messaggio}))

    def _provenienza_ok(self, percorso):
        """Accetta solo la pagina della faccia, i programmi locali e, per i
        consumi, l'estensione Chrome. Blocca gli altri siti aperti nel browser
        e i trucchi sul nome del server (DNS rebinding)."""
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host not in ("127.0.0.1", "localhost"):
            return False
        origine = self.headers.get("Origin")
        if origine and origine.startswith("chrome-extension://"):
            return percorso in ("/api/consumi", "/api/estensione", "/api/calendario/eventi") \
                or percorso.startswith("/api/chat/")
        if origine and urlparse(origine).hostname not in ("127.0.0.1", "localhost"):
            return False
        sito = self.headers.get("Sec-Fetch-Site")
        return not sito or sito in ("same-origin", "none")

    def _corpo(self, massimo=8_000_000):
        lunghezza = int(self.headers.get("Content-Length") or 0)
        if lunghezza <= 0 or lunghezza > massimo:
            return b""
        return self.rfile.read(lunghezza)

    def do_GET(self):
        percorso = urlparse(self.path).path
        if not self._provenienza_ok(percorso):
            self._errore(403, "provenienza non ammessa")
            return
        if percorso in ("/", "/index.html"):
            self._file("index.html", "text/html; charset=utf-8")
        elif percorso == "/api/messaggi":
            segna_pagina_sveglia()
            if muto():  # zitto: i messaggi restano in coda per dopo
                self._invia(200, json.dumps({"messaggi": [], "muto": True}))
                return
            self._invia(200, json.dumps({"messaggi": messaggi_per_la_pagina(), "muto": False}))
        elif percorso == "/api/versione":
            self._invia(200, json.dumps({"versione": versione()}))
        elif percorso == "/api/estensione":
            self._invia(200, json.dumps({"versione": versione_estensione()}))
        elif percorso == "/api/stato":
            self._invia(200, json.dumps({"ok": True, "voce": VOCE,
                                         "whisper": MODELLO_WHISPER.exists()}))
        elif percorso == "/api/quadro":
            try:
                segna_viste((parse_qs(urlparse(self.path).query).get("viste") or [""])[0])
                self._invia(200, json.dumps(quadro(), ensure_ascii=False))
            except Exception as errore:  # noqa: BLE001
                self._errore(500, str(errore))
        else:
            self._file(percorso.lstrip("/"), None)

    def _file(self, nome, tipo):
        percorso = (CARTELLA / nome).resolve()
        if (not percorso.is_relative_to(CARTELLA) or not percorso.is_file()
                or any(parte.startswith(".") for parte in percorso.relative_to(CARTELLA).parts)):
            self._errore(404, "non trovato")
            return
        if tipo is None:
            tipo = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
                    ".js": "application/javascript; charset=utf-8",
                    ".svg": "image/svg+xml", ".png": "image/png",
                    ".wav": "audio/wav", ".json": "application/json"}.get(percorso.suffix, "application/octet-stream")
        self._invia(200, percorso.read_bytes(), tipo)

    def do_POST(self):
        percorso = urlparse(self.path).path
        if not self._provenienza_ok(percorso):
            self._errore(403, "provenienza non ammessa")
            return
        corpo = self._corpo()
        try:
            if percorso == "/api/parla":
                dato = json.loads(corpo or b"{}")
                if muto():
                    registra("parla-zitto", testo=testo_per_registro(dato.get("testo", "")))
                    self._errore(423, "voce spenta")
                    return
                inizio = time.time()
                byte_wav = parla_wav(dato.get("testo", ""), dato.get("velocita"))
                registra("parla", testo=testo_per_registro(dato.get("testo", "")),
                         secondi_voce=round(time.time() - inizio, 1))
                self._invia(200, byte_wav, "audio/wav")
            elif percorso == "/api/ascolta":
                voce = _collaudo.voce_corrente()
                addestra_nome = bool(voce) and _collaudo.modo in modulo_collaudo.MODI_NOME
                if voce:   # le frasi della calibrazione e del nome restano sul Mac, per misure
                    salva_audio_etichettato(corpo, voce, addestra_nome)
                inizio = time.time()
                aspetta_nome = parse_qs(urlparse(self.path).query).get("nome") == ["1"]
                # addestramento del nome: trascritto come quando aspetta il nome (#182)
                testo = trascrivi(corpo, grande=aspetta_nome or addestra_nome)
                if addestra_nome and not testo:
                    _collaudo.senza_testo()   # una chiamata non sentita: conta come persa
                if testo:
                    _ultimi_audio.append((testo, corpo))
                registra("ascolto", testo=testo, audio_kb=len(corpo) // 1024,
                         secondi_trascrizione=round(time.time() - inizio, 1))
                chiamato, resto = nome_in_ascolto(testo)
                if _collaudo.fase == "sveglie" and testo:   # prova del nome: chiamato senza volerlo? (#185)
                    chiamato, resto = conta_sveglia(testo)
                if aspetta_nome:
                    nota_ascolto_nome(testo, chiamato)
                self._invia(200, json.dumps({"testo": testo, "chiamato": chiamato, "resto": resto}))
            elif percorso == "/api/messaggio":
                dato = json.loads(corpo or b"{}")
                testo = (dato.get("testo") or "").strip()
                if not testo:
                    self._errore(400, "testo vuoto")
                    return
                registra("messaggio-da-fuori", testo=testo, da=dato.get("da") or "opencode")
                with _coda_lock:
                    _coda.append({"testo": testo, "da": dato.get("da") or "opencode"})
                self._invia(200, json.dumps({"ok": True}))
            elif percorso == "/hooks/opencode":
                uscita = gestisci_opencode(json.loads(corpo or b"{}"))
                self._invia(200, json.dumps(uscita) if uscita else b"")
            elif percorso == "/hooks/opencode/risposto":
                self._invia(200, json.dumps({"chiusa": opencode_risposto(json.loads(corpo or b"{}"))}))
            elif percorso == "/hooks/claude":
                # hook http di Claude Code: risposta vuota = chiedi nel terminale
                uscita = gestisci_hook(json.loads(corpo or b"{}"))
                self._invia(200, json.dumps(uscita) if uscita else b"")
            elif percorso == "/api/evento":
                # eventi della pagina: interruzioni, errori, ricaricamenti, accensioni
                dato = json.loads(corpo or b"{}")
                registra("pagina-" + re.sub(r"[^a-z-]", "", str(dato.get("tipo") or "evento"))[:30],
                         dettaglio=str(dato.get("dettaglio") or "")[:500])
                self._invia(200, json.dumps({"ok": True}))
            elif percorso == "/api/sentita":   # la voce comincia a dire questo messaggio
                arrivata = time.time()   # prima di aspettare il cervello (#158)
                dato = json.loads(corpo or b"{}")
                voce_cominciata(dato.get("numero"), dato.get("id"), arrivata)
                self._invia(200, json.dumps({"ok": True}))
            elif percorso == "/api/rimetti":   # avvisi non cominciati: si diranno dopo (#132)
                rimetti(json.loads(corpo or b"{}").get("id"))
                self._invia(200, json.dumps({"ok": True}))
            elif percorso == "/api/consumi":
                salva_consumo(json.loads(corpo or b"{}"))
                self._invia(200, json.dumps({"ok": True}))
            elif percorso == "/api/collaudo":
                dato = json.loads(corpo or b"{}")
                with _cervello_lock:
                    if dato.get("azione") == "avvia":
                        esito = {"risposta": _collaudo.avvia("calibrazione"), "comando": "misura-silenzio",
                                 "secondi": modulo_collaudo.SILENZIO_SECONDI}
                    elif dato.get("azione") == "collaudo":
                        esito = {"risposta": _collaudo.avvia("collaudo")}
                    elif dato.get("azione") == "ripeti":
                        esito = {"risposta": _collaudo.ripeti()}
                    elif dato.get("azione") == "chiudi":
                        _collaudo.chiudi()
                        esito = {"risposta": ""}
                    elif dato.get("tipo") == "silenzio":
                        esito = {"risposta": _collaudo.silenzio(dato.get("medio") or 0, dato.get("p95") or 0,
                                                                dato.get("massimo") or 0, dato.get("eco"))}
                        registra("collaudo-silenzio", **{k: dato.get(k) for k in ("medio", "p95", "massimo")})
                    elif dato.get("azione") == "ferma":
                        esito = {"risposta": _collaudo.ferma()}
                    else:
                        esito = {"risposta": "", "fase": _collaudo.fase}
                self._invia(200, json.dumps(esito, ensure_ascii=False))
            elif percorso == "/api/chat/non-letti":
                ricevi_chat(json.loads(corpo or b"{}"))
                self._invia(200, json.dumps({"ok": True}))
            elif percorso == "/api/lingua":
                dato = json.loads(corpo or b"{}")
                if dato.get("lingua") in modulo_testi.LINGUE:
                    modulo_cervello.imposta("lingua", dato["lingua"])
                    registra("lingua", lingua=dato["lingua"])
                self._invia(200, json.dumps({"lingua": lingua()}))
            elif percorso == "/api/calendario/eventi":
                self._invia(200, json.dumps(ricevi_calendario(json.loads(corpo or b"{}"))))
            elif percorso == "/api/calendario/conferma":
                chiave = str(json.loads(corpo or b"{}").get("chiave") or "")
                self._invia(200, json.dumps({"confermato": bool(chiave) and conferma_calendario(chiave)}))
            elif percorso == "/api/nascondi":
                voce = nascondi(str(json.loads(corpo or b"{}").get("chiave") or ""))
                self._invia(200, json.dumps({"nascosta": voce is not None}))
            elif percorso == "/api/silenzio":   # il pulsante «Riattiva gli avvisi»
                _cervello.imposta_silenzio(None)
                self._invia(200, json.dumps({"silenzio": False}))
            elif percorso == "/api/pausa":
                dato = json.loads(corpo or b"{}")
                self._invia(200, json.dumps(imposta_pausa(dato.get("attiva"), dato.get("solo"))))
            elif percorso == "/api/issue/coda":
                dato = json.loads(corpo or b"{}")
                try:
                    elenco = issue_github.cambia_coda(modulo_cervello.leggi_impostazioni().get("issue_in_coda"),
                                                      dato.get("repo"), bool(dato.get("in_coda")))
                except ValueError as errore:
                    self._errore(400, str(errore))
                    return
                modulo_cervello.imposta("issue_in_coda", elenco)
                self._invia(200, json.dumps({"ok": True, "in_coda": elenco}))
            elif percorso == "/api/gruppo":
                dato = json.loads(corpo or b"{}")
                try:
                    imposta_gruppo(dato.get("titolo"), dato.get("gruppo"))
                except (OSError, ValueError) as errore:
                    self._errore(409, str(errore))
                    return
                self._invia(200, json.dumps({"ok": True}))
            elif percorso == "/api/credenziale":
                dato = json.loads(corpo or b"{}")
                try:
                    servizio = salva_credenziale(dato.get("domanda_id"), dato.get("nome"), dato.get("valore"))
                except RuntimeError as errore:
                    self._errore(502, str(errore))
                    return
                finally:
                    dato = corpo = None
                frase = t("Salvata nel Portachiavi come %s. Mandato.") % servizio
                _in_coda({"testo": frase, "da": "domande"})
                self._invia(200, json.dumps({"ok": True, "servizio": servizio}))
            elif percorso == "/api/cervello":
                arrivato = time.time()   # prima di aspettare il cervello (#158)
                dato = json.loads(corpo or b"{}")
                testo = (dato.get("testo") or "").strip()
                if not testo:
                    self._errore(400, "testo vuoto")
                    return
                if dato.get("interrotto") and solo_stop(testo):
                    registra("stop-dopo-interruzione", testo=testo)
                    self._invia(200, json.dumps({"risposta": ""}))
                    return
                esito = risposta_cervello(testo, dato, arrivato)
                self._invia(200, json.dumps(esito, ensure_ascii=False))
            else:
                self._errore(404, "non trovato")
        except ValueError as errore:
            self._errore(400, str(errore))
        except subprocess.TimeoutExpired:
            self._errore(504, "trascrizione troppo lenta")
        except Exception as errore:  # noqa: BLE001
            log("errore: %r" % (errore,))
            registra("errore-server", percorso=percorso, errore=repr(errore)[:300])
            self._errore(500, str(errore))


def avvia(porta):
    indirizzo = "http://127.0.0.1:%d/" % porta
    log("faccia su " + indirizzo)
    print(indirizzo, flush=True)
    try:
        server = ThreadingHTTPServer(("127.0.0.1", porta), Gestore)
    except OSError as errore:
        log("porta %d occupata (%s): chiudi l'altra faccia o usa FACCIA_PORTA" % (porta, errore))
        sys.exit(1)
    threading.Thread(target=sorveglia_attese, daemon=True).start()
    threading.Thread(target=sorveglia_domande, daemon=True).start()
    threading.Thread(target=sorveglia_calendario, daemon=True).start()
    threading.Thread(target=accendi_whisper_caricati, daemon=True).start()
    threading.Thread(target=accendi_apple, daemon=True).start()
    atexit.register(spegni_whisper_caricati)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))   # «ciro riavvia»: spegne anche i whisper-server
    server.serve_forever()


if __name__ == "__main__":
    preferita = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("FACCIA_PORTA") or 8765)
    avvia(preferita)
