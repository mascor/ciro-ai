"""What waits for the user on GitHub, for the panel (issue #142, #148).

Three lists, read with the GitHub CLI in the background every few minutes and
kept in memory (the page asks for the panel every 3 seconds and must never wait
for GitHub):
- the open issues assigned to the user (`gh search issues --assignee=@me`);
- the open pull requests that wait for the user's approval: the user's own
  non-draft PRs (the sessions open them with the user's account) and the PRs
  where the user's review is requested;
- the open issues labelled URGENT in the repositories of the user's account and
  organisations, even when nobody is assigned.
An item found by more than one search appears once. Without `gh`, or when it is
not signed in, the box simply does not appear; when only the PR or URGENT
searches fail, the box shows the assigned issues.

Grouped by project (the repository name); inside a project URGENT items first,
then pull requests, then issues, the most recent first; the projects with URGENT
items come first.

The same read also counts the open issues of every repository of the user's
account and organisations (issue #170), and `quadro()` turns everything into a
few lines for Ciro's brain, so that he can answer questions about GitHub by
himself. `aggiorna_ora()` reads GitHub again when the user asks to check.

CIRO_ISSUE=0 switches the box off; CIRO_ISSUE_OGNI sets the seconds between
two reads (default 300).
"""

import json
import os
import shutil
import subprocess
import threading
import time

OGNI = max(60, int(os.environ.get("CIRO_ISSUE_OGNI") or 300))
ATTIVO = os.environ.get("CIRO_ISSUE", "1") != "0"
CAMPI = "repository,number,title,url,labels,updatedAt"

_lock = threading.Lock()
_giro_lock = threading.Lock()   # una lettura di GitHub alla volta (giro di fondo o richiesta a voce)
_stato = {"disponibile": False, "aggiornato": 0, "progetti": [], "totale": 0, "urgenti": 0,
          "aperte": {}}
_filo = None
VOCI_NEL_QUADRO = 25       # issue e PR che aspettano, nel testo per il cervello
REPO_NEL_QUADRO = 40       # repository con issue aperte, nel testo per il cervello


def trova_gh():
    """gh anche quando il server parte senza la PATH della shell (launchd)."""
    for candidato in (shutil.which("gh"), "/opt/homebrew/bin/gh", "/usr/local/bin/gh", "/usr/bin/gh"):
        if candidato and os.path.isfile(candidato) and os.access(candidato, os.X_OK):
            return candidato
    return None


