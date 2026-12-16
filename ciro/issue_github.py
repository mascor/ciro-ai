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
_stato = {"disponibile": False, "aggiornato": 0, "progetti": [], "totale": 0, "urgenti": 0}
_filo = None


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


def aggiorna(lettore=scarica):
    """Una lettura: se riesce sostituisce i dati; se no tiene gli ultimi buoni."""
    grezze = lettore()
    with _lock:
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
        aggiorna()
        time.sleep(OGNI)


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
