"""The open GitHub issues assigned to the user, for the panel (issue #142).

They are read with the GitHub CLI (`gh search issues --assignee=@me`), in the
background every few minutes, and kept in memory: the page asks for the panel
every 3 seconds and must never wait for GitHub. Without `gh`, or when it is not
signed in, the box simply does not appear.

Grouped by project (the repository name); the issues labelled URGENT (any
case) come first, and so do the projects that have them.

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


def scarica():
    """Le issue aperte assegnate a te, come le dà gh; None se gh manca o non risponde."""
    gh = trova_gh()
    if not gh:
        return None
    try:
        esito = subprocess.run([gh, "search", "issues", "--assignee=@me", "--state=open",
                                "--limit", "200", "--json", CAMPI],
                               capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    if esito.returncode != 0:
        return None
    try:
        dati = json.loads(esito.stdout or "[]")
    except ValueError:
        return None
    return dati if isinstance(dati, list) else None


def urgente(issue):
    return any(str((etichetta or {}).get("name", "")).strip().lower() == "urgent"
               for etichetta in issue.get("labels") or [])


def ordina(grezze):
    """Dalle issue di gh ai gruppi per progetto: URGENT prima, poi le più recenti."""
    progetti = {}
    for issue in grezze or []:
        repo = ((issue.get("repository") or {}).get("nameWithOwner") or "").strip()
        if not repo or not issue.get("number"):
            continue
        voce = {"numero": int(issue["number"]), "titolo": str(issue.get("title") or "").strip(),
                "url": str(issue.get("url") or ""), "urgente": urgente(issue),
                "aggiornata": str(issue.get("updatedAt") or "")}
        progetti.setdefault(repo, []).append(voce)
    gruppi = []
    for repo, voci in progetti.items():
        voci.sort(key=lambda v: v["aggiornata"], reverse=True)
        voci.sort(key=lambda v: not v["urgente"])          # stabile: dentro, restano le più recenti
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
