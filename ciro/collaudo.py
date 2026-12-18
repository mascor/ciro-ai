"""Calibration («Ciro, calibrati») and acceptance test («Ciro, collaudo»), led by Ciro.

Calibration (about 40 s): 5 s of silence measured by the page, then 5 phrases to
repeat. The microphone threshold comes from the room noise AND the voice; misheard
single letters are learned as aliases. Acceptance test: 3 tasks with the test
sessions prova-ciro and prova-due, answered through the normal paths.

Name training («Ciro, impara il nome», #182): 20 calls in 4 conditions, then 10 normal
phrases that must not wake him; the calls teach the name variants, a variant that a
normal phrase also matches is forgotten. The server keeps the audio on the Mac.

Name test («Ciro, prova il nome», #185): the 20 calls without learning anything, then 10
minutes of normal talk in which every wake is a false wake. M19 is met with at least 19
calls heard and no false wake.

Phases: spento, silenzio, frasi, compiti, sveglie, fine (result shown until closed).
The server calls tick() every 2 s; the brain hands the user's words to gestisci()
(during silenzio and frasi they are not commands). See docs/calibration-design.md.
"""

import re
import statistics
import time
import unicodedata
from datetime import datetime
from pathlib import Path

import cervello as modulo_cervello
from testi import lingua, per_lingua, t

FRASI = ["uno", "due", "sì", "no", "ehi ciro", "ehi ciro", "ehi ciro", "uno per prova due",
         "come stanno le sessioni oggi"]
NOME_DETTO = ("ehi ciro", "hey ciro")   # come whisper scrive il nome in questa voce: varianti apprese
FRASE_LIBERA = FRASI[-1]   # misura le pause e il riconoscimento delle frasi libere
FRASI_EN = ["one", "two", "yes", "no", "hey ciro", "hey ciro", "hey ciro", "one for test two",
            "how are the sessions today"]
NUMERI_EN = {"0": "zero", "1": "one", "2": "two", "3": "three"}
# name training (#182): (condition, phrase) x 5, then phrases that must NOT wake him.
# The negatives are everyday talk that the fixed name rules do not take (tested).
NOME_CONDIZIONI = [("Da vicino, con voce normale.", "ehi ciro"),
                   ("Ora dall'altra parte della stanza.", "ehi ciro"),
                   ("Ora a voce bassa.", "ehi ciro"),
                   ("Ora il nome e poi una richiesta.", "ehi ciro, come va?")]
NOME_CONDIZIONI_EN = [("Close by, in your normal voice.", "hey ciro"),
                      ("Now from across the room.", "hey ciro"),
                      ("Now quietly.", "hey ciro"),
                      ("Now the name and then a request.", "hey ciro, how are you?")]
NOME_RICHIESTA = {"it": "come va", "en": "how are you"}
NOME_PER_CONDIZIONE = 5
NOME_NORMALI = ["il giro d'italia", "ehi chiara vieni qui", "ciao a tutti", "che ore sono", "tira il freno",
                "chiamo piero dopo", "ne parlavo con ciro ieri", "hai finito", "metti la musica",
                "domani vado a roma"]
NOME_NORMALI_EN = ["the tour de france", "hey clara come here", "hello everyone", "what time is it",
                   "pull the brake", "i'll call peter later", "i talked about ciro yesterday", "are you done",
                   "play some music", "tomorrow i'm going to rome"]
SILENZIO_SECONDI = 5
SVEGLIE_SECONDI = 600          # name test: 10 minutes of normal talk (#185)
PROVA_NOME_MINIMO = 19         # calls out of 20 to pass the name test (M19)
MODI_NOME = ("nome", "prova-nome")
PROGETTI_PROVA = ["prova-ciro", "prova-due"]
ATTESA_FRASE = 20.0
ATTESA_COMPITO = 90.0
ESITO_VISIBILE = 120.0
OPZIONI = {"A": "procedi", "B": "fermati"}
NUMERI = {"0": "zero", "1": "uno", "2": "due", "3": "tre"}
STOP_RE = re.compile(r"^(?:basta|(?:basta|ferma|stop|interrompi)(?: la| il| l)? (?:calibrazione|collaudo|prova"
                     r"|addestramento)|stop (?:the )?(?:calibration|acceptance test|test|training))$")
