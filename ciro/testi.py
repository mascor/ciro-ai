"""Ciro's language: Italian (the source texts) or English.

t("Italian text") returns the English text when the language is English. The language
is the setting "lingua" in ~/.config/faccia/impostazioni.json ("it" or "en"), or the
environment variable CIRO_LINGUA; Italian by default. Templates keep their %s/%d.
"""

import os

LINGUE = ("it", "en")
# models and voice per language: Kokoro voice and language, whisper language
VOCI = {"it": "im_nicola", "en": "am_michael"}
KOKORO = {"it": "it", "en": "en-us"}
WHISPER = {"it": "it", "en": "en"}


def lingua():
    try:
        import cervello
        valore = cervello.leggi_impostazioni().get("lingua")
    except Exception:  # noqa: BLE001
        valore = None
    valore = valore or os.environ.get("CIRO_LINGUA") or "it"
    return valore if valore in LINGUE else "it"


def t(testo):
    if lingua() == "en":
        return EN.get(testo, testo)
    return testo


def per_lingua(italiano, inglese):
    return inglese if lingua() == "en" else italiano


EN = {
    # --- answers to structured questions (cervello.py)
    "Già mandata.": "Already sent.",
    "Non riesco a mandarla: %s": "I can't send it: %s",
    "Mandato: %s.": "Sent: %s.",
    "Mandato": "Sent",
    "Le opzioni erano %s.": "The options were %s.",
    "Non riesco a mandare la correzione: %s": "I can't send the correction: %s",
    "Correzione mandata a %s.": "Correction sent to %s.",
    " Attenzione: potrebbe aver già agito.": " Careful: it may have already acted.",
    "Fatto: da ora su %s chiedo sempre.": "Done: from now on I always ask on %s.",
    "Su %s chiedevo gia' sempre.": "On %s I was already asking every time.",
    "Non riesco a leggere le autorizzazioni: %s": "I can't read the authorisations: %s",
    "Su %s non ho autorizzazioni: chiedo sempre.": "On %s I have no authorisations: I always ask.",
    "Su %s posso fare da solo: %s.": "On %s I can do by myself: %s.",
    "deploy di prova dopo %s": "test deploy after %s",
    "Non posso salvarla: %s.": "I can't save it: %s.",
    "Salvata. ": "Saved. ",
    "Va bene, non la salvo. La domanda resta in attesa.": "OK, I won't save it. The question stays open.",
    "Va bene. Dimmi il numero: %s.": "OK. Tell me the number: %s.",
    "Per quale progetto?": "For which project?",
    "Progetti in pausa": "Projects paused",
    ", tranne %s.": ", except %s.",
    "Progetti ripresi.": "Projects resumed.",
    "Hai detto %s, %s? Di' sì, oppure il numero.": "Did you say %s, %s? Say yes, or the number.",
    "Rispondi con il numero: %s.": "Answer with the number: %s.",
    "Le opzioni sono: %s.": "The options are: %s.",
    "Va bene, resta in attesa.": "OK, it stays open.",
    "Salvo: %s, deploy di prova, dopo %s. Confermi?": "Saving: %s, test deploy, after %s. Do you confirm?",
    "nessuna condizione": "no condition",
    "Per il deploy di prova rispondi con uno, due o tre.": "For the test deploy answer one, two or three.",
    "Per mandarla mi serve il numero: %s.": "To send it I need the number: %s.",
    "Non sono riuscito a mandarlo: %s": "I couldn't send it: %s",
    "Mandato a %s: %s, %s.": "Sent to %s: %s, %s.",
    "Mandato a %s.": "Sent to %s.",
    "Mandato a %s: %s.": "Sent to %s: %s.",
    "Urgente, aspetta %s. %s": "Urgent, %s is waiting. %s",
    "%d domande ti aspettano: %s. Per sentirne una, di' «domanda» e il numero.":
        "%d questions are waiting for you: %s. To hear one, say «question» and its number.",
    " e altre %d": " and %d more",
    "Riattivo gli avvisi?": "Shall I resume the alerts?",
    "Avvisi riattivati.": "Alerts resumed.",
    "Va bene, resto in silenzio. Quando vuoi, di' «riattiva gli avvisi».":
        "All right, I stay silent. When you want, say «resume the alerts».",
    "Posso spiegarti solo le domande delle sessioni.": "I can explain only the questions of the sessions.",
    "Non riesco a spiegarti la %s adesso. La trovi nella sessione %s.":
        "I can't explain number %s right now. You find it in the session %s.",
    "Come rispondi alla %s?": "What do you answer to number %s?",
    "Ci sto mettendo troppo. Riprova tra un momento.": "I'm taking too long. Try again in a moment.",
    "Il cervello non risponde: %s": "The brain is not answering: %s",
    "Non ho una risposta.": "I have no answer.",
    "Lo mando a %s: %s. Confermi?": "Shall I send it to %s: %s? Do you confirm?",
    "Va bene, non lo mando.": "OK, I won't send it.",
    "Non trovo nessuna sessione che si chiama %s. A chi lo mando?":
        "I can't find a session called %s. Who should I send it to?",
    " L'ho segnato: %s.": " Noted: %s.",
    " Non sono riuscito a segnarlo.": " I couldn't note it.",
    " Non trovo quella regola da togliere.": " I can't find that rule to remove.",
    " Ho tolto la regola: %s": " I removed the rule: %s",
    "Riepiloghi spenti.": "Summaries off.",
    "Riepilogo ogni %d minuti.": "Summary every %d minutes.",
    "Va bene, da ora parlo italiano.": "Va bene, da ora parlo italiano.",
    "OK, from now on I speak English.": "OK, from now on I speak English.",
    # --- calibration and acceptance test (collaudo.py)
    "Inizio il collaudo: tre compiti, ti dico io cosa fare.":
        "Starting the acceptance test: three tasks, I'll tell you what to do.",
    "Inizio la calibrazione: ti guido io. Prima resta in silenzio per cinque secondi.":
        "Starting the calibration: I'll guide you. First, stay silent for five seconds.",
    "Collaudo fermato.": "Acceptance test stopped.",
    "Calibrazione fermata.": "Calibration stopped.",
    "Addestramento del nome fermato.": "Name training stopped.",
    "Prova del nome fermata.": "Name test stopped.",
    "Prova del nome finita": "Name test done",
    "Prova del nome: venti chiamate, poi dieci minuti di conversazione normale.":
        "Name test: twenty calls, then ten minutes of normal talk.",
    "Ora parla normalmente per dieci minuti, senza chiamarmi. Ti dico io quando e' finita.":
        "Now talk normally for ten minutes, without calling me. I'll tell you when it's over.",
    "Parla normalmente, senza chiamarmi.": "Talk normally, without calling me.",
    "Prova del nome · conversazione normale": "Name test · normal talk",
    "Prova del nome · chiamate": "Name test · calls",
    "Parla normalmente, non chiamarmi: ancora %d minuti": "Talk normally, don't call me: %d more minutes",
    "Prova del nome: %d chiamate su %d; sveglie sbagliate in dieci minuti: %d.":
        "Name test: %d calls out of %d; false wakes in ten minutes: %d.",
    "Obiettivo raggiunto.": "Goal reached.",
    "Obiettivo non ancora raggiunto.": "Goal not reached yet.",
    "Addestramento del nome finito": "Name training done",
    "Imparo come dici il mio nome: venti chiamate, poi dieci frasi normali.":
        "I'm learning how you say my name: twenty calls, then ten normal phrases.",
    "Nome · chiamate e frasi normali": "Name · calls and normal phrases",
    "Frase normale, non chiamarmi:": "A normal phrase, don't call me:",
    "Nome: ti ho riconosciuto %d chiamate su %d": "Name: I recognised %d calls out of %d",
    ", e %d frasi normali su %d mi avrebbero svegliato.": ", and %d normal phrases out of %d would have woken me.",
    "Resta in silenzio per cinque secondi.": "Stay silent for five seconds.",
    "Calibrazione finita: ti ho capito %d frasi su %d.": "Calibration done: I understood %d phrases out of %d.",
    " Parli piano rispetto al rumore: avvicinati al microfono.":
        " You speak softly compared to the noise: move closer to the microphone.",
    "Aspetta, sto misurando il silenzio.": "Wait, I'm measuring the silence.",
    "Non ho capito bene. %s": "I didn't quite get that. %s",
    "Non ti ho sentito. %s": "I didn't hear you. %s",
    "Di': ": "Say: ",
    "Ora ripeti dopo di me: ": "Now repeat after me: ",
    "Ripeti: ": "Repeat: ",
    "Collaudo finito: %d compiti su %d": "Acceptance test done: %d tasks out of %d",
    ", rispondo in circa %d secondi": ", I answer in about %d seconds",
    " Il rapporto e' nella cartella collaudi.": " The report is in the collaudi folder.",
    "Calibrazione · silenzio": "Calibration · silence",
    "Calibrazione · frasi": "Calibration · phrases",
    "Collaudo · compito %d di %d": "Acceptance test · task %d of %d",
    "Collaudo finito": "Acceptance test done",
    "Calibrazione finita": "Calibration done",
    "Resta in silenzio": "Stay silent",
    "È la prima volta che ci sentiamo: ti guido in una calibrazione di cinquanta secondi.":
        "This is the first time we talk: I'll guide you through a fifty-second calibration.",
    # --- notices and summaries (server.py)
    "Da %s: %s": "From %s: %s",
    "link nel pannello": "link in the panel",
    "una sessione": "a session",
    " Scrivila nel campo protetto della pagina.": " Type it in the protected field on the page.",
    " Consiglia %s.": " I recommend %s.",
    " Come rispondo?": " How do I answer?",
    "Da %s: %s. Come rispondo?": "From %s: %s. How do I answer?",
    "Da %s, serve una %s: %s. Come rispondo?": "From %s, a %s is needed: %s. How do I answer?",
    "decisione": "decision",
    "conferma sul server": "confirmation on the server",
    "accesso": "access",
    "Hai %d domande, una tiene fermo qualcuno.": "You have %d questions, one is holding someone up.",
    "Hai %d domande, %d tengono fermo qualcuno.": "You have %d questions, %d are holding someone up.",
    "Hai %d domande.": "You have %d questions.",
    "Di' «leggi» per sentirle.": "Say \"read\" to hear them.",
    "Non ci sono domande per te.": "There are no questions for you.",
    "Non ce ne sono altre.": "There are no others.",
    "È arrivata una domanda urgente da %s. Di' «prossima» per sentirla.":
        "An urgent question arrived from %s. Say \"next\" to hear it.",
    "Non riesco a consegnare la risposta a %s.": "I can't deliver the answer to %s.",
    "Ho risposto %s a %s, per la tua regola: %s.": "I answered %s to %s, following your rule: %s.",
    "Riepilogo: %s.": "Summary: %s.",
    "ripartito %s": "%s restarted",
    "risolto %s": "%s solved",
    "%d %s con le tue regole": "%d %s with your rules",
    "risposta data": "answer given",
    "risposte date": "answers given",
    "Aspettano te da oltre mezz'ora: %s.": "Waiting for you for over half an hour: %s.",
    "Durante la pausa sono arrivate %d domande: da %s. Le trovi a sinistra.":
        "During the pause %d questions arrived: from %s. They are on the left.",
    "Salvata nel Portachiavi come %s. Mandato.": "Saved in the Keychain as %s. Sent.",
    " e ": " and ",
    # Google Chat
    "Messaggio %s, ": "Message %s, ",
    "Ti ricordo il messaggio %s, da %s: %s.": "Reminder: message %s, from %s: %s.",
    "Va bene.": "OK.",
    "Appuntamento": "Appointment",
    "tra un minuto": "in one minute",
    "tra %d minuti": "in %d minutes",
    "Alle %s hai %s, %s. Dimmi «lo gestisco».": "At %s you have %s, %s. Tell me «I'll handle it».",
    "Appuntamento %s, ": "Appointment %s, ",
    "Va bene, non te lo ricordo più.": "OK, I won't remind you again.",
    "Non trovo quell'appuntamento.": "I can't find that appointment.",
    "Calendario non aggiornato: non riesco a leggerlo da 10 minuti.": "Calendar not updated: I could not read it for 10 minutes.",
    "Va bene, non ti avviso più per questa chat.": "OK, no more alerts for this chat.",
    # numbered questions
    "Domanda %s, ": "Question %s, ",
    "Quale domanda? %s.": "Which question? %s.",
    "la": "number",
    "Non c'è una domanda %s. %s": "There is no question %s. %s",
    "Quella domanda è già chiusa.": "That question is already closed.",
    "Eccomi, sono sveglio.": "Here I am, I'm awake.",
    # safety: closed numbers, unheard questions, model actions
    "La %s, di %s, è già chiusa. %s": "Number %s, from %s, is already closed. %s",
    "Di' «domanda» e il numero, poi ripeti la risposta.": "Say \"question\" and the number, then repeat your answer.",
    "Ripeti la risposta.": "Say your answer again.",
    "È passato troppo tempo: non ho mandato niente.": "Too much time has passed: I have not sent anything.",
    "Prima te la dico. La %s: %s. Ripeti la risposta.": "Let me read it first. Number %s: %s. Say your answer again.",
    "Il messaggio è troppo lungo per leggertelo. Dimmelo più corto.":
        "The message is too long to read back to you. Tell me a shorter one.",
    "Lettura non riuscita": "Read failed",
    "Non ho un modello per risponderti: collega DeepSeek in OpenCode con /connect, "
    "oppure metti la chiave nel Portachiavi (servizio ciro-deepseek).":
        "I have no model to answer with. Connect DeepSeek in OpenCode with /connect, "
        "or put the API key in the Keychain under the service ciro-deepseek.",
    "Spengo gli schermi.": "Turning the screens off.",
    "Non riesco a spegnere gli schermi su questo computer.": "I can't turn the screens off on this computer.",
    "DeepSeek non mi ha dato una risposta. Ripeti tra un momento.":
        "DeepSeek gave me no answer. Say it again in a moment.",
    "Messaggi non letti": "Unread messages",
    "Chiusa la %s.": "Closed number %s.",
    "%s aspetta ancora la tua risposta.": "%s is still waiting for your answer.",
    "La %s è un messaggio di Chat: per toglierlo di' «letto il %s».":
        "Number %s is a Chat message: to remove it say «read %s».",
    "Scheda di Chat chiusa": "Chat tab closed",
    "Da %d min non arriva niente da questo profilo: riapri la scheda di Google Chat.":
        "Nothing from this profile for %d min: reopen the Google Chat tab.",
    # session hooks («ciro connect»)
    "vuole eseguire: %s": "wants to run: %s",
    "vuole modificare il file %s": "wants to edit the file %s",
    "vuole consultare il web: %s": "wants to look on the web: %s",
    "vuole usare %s di %s": "wants to use %s from %s",
    "vuole usare %s": "wants to use %s",
    "vuole il permesso %s: %s": "asks for the %s permission: %s",
    "Permesso: %s": "Permission: %s",
    "Consento?": "Shall I allow it?",
    "consenti": "allow",
    "nega": "deny",
    # «cosa mi sono perso?»
    "Non riesco a fare il punto: %s": "I can't catch you up: %s",
    "una domanda nuova da %s": "one new question from %s",
    "%d domande nuove da %s": "%d new questions from %s",
    "Dalle %s: %s.": "Since %s: %s.",
    "Ti aspettano: %s.": "Waiting for you: %s.",
    "; e altre %d": "; and %d more",
    "In Chat, un messaggio urgente.": "In Chat, one urgent message.",
    "In Chat, %d messaggi urgenti.": "In Chat, %d urgent messages.",
    "Niente di nuovo dalle %s, e nessuno ti aspetta.": "Nothing new since %s, and nobody is waiting for you.",
    "Niente di nuovo dalle %s.": "Nothing new since %s.",
    "Non riesco a leggere i messaggi non letti: ricarica la scheda di Google Chat.":
        "I can't read the unread messages: reload the Google Chat tab.",
}