def _gh_json(gh, argomenti):
    """Un comando gh che risponde in JSON; None se non risponde o risponde male."""
    try:
        esito = subprocess.run([gh] + argomenti, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if esito.returncode != 0:
        return None
    try:
        return json.loads(esito.stdout or "null")
    except ValueError:
        return None


def _elenco(gh, argomenti, tipo):
    dati = _gh_json(gh, argomenti + ["--limit", "200", "--json", CAMPI])
    if not isinstance(dati, list):
        return None
    return [dict(voce, tipo=tipo) for voce in dati if isinstance(voce, dict)]


def _proprietari(gh):
    """Il tuo account e le tue organizzazioni, per cercare le URGENT anche non assegnate."""
    utente = _gh_json(gh, ["api", "user"])
    if not isinstance(utente, dict) or not utente.get("login"):
        return []
    organizzazioni = _gh_json(gh, ["api", "user/orgs"])
    nomi = [utente["login"]]
    for org in organizzazioni if isinstance(organizzazioni, list) else []:
        if isinstance(org, dict) and org.get("login"):
            nomi.append(org["login"])
    return nomi


def conta_aperte():
    """Issue aperte per repository, in tutti i repository del tuo account e delle tue
    organizzazioni (la ricerca di GitHub ne dà al massimo 1000). None se gh non risponde."""
    gh = trova_gh()
    if not gh:
        return None
    proprietari = _proprietari(gh)
    if not proprietari:
        return None
    dati = _gh_json(gh, ["search", "issues", "--state=open", "--limit", "1000", "--json", "repository"]
                    + ["--owner=" + nome for nome in proprietari])
    if not isinstance(dati, list):
        return None
    conteggi = {}
    for voce in dati:
        repo = (((voce or {}).get("repository") or {}).get("nameWithOwner") or "").strip()
        if repo:
            conteggi[repo] = conteggi.get(repo, 0) + 1
    return conteggi


def scarica():
    """Issue assegnate, PR da approvare e URGENT, come le dà gh (con «tipo»).
    None se gh manca o non risponde alla ricerca delle issue assegnate."""
    gh = trova_gh()
    if not gh:
        return None
    assegnate = _elenco(gh, ["search", "issues", "--assignee=@me", "--state=open"], "issue")
    if assegnate is None:
        return None
    voci = list(assegnate)
    for argomenti in (["search", "prs", "--author=@me", "--state=open", "--draft=false"],
                      ["search", "prs", "--review-requested=@me", "--state=open"]):
        voci += _elenco(gh, argomenti, "pr") or []
    proprietari = _proprietari(gh)
    if proprietari:
        voci += _elenco(gh, ["search", "issues", "--label=URGENT", "--state=open"]
                        + ["--owner=" + nome for nome in proprietari], "issue") or []
    return voci


def urgente(issue):
    return any(str((etichetta or {}).get("name", "")).strip().lower() == "urgent"
               for etichetta in issue.get("labels") or [])


def ordina(grezze):
    """Da issue e PR di gh ai gruppi per progetto: URGENT prima, poi le PR, poi le issue,
    le più recenti prima. Una voce trovata da più ricerche compare una volta."""
    progetti = {}
    viste = set()
    for issue in grezze or []:
        repo = ((issue.get("repository") or {}).get("nameWithOwner") or "").strip()
        if not repo or not issue.get("number"):
            continue
        chiave = (repo.lower(), int(issue["number"]))
        if chiave in viste:
            continue
        viste.add(chiave)
        voce = {"numero": int(issue["number"]), "titolo": str(issue.get("title") or "").strip(),
                "url": str(issue.get("url") or ""), "urgente": urgente(issue),
                "tipo": "pr" if issue.get("tipo") == "pr" else "issue",
                "aggiornata": str(issue.get("updatedAt") or "")}
        progetti.setdefault(repo, []).append(voce)
    gruppi = []
    for repo, voci in progetti.items():
        voci.sort(key=lambda v: v["aggiornata"], reverse=True)
        voci.sort(key=lambda v: (not v["urgente"], v["tipo"] != "pr"))   # stabile: restano le più recenti
        gruppi.append({"nome": repo.split("/")[-1], "repo": repo, "issue": voci,
                       "urgenti": sum(v["urgente"] for v in voci)})
    gruppi.sort(key=lambda g: (-g["urgenti"], -len(g["issue"]), g["nome"].lower()))
    return gruppi


def in_coda(dati, repo_in_coda):
    """I progetti che l'utente ha spostato in fondo con un clic (#174): sotto gli altri,
    nello stesso ordine tra loro, segnati con «in_coda». Non cambia i dati in memoria."""
    dati = dict(dati or {})
    scelti = {str(repo).lower() for repo in repo_in_coda or []}
    progetti = [dict(progetto, in_coda=str(progetto.get("repo", "")).lower() in scelti)
                for progetto in dati.get("progetti") or []]
    progetti.sort(key=lambda progetto: progetto["in_coda"])   # stabile: l'ordine resta
    dati["progetti"] = progetti
    return dati


def cambia_coda(repo_in_coda, repo, in_fondo):
    """Il nuovo elenco dei repository in coda dopo un clic sul pulsante del progetto."""
    repo = str(repo or "").strip()
    if not repo or "/" not in repo or len(repo) > 200:
        raise ValueError("repository non valido")
    elenco = [r for r in repo_in_coda or [] if str(r).lower() != repo.lower()]
    if in_fondo:
        elenco.append(repo)
    return elenco


def aggiorna(lettore=None, contatore=None):
    """Una lettura: se riesce sostituisce i dati; se no tiene gli ultimi buoni.
    Le issue aperte di tutti i repository si contano insieme, in un altro filo."""
    if lettore is None:
        lettore, contatore = scarica, conta_aperte
    contati = {}
    filo = None
    if contatore is not None:
        filo = threading.Thread(target=lambda: contati.update(valore=contatore()), daemon=True)
        filo.start()
    grezze = lettore()
    if filo is not None:
        filo.join(90)
    conteggi = contati.get("valore")
    with _lock:
        if isinstance(conteggi, dict):
            _stato["aperte"] = conteggi
        if grezze is None:
            if not _stato["aggiornato"]:
                _stato["disponibile"] = False
            return False
        gruppi = ordina(grezze)
        _stato.update(disponibile=True, aggiornato=int(time.time()), progetti=gruppi,
                      totale=sum(len(g["issue"]) for g in gruppi),
                      urgenti=sum(g["urgenti"] for g in gruppi))
        return True


def _giro():
    while True:
        with _giro_lock:
            aggiorna()
        time.sleep(OGNI)


def acceso():
    """Vero se il giro di fondo è partito (lo avvia il pannello alla prima richiesta)."""
    return _filo is not None


def aggiorna_ora(lettore=None, contatore=None):
    """Quando l'utente chiede di controllare GitHub: rilegge subito. Se il giro di fondo
    sta già leggendo, aspetta quella lettura invece di farne un'altra."""
    if not ATTIVO:
        return False
    if not _giro_lock.acquire(blocking=False):
        with _giro_lock:
            return True
    try:
        return aggiorna(lettore, contatore)
    finally:
        _giro_lock.release()


def vecchio(secondi=None):
    """Vero se i dati mancano o sono più vecchi di due giri."""
    with _lock:
        aggiornato = _stato["aggiornato"]
    return not aggiornato or time.time() - aggiornato > (secondi or 2 * OGNI)


def quadro(en=False):
    """Poche righe su GitHub per il cervello di Ciro (issue #170)."""
    with _lock:
        stato = json.loads(json.dumps(_stato))
    if not stato["disponibile"]:
        return ("(GitHub not available: gh is missing or not signed in)" if en else
                "(GitHub non disponibile: gh manca o non ha fatto l'accesso)")
    minuti = max(0, int((time.time() - stato["aggiornato"]) // 60))
    righe = [("Read %d minutes ago." if en else "Letto %d minuti fa.") % minuti]
    voci = [(gruppo["repo"], voce) for gruppo in stato["progetti"] for voce in gruppo["issue"]]
    righe.append(("Waiting for the user (assigned issues, URGENT issues, pull requests to approve): %d"
                  if en else "Aspettano l'utente (issue assegnate, issue URGENT, pull request da approvare): %d")
                 % len(voci))
    for repo, voce in voci[:VOCI_NEL_QUADRO]:
        segni = ("URGENT " if voce["urgente"] else "") + ("PR " if voce["tipo"] == "pr" else "")
        righe.append("- %s#%d %s%s" % (repo, voce["numero"], segni, voce["titolo"][:120]))
    if len(voci) > VOCI_NEL_QUADRO:
        righe.append(("- ... and %d more" if en else "- ... e altre %d") % (len(voci) - VOCI_NEL_QUADRO))
    aperte = sorted(stato["aperte"].items(), key=lambda coppia: (-coppia[1], coppia[0].lower()))
    if aperte:
        righe.append(("Open issues in all the user's repositories: %d in %d repositories" if en else
                      "Issue aperte in tutti i repository dell'utente: %d in %d repository")
                     % (sum(n for _, n in aperte), len(aperte)))
        righe += ["- %s: %d" % coppia for coppia in aperte[:REPO_NEL_QUADRO]]
        if len(aperte) > REPO_NEL_QUADRO:
            righe.append(("- ... and %d more repositories" if en else "- ... e altri %d repository")
                         % (len(aperte) - REPO_NEL_QUADRO))
    return "\n".join(righe)


def avvia():
    """Parte una volta sola, alla prima richiesta del pannello."""
    global _filo
    if not ATTIVO:
        return
    with _lock:
        if _filo is not None:
            return
        _filo = threading.Thread(target=_giro, name="issue-github", daemon=True)
    _filo.start()


def leggi():
    """Per /api/quadro: subito, senza aspettare GitHub."""
    avvia()
    with _lock:
        return json.loads(json.dumps(_stato))