PROMPT_COMPITI = [
    "Primo compito: rispondi uno alla domanda che arriva.",
    "Secondo compito: ora correggi, di' rispondi due.",
    "Terzo compito: arrivano due domande. Di' uno per prova due, poi due per prova ciro.",
]
PROMPT_COMPITI_EN = [
    "First task: answer one to the question that comes.",
    "Second task: now correct it, say answer two.",
    "Third task: two questions are coming. Say one for prova due, then two for prova ciro.",
]
SPIEGAZIONE_COMPITI_EN = [
    "Answer «one» to prova-ciro's question",
    "Say «answer two» to correct it",
    "Say «one for prova due», then «two for prova ciro»",
]
SPIEGAZIONE_COMPITI = [
    "Rispondi «uno» alla domanda di prova-ciro",
    "Di' «rispondi due» per correggere",
    "Di' «uno per prova due», poi «due per prova ciro»",
]


def detta(frase, inizio="Di': "):
    inizio = t(inizio)
    """How Ciro asks for a phrase: one sentence, a single letter as «la A»
    (a letter alone is hard to understand with a synthetic voice)."""
    return inizio + ("la " + frase if len(frase) == 1 and lingua() == "it" else frase) + "."


def normalizza(testo):
    testo = unicodedata.normalize("NFKD", (testo or "").lower())
    testo = "".join(c for c in testo if not unicodedata.combining(c))
    testo = re.sub(r"[^a-z0-9 ]+", " ", testo.replace("-", " "))
    numeri = NUMERI_EN if lingua() == "en" else NUMERI
    return " ".join(numeri.get(p, p) for p in testo.split())


class Collaudo:
    def __init__(self, dire, stato_pausa, imposta_pausa, cartella, orologio=time.time,
                 righe_registro=None, dopo_calibrazione=None, dopo_nome=None):
        self.dire = dire                   # dire(frase, **extra): Ciro says it (server queue)
        self.stato_pausa = stato_pausa
        self.imposta_pausa = imposta_pausa
        self.cartella = Path(cartella)
        self.orologio = orologio
        self.righe_registro = righe_registro or (lambda dal: [])
        self.dopo_calibrazione = dopo_calibrazione   # es. scelta automatica del modello
        self.dopo_nome = dopo_nome                   # after the name training (the name bench, #183)
        self.fase = "spento"
        self._azzera()

    def _azzera(self):
        self.frasi = per_lingua(FRASI, FRASI_EN)
        self.prompt_compiti = per_lingua(PROMPT_COMPITI, PROMPT_COMPITI_EN)
        self.spiegazioni = per_lingua(SPIEGAZIONE_COMPITI, SPIEGAZIONE_COMPITI_EN)
        self.modo = None
        self.inizio_testo = ""
        self.pausa_prima = None
        self.rumore = {}
        self.livelli = []
        self.pause = []
        self.frasi_sentite = []
        self.indice = 0
        self.tentativi = []
        self.ultima = None
        self.chiesta = 0.0
        self.ripetuta = False
        self.compiti = []
        self.compito = 0
        self.domande = {}
        self.riepilogo = ""
        self.finito = 0.0
        self.voci_nome = []        # name training: one {frase, chiamata, condizione} per phrase
        self.dimenticate = []      # learned variants removed because a normal phrase matched them
        self.sveglie = []          # name test: (seconds from the start of the talk, text) of each false wake
        self.inizio_sveglie = 0.0

    @property
    def attivo(self):
        return self.fase in ("silenzio", "frasi", "compiti", "sveglie")

    # ------------------------------------------------------------ start / stop
    def avvia(self, modo="calibrazione"):
        self._azzera()
        self.modo = modo
        self.inizio_testo = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.pausa_prima = self.stato_pausa()
        self.imposta_pausa(True, PROGETTI_PROVA)
        if modo in MODI_NOME:
            self.voci_nome = voci_nome()
            if modo == "prova-nome":   # the test: only the calls, nothing learned
                self.voci_nome = [v for v in self.voci_nome if v["chiamata"]]
            self.frasi = [v["frase"] for v in self.voci_nome]
            self.fase = "frasi"
            self._chiedi_frase()
            inizio = t("Imparo come dici il mio nome: venti chiamate, poi dieci frasi normali.") if modo == "nome" \
                else t("Prova del nome: venti chiamate, poi dieci minuti di conversazione normale.")
            return inizio + " " + self._detta_nome()
        if modo == "collaudo":
            self.fase = "compiti"
            self._avvia_compito(0)
            return t("Inizio il collaudo: tre compiti, ti dico io cosa fare.")
        self.fase = "silenzio"
        return t("Inizio la calibrazione: ti guido io. Prima resta in silenzio per cinque secondi.")

    def ferma(self):
        self._chiudi_domande()
        self._ripristina_pausa()
        self.fase = "spento"
        if self.modo == "nome":
            return t("Addestramento del nome fermato.")
        if self.modo == "prova-nome":
            return t("Prova del nome fermata.")
        return t("Collaudo fermato.") if self.modo == "collaudo" else t("Calibrazione fermata.")

    # ------------------------------------------------------------ name training (#182)
    def voce_corrente(self):
        """The label of the phrase being asked, for the audio the server keeps (or None)."""
        if self.fase != "frasi" or self.indice >= len(self.frasi):
            return None
        if self.modo in MODI_NOME:
            return dict(self.voci_nome[self.indice])
        return {"frase": self.frasi[self.indice]}

    def _detta_nome(self, inizio="Di': "):
        """The phrase to say; the condition is announced when it changes."""
        voce = self.voci_nome[self.indice]
        if self.indice == 0 or self.voci_nome[self.indice - 1]["condizione"] != voce["condizione"]:
            return voce["condizione"] + " " + detta(voce["frase"], inizio)
        return detta(voce["frase"], inizio)

    def _uguale_nome(self, sentita):
        import nome as modulo_nome
        voce = self.voci_nome[self.indice]
        chiamato = modulo_nome.togli_nome(sentita)[0]
        if not voce["chiamata"]:   # a normal phrase: it must not wake him
            if chiamato:
                tolta = modulo_nome.dimentica_variante(sentita)
                if tolta:
                    self.dimenticate.append(tolta)
            return not chiamato
        if chiamato or self.modo == "prova-nome":   # the test learns nothing
            return chiamato
        if "," not in voce["frase"]:   # the name alone, written another way: learned as before (#39)
            return modulo_nome.impara_variante(sentita)
        richiesta = NOME_RICHIESTA[lingua()]
        parole = sentita.split()   # «Quacca come va?»: the words before the request are the name
        for quante in (1, 2, 3):
            if len(parole) > quante and normalizza(" ".join(parole[quante:])) == richiesta:
                return modulo_nome.impara_variante(" ".join(parole[:quante]))
        return False

    def senza_testo(self):
        """Name training: nothing understood (Apple and whisper heard nothing). For a call it
        is a missed call, the next phrase follows (the page asks it); a normal phrase is asked
        again. True if consumed."""
        if self.modo not in MODI_NOME or self.fase != "frasi" or not self.voci_nome[self.indice]["chiamata"]:
            return False
        self.tentativi.append("")
        self.ultima = {"attesa": self.frasi[self.indice], "sentito": "", "ok": False}
        self._registra_frase(False)
        if self.indice < len(self.frasi):
            self._chiedi_frase()
        else:
            frase = self._prossima_frase()   # the last call of the name test: the normal talk starts
            if frase:
                self.dire(frase)
        return True

    def _inizia_sveglie(self):
        self.fase = "sveglie"
        self.inizio_sveglie = self.orologio()
        return t("Ora parla normalmente per dieci minuti, senza chiamarmi. Ti dico io quando e' finita.")

    def sveglia(self, testo):
        """Name test: Ciro heard his name during the normal talk: a false wake."""
        if self.fase == "sveglie":
            self.sveglie.append((round(self.orologio() - self.inizio_sveglie), testo))

    def _fine_prova_nome(self):
        sentite = sum(1 for r in self.frasi_sentite if r["ok"])
        frase = t("Prova del nome: %d chiamate su %d; sveglie sbagliate in dieci minuti: %d.") % (
            sentite, len(self.frasi), len(self.sveglie))
        riuscita = sentite >= PROVA_NOME_MINIMO and not self.sveglie
        frase += " " + (t("Obiettivo raggiunto.") if riuscita else t("Obiettivo non ancora raggiunto."))
        self._chiudi(frase)

    def _fine_nome(self):
        chiamate = [r for r, v in zip(self.frasi_sentite, self.voci_nome) if v["chiamata"]]
        normali = [r for r, v in zip(self.frasi_sentite, self.voci_nome) if not v["chiamata"]]
        sentite = sum(1 for r in chiamate if r["ok"])
        sveglie = sum(1 for r in normali if not r["ok"] and any(r["tentativi"]))
        frase = t("Nome: ti ho riconosciuto %d chiamate su %d") % (sentite, len(chiamate))
        frase += t(", e %d frasi normali su %d mi avrebbero svegliato.") % (sveglie, len(normali))
        self._chiudi(frase)
        if self.dopo_nome:
            self.dopo_nome()

    def chiudi(self):
        """The user closed the result card."""
        if self.fase == "fine":
            self.fase = "spento"

    def ripeti(self):
        """What Ciro asked last, to say it again (button «Ripeti»)."""
        if self.fase == "frasi":
            self.chiesta = self.orologio()
            return self._detta_nome() if self.modo in MODI_NOME else detta(self.frasi[self.indice])
        if self.fase == "compiti":
            return self.prompt_compiti[self.compito]
        if self.fase == "sveglie":
            return t("Parla normalmente, senza chiamarmi.")
        if self.fase == "silenzio":
            return t("Resta in silenzio per cinque secondi.")
        return ""

    def _ripristina_pausa(self):
        prima = self.pausa_prima or {"attiva": False, "solo": []}
        self.imposta_pausa(prima.get("attiva"), prima.get("solo"))

    # ------------------------------------------------------------ guide card
    def stato_guida(self):
        if self.fase == "spento":
            return None
        if self.fase == "fine" and self.orologio() - self.finito > ESITO_VISIBILE:
            self.fase = "spento"
            return None
        if self.fase == "silenzio":
            return {"fase": "silenzio", "titolo": t("Calibrazione · silenzio"), "dire": "",
                    "spiegazione": t("Resta in silenzio"), "secondi": SILENZIO_SECONDI}
        if self.fase == "sveglie":
            restano = max(0, round(SVEGLIE_SECONDI - (self.orologio() - self.inizio_sveglie)))
            return {"fase": "sveglie", "titolo": t("Prova del nome · conversazione normale"),
                    "spiegazione": t("Parla normalmente, non chiamarmi: ancora %d minuti") % max(1, -(-restano // 60)),
                    "sveglie": len(self.sveglie), "secondi": restano}
        if self.fase == "frasi" and self.modo in MODI_NOME:
            voce = self.voci_nome[self.indice]
            titolo = t("Nome · chiamate e frasi normali") if self.modo == "nome" else t("Prova del nome · chiamate")
            return {"fase": "frasi", "titolo": titolo, "passo": self.indice + 1,
                    "totale": len(self.frasi), "dire": self.frasi[self.indice], "ultima": self.ultima,
                    "spiegazione": voce["condizione"] if voce["chiamata"] else t("Frase normale, non chiamarmi:"),
                    "esiti": [r["ok"] for r in self.frasi_sentite]}
        if self.fase == "frasi":
            return {"fase": "frasi", "titolo": t("Calibrazione · frasi"), "passo": self.indice + 1,
                    "totale": len(self.frasi), "dire": self.frasi[self.indice], "ultima": self.ultima,
                    "esiti": [r["ok"] for r in self.frasi_sentite]}
        if self.fase == "compiti":
            return {"fase": "compiti", "titolo": t("Collaudo · compito %d di %d") % (self.compito + 1, len(self.prompt_compiti)),
                    "passo": self.compito + 1, "totale": len(self.prompt_compiti),
                    "dire": "", "spiegazione": self.spiegazioni[self.compito],
                    "esiti": [c["ok"] for c in self.compiti if c["ok"] is not None]}
        titolo = {"collaudo": t("Collaudo finito"), "nome": t("Addestramento del nome finito"),
                  "prova-nome": t("Prova del nome finita")}
        return {"fase": "fine", "titolo": titolo.get(self.modo, t("Calibrazione finita")),
                "riepilogo": self.riepilogo}

    # ------------------------------------------------------------ calibration
    def silenzio(self, medio, p95, massimo, eco=None):
        if self.fase != "silenzio":
            return ""
        self.rumore = {"medio": float(medio), "p95": float(p95), "massimo": float(massimo)}
        if eco:
            self.rumore["eco"] = float(eco)
        provvisoria = round(max(0.008, 3 * float(medio)), 4)
        modulo_cervello.imposta("soglia_microfono", provvisoria)
        self.rumore["soglia"] = provvisoria
        self.fase = "frasi"
        self._chiedi_frase()
        return detta(self.frasi[0], "Ora ripeti dopo di me: ")

    def _chiedi_frase(self):
        self.chiesta = self.orologio()
        self.ripetuta = False
        self.tentativi = []

    def _uguale(self, attesa, sentita):
        if attesa in NOME_DETTO:   # «Ehi Ciro»: riconosciuto, oppure imparato com'e' scritto
            import nome as modulo_nome
            return modulo_nome.togli_nome(sentita) == (True, "") or modulo_nome.impara_variante(sentita)
        a, s = normalizza(attesa), normalizza(sentita)
        s = normalizza(modulo_cervello.sentito_come(s))     # «Do we?» for «due» (#40)
        if a == s:
            return True
        if attesa == self.frasi[-1]:   # frase lunga: basta la maggior parte delle parole
            parole = a.split()
            return sum(1 for p in parole if p in s.split()) >= 0.6 * len(parole)
        if len(a) == 1 and s:
            appresi = dict(modulo_cervello.leggi_impostazioni().get("alias_lettere") or {})
            alias = dict(modulo_cervello.LETTERE_SENTITE)
            alias.update(appresi)
            if alias.get(s) == a or (len(s) <= 3 and " " not in s and s.startswith(a)):
                appresi[s] = a
                modulo_cervello.imposta("alias_lettere", appresi)
                return True
        return False

    def _registra_frase(self, ok):
        if ok and self.modo not in MODI_NOME:   # i tentativi sbagliati prima di quello giusto: errori tipici di questa voce
            for sbagliato in self.tentativi[:-1]:
                if len(normalizza(sbagliato)) <= 3:
                    modulo_cervello.impara_confusione(sbagliato, self.frasi[self.indice])
        self.frasi_sentite.append({"attesa": self.frasi[self.indice], "ok": ok, "tentativi": list(self.tentativi),
                                   "secondi": round(self.orologio() - self.chiesta, 1)})
        self.indice += 1

    def _prossima_frase(self):
        if self.indice < len(self.frasi):
            self._chiedi_frase()
            return self._detta_nome() if self.modo in MODI_NOME else detta(self.frasi[self.indice])
        if self.modo == "prova-nome":
            return self._inizia_sveglie()
        if self.modo == "nome":
            self._fine_nome()
        else:
            self._fine_calibrazione()
        return ""

    def _fine_calibrazione(self):
        voce = statistics.median(self.livelli) if self.livelli else 0.0
        # tra il rumore medio e la voce (media geometrica): un picco nel silenzio
        # (eco, un colpo) non alza la soglia; mai oltre meta' della voce
        rumore = self.rumore.get("medio", 0.0)
        if voce:
            soglia = round(max(0.008, min((rumore * voce) ** 0.5, 0.5 * voce)), 4)
        else:
            soglia = round(max(0.008, 3 * rumore), 4)
        modulo_cervello.imposta("soglia_microfono", soglia)
        modulo_cervello.imposta(modulo_cervello.chiave_lingua("calibrato"), True)   # la prima volta parte da sola
        self.rumore["soglia"] = soglia
        self.rumore["voce"] = voce
        profilo = {}
        if len(self.pause) >= 3:   # fine frase su misura: le pause dentro le sue frasi
            ordinate = sorted(self.pause)
            p90 = ordinate[min(len(ordinate) - 1, int(len(ordinate) * 0.9))]
            profilo["fine_frase_ms"] = max(600, min(1200, p90 + 250))
        elif not self.pause and len(self.frasi_sentite) >= 4:
            profilo["fine_frase_ms"] = 700   # parla senza pause: si puo' aspettare meno
        if self.rumore.get("eco"):
            profilo["eco"] = self.rumore["eco"]
        if profilo:
            modulo_cervello.aggiorna_profilo(**profilo)
        self.rumore.update(profilo)
        capite = sum(1 for r in self.frasi_sentite if r["ok"])
        frase = t("Calibrazione finita: ti ho capito %d frasi su %d.") % (capite, len(self.frasi))
        if voce and voce < 5 * rumore:
            frase += t(" Parli piano rispetto al rumore: avvicinati al microfono.")
        self._chiudi(frase)
        if self.dopo_calibrazione:
            self.dopo_calibrazione()

    def gestisci(self, testo, livello=None, pause=None):
        """The user's words: consumed during silenzio and frasi (dict), otherwise None."""
        if not self.attivo:
            return None
        if STOP_RE.match(normalizza(testo)):
            return {"risposta": self.ferma(), "azione": None, "mandato": False}
        if self.fase == "silenzio":
            return {"risposta": t("Aspetta, sto misurando il silenzio."), "azione": None, "mandato": False}
        if self.fase == "sveglie":   # normal talk that reached the brain: not a command
            return {"risposta": "", "azione": None, "mandato": False}
        if self.fase == "compiti":
            if self.compito < len(self.compiti):
                self.compiti[self.compito]["turni"] += 1
            return None
        if livello:
            self.livelli.append(float(livello))
        self.pause.extend(int(p) for p in (pause or []) if 0 < int(p) < 3000)
        self.tentativi.append(testo)
        ok = self._uguale_nome(testo) if self.modo in MODI_NOME else self._uguale(self.frasi[self.indice], testo)
        self.ultima = {"attesa": self.frasi[self.indice], "sentito": testo, "ok": ok}
        if ok or self.ripetuta or self.modo in MODI_NOME:   # name training: one try each, it is a measure
            self._registra_frase(ok)
            prossima = self._prossima_frase()
            return {"risposta": prossima, "azione": None, "mandato": False}
        self.ripetuta = True
        self.chiesta = self.orologio()
        return {"risposta": t("Non ho capito bene. %s") % detta(self.frasi[self.indice], "Ripeti: "),
                "azione": None, "mandato": False}

    # ------------------------------------------------------------ acceptance test
    def _moduli(self):
        return modulo_cervello._moduli_posta()

    def _chiedi(self, progetto, numero):
        posta, _, _ = self._moduli()
        return posta.chiedi(progetto, "Collaudo %s" % numero, "Collaudo, compito %s: procedo?" % numero,
                            dict(OPZIONI), "scelta", "il collaudo di Ciro", raccomanda="A",
                            testo="Collaudo di Ciro: nessun lavoro vero dipende da questa risposta.")

    def _avvia_compito(self, indice):
        self.compito = indice
        self.compiti.append({"numero": indice + 1, "inizio": self.orologio(), "turni": 0, "ok": None,
                             "dettaglio": ""})
        self.dire(self.prompt_compiti[indice])
        if indice == 0:
            self.domande["uno"] = self._chiedi("prova-ciro", "uno")
            self.compiti[0]["domanda"] = self.domande["uno"]
        elif indice == 2:
            self.domande["tre-ciro"] = self._chiedi("prova-ciro", "tre")
            self.domande["tre-due"] = self._chiedi("prova-due", "tre")

    def _scheda(self, chiave):
        _, domande, _ = self._moduli()
        try:
            return domande.leggi(self.domande[chiave])
        except Exception:  # noqa: BLE001
            return {}

    def _come_sessione(self, chiave):
        """The test session reads the answer like a real one."""
        posta, _, _ = self._moduli()
        scheda = self._scheda(chiave)
        try:
            posta.recepita(scheda["id"], scheda["progetto"])
            posta.risolta(scheda["id"], "collaudo")
        except Exception:  # noqa: BLE001
            pass

    def _esito_compito(self):
        fatte = ("risposta-consegnata", "recepita", "risolta")
        if self.compito == 0:
            scheda = self._scheda("uno")
            if scheda.get("stato") in fatte:
                scelta = (scheda.get("risposta") or {}).get("scelta")
                self._come_sessione("uno")
                return scelta == "A", "risposta %s" % scelta
        elif self.compito == 1:
            scheda = self._scheda("uno")
            if scheda.get("correzione"):
                return scheda["correzione"] == "B", "correzione %s" % scheda["correzione"]
        else:
            due, ciro = self._scheda("tre-due"), self._scheda("tre-ciro")
            if due.get("stato") in fatte and ciro.get("stato") in fatte:
                scelte = ((due.get("risposta") or {}).get("scelta"), (ciro.get("risposta") or {}).get("scelta"))
                self._come_sessione("tre-due")
                self._come_sessione("tre-ciro")
                return scelte == ("A", "B"), "prova-due %s, prova-ciro %s" % scelte
        return None

    def tick(self):
        if self.fase == "frasi":
            if self.orologio() - self.chiesta > ATTESA_FRASE:
                if not self.ripetuta:
                    self.ripetuta = True
                    self.chiesta = self.orologio()
                    ripeti = self._detta_nome("Ripeti: ") if self.modo in MODI_NOME \
                        else detta(self.frasi[self.indice], "Ripeti: ")
                    self.dire(t("Non ti ho sentito. %s") % ripeti)
                else:
                    self._registra_frase(False)
                    prossima = self._prossima_frase()
                    if prossima:
                        self.dire(prossima)
            return
        if self.fase == "sveglie":
            if self.orologio() - self.inizio_sveglie >= SVEGLIE_SECONDI:
                self._fine_prova_nome()
            return
        if self.fase != "compiti":
            return
        compito = self.compiti[self.compito]
        esito = self._esito_compito()
        if esito is None and self.orologio() - compito["inizio"] <= ATTESA_COMPITO:
            return
        compito["ok"], compito["dettaglio"] = esito if esito else (False, "tempo scaduto")
        compito["secondi"] = round(self.orologio() - compito["inizio"], 1)
        if self.compito + 1 < len(self.prompt_compiti):
            self._avvia_compito(self.compito + 1)
        else:
            self._fine_collaudo()

    def _fine_collaudo(self):
        righe = self.righe_registro(self.inizio_testo)
        trascrizioni = [v.get("secondi_trascrizione") or 0 for v in righe
                        if v.get("tipo") == "ascolto" and v.get("testo")]
        cervello = [v.get("secondi") or 0 for v in righe if v.get("tipo") == "cervello"]
        risposta = (statistics.mean(trascrizioni) if trascrizioni else 0) + \
                   (statistics.mean(cervello) if cervello else 0)
        riusciti = sum(1 for c in self.compiti if c["ok"])
        frase = t("Collaudo finito: %d compiti su %d") % (riusciti, len(self.prompt_compiti))
        if risposta:
            frase += t(", rispondo in circa %d secondi") % max(1, round(risposta))
        self._chiudi(frase + ".", trascrizioni, cervello)

    # ------------------------------------------------------------ end
    def _chiudi_domande(self):
        posta, domande, _ = self._moduli()
        for identificativo in self.domande.values():
            try:
                scheda = domande.leggi(identificativo)
                if scheda.get("stato") in ("ricevuta", "in-valutazione", "in-attesa", "risposta-consegnata"):
                    posta.annulla(identificativo, scheda["progetto"])
            except Exception:  # noqa: BLE001
                continue

    def _chiudi(self, frase, trascrizioni=(), cervello=()):
        self._chiudi_domande()
        self._ripristina_pausa()
        self.riepilogo = frase
        self.dire(frase + t(" Il rapporto e' nella cartella collaudi."))
        self._rapporto(trascrizioni, cervello)
        self.fase = "fine"
        self.finito = self.orologio()

    def _rapporto(self, trascrizioni, cervello):
        self.cartella.mkdir(parents=True, exist_ok=True)
        media = lambda xs: (sum(xs) / len(xs)) if xs else 0  # noqa: E731
        intestazione = {"collaudo": "COLLAUDO", "nome": "ADDESTRAMENTO DEL NOME",
                        "prova-nome": "PROVA DEL NOME"}.get(self.modo, "CALIBRAZIONE")
        righe = ["%s DI CIRO" % intestazione,
                 "Iniziato: %s" % self.inizio_testo, "", self.riepilogo, ""]
        if self.modo in MODI_NOME:
            for r, v in zip(self.frasi_sentite, self.voci_nome):
                righe.append("  %-3s %-8s %-22s sentito: %s" % (
                    "OK" if r["ok"] else "NO", "chiamata" if v["chiamata"] else "normale", r["attesa"],
                    " | ".join(x or "(niente)" for x in r["tentativi"]) or "(niente)"))
            import nome as modulo_nome
            righe += ["", "Varianti del nome: %s" % (modulo_nome.varianti() or "-"),
                      "Varianti tolte (svegliavano una frase normale): %s" % (self.dimenticate or "-")]
            if self.modo == "prova-nome":
                righe += ["", "Sveglie sbagliate nella conversazione normale: %d" % len(self.sveglie)]
                righe += ["  dopo %d s: %s" % (secondi, testo) for secondi, testo in self.sveglie]
        elif self.modo != "collaudo":
            righe += ["Rumore della stanza: medio %.4f, 95%% %.4f, massimo %.4f"
                      % (self.rumore.get("medio", 0), self.rumore.get("p95", 0), self.rumore.get("massimo", 0)),
                      "Voce (mediana delle frasi): %.4f" % self.rumore.get("voce", 0),
                      "Soglia del microfono: %.4f" % self.rumore.get("soglia", 0),
                      "Fine frase: %s ms (pause misurate: %s)" % (self.rumore.get("fine_frase_ms", "invariata"),
                                                                 self.pause or "-"),
                      "Eco della voce di Ciro: %s" % self.rumore.get("eco", "-"), ""]
            for r in self.frasi_sentite:
                righe.append("  %-3s %-18s sentito: %s" % ("OK" if r["ok"] else "NO", r["attesa"],
                                                         " | ".join(r["tentativi"]) or "(niente)"))
            righe += ["", "Alias imparati: %s" % (modulo_cervello.leggi_impostazioni().get("alias_lettere") or {}),
                      "Errori tipici della voce: %s" % (modulo_cervello.profilo_voce().get("confusioni") or {})]
        else:
            for c in self.compiti:
                righe.append("  compito %d: %s, %s, %d turni, %.0f s" % (
                    c["numero"], "OK" if c["ok"] else "NO", c["dettaglio"], c["turni"], c.get("secondi", 0)))
            righe += ["", "Tempi medi: trascrizione %.1f s, cervello %.1f s" % (media(trascrizioni), media(cervello))]
        nome = "%s-%s.txt" % (self.modo or "calibrazione", datetime.now().strftime("%Y%m%d-%H%M%S"))
        (self.cartella / nome).write_text("\n".join(righe) + "\n", encoding="utf-8")


def voci_nome():
    """The phrases of the name training, in order: the calls, then the normal phrases."""
    voci = [{"frase": frase, "chiamata": True, "condizione": condizione}
            for condizione, frase in per_lingua(NOME_CONDIZIONI, NOME_CONDIZIONI_EN)
            for _ in range(NOME_PER_CONDIZIONE)]
    return voci + [{"frase": frase, "chiamata": False, "condizione": "normale"}
                   for frase in per_lingua(NOME_NORMALI, NOME_NORMALI_EN)]
