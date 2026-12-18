# Ciro — a voice coordinator for your AI coding sessions

Ciro is a talking face that lives in a local web page on your Mac. It keeps an eye on
every Claude Code session you have open, tells you **out loud** when one of them needs a
decision from you, and delivers your spoken answer back to the right session — so the
sessions keep working while you keep your eyes on your own work.

Everything that matters runs on your machine: speech recognition (whisper.cpp), the
voice (Kokoro), the page and the mailbox between sessions. A language model (DeepSeek,
through OpenCode) is used only for free conversation and for matching your saved
preferences; the answer path ("A", "yes", "B for ironworks") never waits for a model.

![Ciro with three sessions, one waiting for an answer](docs/preview.png)

*Demo data: Ciro and the open sessions on the left, everything that waits for you on the right.*

---

## Why

When you run six or seven Claude Code sessions in parallel — each one designing,
writing and testing a different project — the bottleneck becomes you: every session
stops at some point with "Shall I deploy? (Y/N)" or "Option A or B?", and you have to
notice it, switch window, read, answer, switch back.

Ciro removes that friction:

- sessions ask their questions in a **structured** way (fixed options, an ID, a state);
- Ciro **says the question** within a few seconds, wherever you are in the room;
- you answer with **one word** ("A", "yes", "B for alpha-bot");
- the answer is **delivered once**, the session confirms it read it, and only then acts;
- questions already covered by **your own rules** are answered for you, and Ciro tells
  you so in one sentence (you can still say "cancel" or "answer B" within 2 minutes).

---

## What you see

Most of the page (about two thirds) is for what needs you:

| Left column | Main area: **Waiting for you** |
|---|---|
| **Sessions**: one card per open Claude Code session, with its state, how long it has been in that state and a one-line summary, grouped by the owner of the repository. Click a session to move its project to another group. In each group the sessions waiting for you go first, with an amber background and a slowly "breathing" border | Red calendar appointments first (closest first, with a «Lo gestisco» button), then the questions of the sessions, in the same groups as the session list and oldest first in each group, with a button for each option |
| | Google Chat in a second column, one card per account, urgent messages on top. On a narrower window the two columns become one |
| | **Ciro**, at the bottom right: the face moves its mouth with the real audio and sleeps when switched off. Next to it the last messages between you and Ciro, and the field to write to it |
| | **To handle on GitHub**, at the bottom left of the main area: the issues assigned to you, the pull requests waiting for your approval (in violet) and the URGENT issues of your repositories, by project, URGENT first. Read with the GitHub CLI every 5 minutes. The ↓ button next to a project moves it to the bottom (↑ puts it back); the choice is kept |

The text follows the size of the window, so the page can be read from a distance on a TV. The
sessions always fit on screen: with many of them the summaries get shorter and then disappear.
«Waiting for you» gets smaller only down to a readable size, then it scrolls.
On a tablet in portrait «Waiting for you» takes the top 60% of the screen and Ciro, with the
field to write to it, the rest; the sessions stay on the Mac.

---

## What Ciro does

### Listening and speaking
- Always-on microphone with voice activity detection: no button to press. It follows the microphone
  chosen by the Mac when devices come and go, never uses the virtual ones of meeting apps, and says
  so on the page when there is none. A Mac mini has no microphone of its own.
- **Speech recognition**: on macOS 26 Ciro uses the recogniser of macOS (SpeechAnalyzer), about
  25 times faster than whisper and with half the wrong words on the maintainer's voice
  (`docs/speech-engines.md`); when it hears nothing, whisper decides as before.
- You can **interrupt** Ciro while it speaks: it stops at once and listens.
- **Italian or English**: the **EN / IT** button at the top right, or say "speak English" /
  "parla italiano". The voice (Kokoro `im_nicola` / `am_michael`), the speech recognition
  language (whisper), the page, the calibration phrases and the voice profile all switch
  together; each language keeps its own calibration.
- Mouth animated on the real sound.
- Written chat as an alternative, in the field next to Ciro (below 861 px: the **A** button at the bottom right).
- `S` turns Ciro on and off, `M` toggles the microphone.

### Coordinating the sessions
- **Structured questions** (`posta.py chiedi`): every question has an ID, options
  (A/B/C or S/N), the operation it unlocks and what is blocked until the answer.
- **States**: `ricevuta → in-valutazione → in-attesa → risposta-consegnata → recepita → risolta`
  (received → being evaluated → waiting for you → answer delivered → read by the session → solved),
  plus `annullata` (withdrawn). An answer is delivered **exactly once**; a second delivery or a
  second "read" exits with code 4 and writes nothing, so a session never acts twice.
- **Short answers go only to what Ciro said last.** With two questions open and no project
  named, Ciro asks "Per quale progetto?" ("For which project?") instead of guessing.
  If you started speaking within 2.5 seconds of a new question, your answer may still be
  meant for what came before, so Ciro asks which one; the time counts from when you started
  speaking, not from when the transcription arrives.
- **Corrections**: "annulla" ("cancel") or "rispondi B" ("answer B") within 2 minutes send a
  correction to the session.
- **Your rules**:
  - *work preferences* ("for the Chat spaces use scheme A") are saved by voice; the model
    checks them only when they share words with the question, and waits at most 2 seconds;
  - *test deploys* can be authorised "always, after the tests" for one project — the only
    operation that can ever be authorised;
  - **production deploys, deletions, databases, system configuration, credentials, new
    external services and subscriptions are never answered automatically**, whatever a rule
    or a model says.
- **Credentials**: when a session asks for a secret, a protected field appears on the page.
  The value goes only to the macOS Keychain (`ciro-<project>-<name>`), never to logs, mail,
  Ciro's memory or command-line arguments. The session receives just the Keychain entry name.
- **Few spoken alerts**: red appointments and questions that keep someone blocked are spoken
  at once. The other questions are announced together, once an hour, and never twice; on the
  page they appear immediately. An alert counts as said only when the voice starts it: one cut
  off by an explanation, by switching Ciro off, by a page reload or by a voice that fails to
  load is spoken later, once and whole. An alert that started just before "3 spiega" does not
  take the short answer away from the explained question. `"avvisi_ogni"` in `~/.config/faccia/impostazioni.json` is the
  number of minutes (default 60; 0 = every question as soon as it arrives).
- **Who is blocked comes first**: a session that writes a line `Aspetta: <who>` (or
  `Waiting: <who>`) with its question puts it on top of the list, with the name, and Ciro
  speaks it at once. `Aspetta: nessuno` ("nobody") is an ordinary question. Suggested rule for
  your `CLAUDE.md`: before every question write the context, what each answer changes, and
  `Aspetta:` with the client or colleague who is blocked, or "nessuno".
- **Summaries** every 30 minutes (never more often than the grouped questions), only when something happened (sessions restarted,
  questions solved, rules used, questions waiting for more than 30 minutes). Change it by
  voice: "riepilogo ogni ora" ("summary every hour"), "niente riepiloghi" ("no summaries").

### Answers without a session
- **GitHub**: «ricontrolla le issue su GitHub» — Ciro reads the issues and pull requests waiting
  for you and the open issues of every repository of your account and organisations, and
  answers by himself.
- **Screens**: «spegni i monitor» turns the displays off at once (mouse or keyboard wake them up).

### Memory
- General rules you give by voice ("from now on…") are saved in
  `~/.config/opencode/memoria-ciro.md` and shared with OpenCode.
- The conversation survives restarts (`~/.config/faccia/contesto.json`) and is compacted
  automatically when it grows.
- Every exchange is logged in `~/.config/faccia/conversazioni.log` to analyse bugs.

---

## How it works

```
 Claude Code session ──posta.py chiedi──►  ~/.posta-agenti/domande/<ID>.json  (state)
        ▲                                   ~/.posta-agenti/opencode/nuovi/    (message)
        │                                              │
        │ answer (DOMANDA-ID)                          │ every 2 s
        │                                              ▼
 recepita / risolta  ◄──rispondi_domanda──  Ciro server (server.py, 127.0.0.1:8765)
                                               │  coordinatore: rules, forbidden operations
                                               │  cervello: fast answers, model for free talk
                                               ▼
                                         page (faccia.js) ◄──► microphone / speakers
```

The repository has three parts:

| Folder | What it is |
|---|---|
| `ciro/` | the page and its local server (voice, transcription, panels, coordination) |
| `posta/` | the file mailbox shared by the sessions, with the question records and the rules |
| `stato/` | reads the state of the open Claude Code sessions from their local files |

- **`ciro/server.py`** — local HTTP server on `127.0.0.1` only: page, voice synthesis, transcription,
  the panels' data, the question watcher (every 2 s), credentials, summaries.
- **`ciro/cervello.py`** — the brain: fast answers without a model, free conversation through
  `opencode run`, saved rules, context and compaction.
- **`posta/scripts/`** — the file mailbox shared by the sessions: `posta.py` (commands),
  `domande.py` (question records with locked state transitions), `coordinatore.py` (rules and
  authorisations). Standard library only, Python 3.9+.
- **`stato/scripts/claude_stato.py`** — reads the local files Claude Code already writes
  (`~/.claude/sessions`, `~/.claude/projects`) to know which sessions are open, working or
  waiting. No tokens, no network.
- **`ciro/estensione-chrome/`** — "Ciro Agente", the optional Chrome extension: Ciro's eyes in the browser. It reads Google Chat and Google
  Calendar from the pages where you are already logged in. It also still collects your usage on
  claude.ai, OpenCode Go and DeepSeek, which the page no longer shows.
- **`ciro/barra-stato.py`** — optional Claude Code status line that saves the official usage
  limits (no longer shown in the page).

---

## Installation (macOS)

> Ciro is young and was built on one Mac. Reports and contributions that make it work on
> other setups are very welcome.

### 1. Requirements

- macOS on Apple Silicon (tested on macOS 26, also on a fresh user account following the steps
  below), a microphone, Google Chrome.
- [Homebrew](https://brew.sh), Python 3.9+ (`/usr/bin/python3` is fine for the mailbox).
- [Claude Code](https://claude.com/claude-code) for the sessions you want to coordinate.
- [OpenCode](https://opencode.ai) with a DeepSeek provider (direct API or OpenCode Go).

```bash
brew install whisper-cpp ffmpeg python@3.12
```

Or, after step 2, let the script check and install them (safe to run again; `--check` only
checks and installs nothing):

```bash
ciro/strumenti/installa_dipendenze.sh
```

Homebrew belongs to the user who installed it: on a standard (non-admin) account, ask an
administrator to run the `brew` commands. Everything else installs in your own home folder.

### 2. Get the code

```bash
git clone https://github.com/mascor/ciro-ai.git
cd ciro-ai
```

### 3. Voice (Kokoro)

The models of steps 3 and 4 can also be downloaded and checked (SHA-256) by one script, safe
to run again (`--check` only checks; `--with-small` adds the "small" whisper model):

```bash
python3 ciro/strumenti/scarica_modelli.py
```

The Kokoro virtual environment below is still needed.

```bash
mkdir -p ~/.local/share/kokoro && cd ~/.local/share/kokoro
python3.12 -m venv venv
venv/bin/pip install kokoro-onnx soundfile
# model and voices from the kokoro-onnx releases (github.com/thewh1teagle/kokoro-onnx):
curl -LO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.onnx
curl -LO https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin
```

`ciro/avvia.command` starts the server with that interpreter; if you put the virtual
environment elsewhere, set `CIRO_PYTHON=/path/to/python`.

### 4. Transcription (whisper.cpp)

```bash
mkdir -p ~/.local/share/whisper-cpp && cd ~/.local/share/whisper-cpp
curl -LO https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo-q5_0.bin
# voice activity detection: noise and silence are never transcribed (no invented phrases)
curl -LO https://huggingface.co/ggml-org/whisper-vad/resolve/main/ggml-silero-v5.1.2.bin
# fast model for short answers (A, sì, no...): about 0.3 s instead of 1.5 s
curl -LO https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base-q5_1.bin
```

Short audio (up to 3.5 s) goes to the fast model. Longer phrases go to Hex
(github.com/anomalyco/hex, model parakeet_v3) when it is installed and running:
same accuracy on real voice, about six times faster (0.3 s instead of 1.9 s on a
5-second phrase, measured 20/11/2026), and it keeps names right when they are in
Hex's vocabulary (`hex vocabulary add`). Without Hex, or with its Labs › Transcribe
files off, long phrases fall back to large-v3-turbo; nothing else changes.
`CIRO_HEX=/path/to/hex` and `CIRO_MODELLO_HEX` override the binary and the model.
`python3 ciro/strumenti/banco_voce.py` compares models on the phrases recorded during your
calibrations (`--ciro` runs Ciro's own chain).

### 5. Mailbox

```bash
mkdir -p ~/.posta-agenti/bin
cp posta/scripts/{posta.py,domande.py,coordinatore.py} ~/.posta-agenti/bin/
```

Then add the session rules to your global `~/.claude/CLAUDE.md`, so every Claude Code
session asks its questions with `posta.py chiedi` and acts only after `posta.py recepita`
succeeds. The text to paste is in `posta/REGOLA-CLAUDE.txt` (in Italian, like Ciro).

### 6. Configure

Everything has a default; these environment variables change it:

| Variable | Meaning | Default |
|---|---|---|
| `CIRO_UTENTE` | your first name, so Ciro can address you | none ("the user") |
| `CIRO_NOMI_UTENTE` | names that mean "you" in the sessions' waiting lines, comma separated | `CIRO_UTENTE` |
| `CIRO_PYTHON` | Python with `kokoro-onnx` | `~/.local/share/kokoro/venv/bin/python` |
| `CIRO_MODELLO_DIRETTO` | DeepSeek API model, used when a key is in the Keychain (`ciro-deepseek`) or in `DEEPSEEK_API_KEY` | `deepseek-flash` |
| `CIRO_DEEPSEEK_RAGIONA` | `1` lets the DeepSeek API model reason before answering (slower; off so the reasoning cannot use up the answer) | off |
| `CIRO_RICONOSCIMENTO` | speech engine on macOS: `apple` (macOS 26 SpeechAnalyzer, built from `ciro/macos/ascolta.swift` on first start; whisper when it hears nothing) or `whisper`. Also the `riconoscimento` setting; `parole_ascolto` adds names to recognise | `apple` |
| `FACCIA_MODELLO` | OpenCode model, used when there is no key or the API does not answer | `deepseek/deepseek-flash` |
| `FACCIA_VELOCITA` | voice speed | `1.1` |
| `FACCIA_PORTA` | local port | `8765` |
| `POSTA_RADICE` | mailbox folder | `~/.posta-agenti` |

The groups of the sessions need no setup. To rename the owners, choose their order or send one to
«Other» (an empty name), write `~/.config/faccia/gruppi-sessioni.json`; the page adds your own
choices to the same file, under `progetti`:

```json
{"nomi": {"acme": "Acme Inc", "my-user": ""}}
```

`ciro/avvia.command` also reads `~/.config/ciro/env` if it exists, so your personal settings stay
outside the repository:

```bash
mkdir -p ~/.config/ciro
printf 'export CIRO_UTENTE=Mario\nexport CIRO_NOMI_UTENTE="Mario,Mario Rossi"\n' > ~/.config/ciro/env
```

In OpenCode, connect DeepSeek with `/connect` — never paste API keys in a chat or a file.

### 7. Start

```bash
./ciro/avvia.command
```

The browser opens `http://127.0.0.1:8765/`: press **Inizia** ("Start") and allow the
microphone. Say "Ciro, mi senti?" ("Ciro, can you hear me?").
The first answer takes a few seconds while the voice and speech models load; after that it is fast.

### 8. Optional

- **Chrome extension** (Google Chat and Google Calendar): load `ciro/estensione-chrome/` in
  every Chrome profile (`chrome://extensions` → Developer mode → Load unpacked).

---

## Installation (Linux, early)

Linux support is new (#90): tested in CI on Ubuntu, not yet on a real desktop. Reports welcome.

```bash
git clone https://github.com/mascor/ciro-ai.git && cd ciro-ai
ciro/linux/installa.sh            # apt or dnf: ffmpeg, secret-tool, notify-send, paplay... (--check only checks)
python3 ciro/strumenti/scarica_modelli.py
ciro/linux/avvia.sh               # server + browser
ciro/linux/installa.sh --service  # optional: start Ciro at login (systemd user service)
```

whisper.cpp has no distribution package: build it from github.com/ggml-org/whisper.cpp and put
`whisper-cli` and `whisper-server` in the `PATH`. The Kokoro virtual environment is the same as
on macOS (step 3). Secrets go to the Secret Service (`secret-tool`) under the same names as in
the macOS Keychain, e.g. `secret-tool store --label=ciro-deepseek service ciro-deepseek account ciro`.

---

## Installation (Windows, early)

Windows support is new (#91): tested in CI on Windows, not yet on a real PC. Reports welcome.

- Install Python 3.12, ffmpeg (`winget install ffmpeg`) and whisper.cpp (release binaries from
  github.com/ggml-org/whisper.cpp, `whisper-cli.exe` and `whisper-server.exe` in the `PATH`).
- `python ciro\strumenti\scarica_modelli.py` downloads the models; the Kokoro virtual environment
  is the same as on macOS (step 3), with `venv\Scripts\python.exe`.
- Start: `ciro\windows\avvia.cmd`. At login: a Task Scheduler entry running
  `ciro\windows\avvia.cmd --server` (`schtasks /create /sc onlogon /tn Ciro /tr "<path>\avvia.cmd --server"`).
- Secrets go to the Credential Manager (generic credentials) under the same names as in the macOS
  Keychain, e.g. `ciro-deepseek`. Mailbox alerts use PowerShell (notification, sound, voice).

---

## Using it

| You say | Ciro does |
|---|---|
| "Ciro, …" / "Ehi Ciro" | wakes Ciro: by default he answers only when called by name, and for 15 seconds after he spoke (the **Ascolto** button switches to always listening) |
| "Ciro, impara il nome" ("learn your name") | name training (about 3 minutes): 20 «Ehi Ciro» close by, across the room, quietly and followed by a request, then 10 normal phrases that must not wake him. He learns how your voice's «Ehi Ciro» gets written, then compares the local engines on those recordings and keeps the one that hears the name best. The recordings stay on the Mac. "basta" stops it |
| "Ciro, prova il nome" ("test your name") | name test: 20 calls, then 10 minutes of normal talk in which any wake is counted as a false one. Goal: at least 19 calls out of 20 and no false wake. Report in `~/.config/faccia/collaudi/` |
| "uno" / "due" / "tre" (or "A", "la B", "sì", "no") | answers the question it just read, in under a second, and says what it understood ("Mandato: due, fermati"). If that question has closed meanwhile, or Ciro has just listed several, he asks "Quale domanda?" instead of guessing |
| "tre, sì" / "la tre: due", or written `3 S`, `3 N`, `3B` | answers question number three and no other one, not even a permission of the same project (every open question has a number: "Domanda tre, da …", **#3** on the panel). A question you have neither heard nor had in view on the page is read to you first |
| "domanda tre" | reads question three again and drops any answer left pending; a short answer then goes to it. After "Quale domanda?", "la tre" sends the answer, "domanda tre" reads it first |
| "leggi" ("read") | after "Hai 5 domande, 2 tengono fermo qualcuno. Di' «leggi» per sentirle." reads the first question, blocking ones first; a short answer then goes to it. When you switch Ciro on, or several questions arrive together, he says only that one sentence and waits. Say it again to hear the same question again; it is spoken even during "3 spiega" |
| "prossima" ("next") | Ciro reads one question at a time: while he waits for your answer, new questions only appear on the panel (an urgent one gets one short line: "È arrivata una domanda urgente da X"). After your answer he reads the next one he has not read yet, blocking ones first; "prossima" skips to it without answering. After 2 minutes without an answer the others can be spoken again. "Avanti" / "vai avanti" stay a "yes", never "next"; paused projects and secrets are never read |
| "due per alpha-bot" | answers that project's question |
| "tre, spiega" / "non ho capito la tre", or written `3 spiega`, `3?` ("explain three") | explains question three: the context, what each answer leads to, what the session recommends (for a test deploy, the answers A, B and C that Ciro accepts). Only from that session's last message: what it does not say is declared as missing. Then a plain "S" or "B" answers it |
| (after an explanation) | no other alert is spoken, calendar included; they stay on the page. After your answer Ciro asks "Riattivo gli avvisi?"; "riattiva gli avvisi" or the button at the top resume them at any time |
| "chiudi cinque" ("close five") or the **×** on the panel | hides item five until something new arrives (a new question from that session, a new Chat message); the session's question stays unanswered |
| "annulla" / "rispondi due" (within 2 min) | sends a correction for the answer just given, also to a session waiting in its terminal |
| (a "Confermi?" from Ciro) | is valid for 2 minutes and only until the subject changes: after another question, an explanation or another command, a "sì" no longer confirms it |
| "lo gestisco" / "ci penso io" ("I'll handle it"), or "sette, lo gestisco" | stops the alerts of the red appointment just announced (or number seven) for the rest of the day |
| "ignora l'undici" / "silenzia l'undici" | never alerts again for the Google Chat conversation of message eleven |
| "da ora in poi …" ("from now on …") | saves a general rule |
| "da ora chiedimi sempre prima di pubblicare X" | removes the automatic test-deploy rule for X |
| "riepilogo ogni ora" / "niente riepiloghi" | changes the summaries |
| anything else | normal conversation about your sessions and mail |

Questions are numbered because whisper understands numbers far better than project names.
Ciro reads the options as numbers ("uno, procedi; due, fermati"): in Italian the letters
*bi, ci, di, vi* sound alike, while numbers do not. A letter said alone with three or more
options gets a quick check ("Hai detto tre, …?").

For a session, a question looks like this:

```bash
python3 ~/.posta-agenti/bin/posta.py chiedi --da ironworks \
  --oggetto "Chat spaces" --domanda "Which scheme for the Chat spaces?" \
  --opzione "A=one space per project" --opzione "B=one space per customer" \
  --raccomanda A --operazione scelta --bloccato "creating the spaces"
# when the answer arrives:
python3 ~/.posta-agenti/bin/posta.py recepita --id <ID> --casella ironworks   # act only if it exits 0
python3 ~/.posta-agenti/bin/posta.py risolta --id <ID>
```

---

## Security

- The server listens on `127.0.0.1` only and refuses requests from other web sites
  (Origin / Sec-Fetch-Site checks, DNS-rebinding protection).
- Forbidden operations are enforced in code (`coordinatore.VIETATE`), not in a prompt.
- Credentials: stdin to `security -i`, never arguments, logs or mail.
- Ciro never confirms production deploys, deletions or database changes: those stay with
  you, in the server session.

---

## Tests

```bash
(cd posta/scripts && python3 -m unittest test_posta test_domande test_coordinatore)
(cd stato/scripts && python3 -m unittest test_claude_stato)
(cd ciro && python3 -m unittest tests.test_coordinamento_ciro tests.test_credenziali \
  tests.test_consumi tests.test_pannello_sessioni)
```

All tests use temporary folders (`POSTA_RADICE`, `CIRO_AUTORIZZAZIONI`, `FACCIA_CONTESTO`) and a
fake model: they never touch your real mailbox, Keychain or sessions.

---

### Calendar alerts

Appointments you colour **Tomato** (the full red) in Google Calendar cannot be moved: Ciro
shows them in «Ti aspettano» from 35 minutes before, says them from 30 minutes before
(«Appuntamento sette, alle 15:30 hai …») and repeats every 5 minutes until you say
«lo gestisco» or press the button. The «Ciro Agente» Chrome extension reads them from the
Google Calendar tab you keep open (one per account), the same way it reads Google Chat: no
Google Cloud setup. The log keeps only counts and colours, never titles. As an alternative
that works with the tab closed, `ciro/strumenti/collega_calendario.py` links an account
read-only through Google's API (design: `docs/calendar-alerts-design.md`).

## Roadmap

- **Tablet**: use Ciro away from the desk.
- **3D Ciro**: a half-body character at a desk with monitors showing the real sessions
  (design in `docs/ciro-3d-design.md`).
- **Server agents**: coordinate the agents that run on remote servers, not just the Mac.
- **Portability**: an installer, Linux and Windows.

None of these is in progress: the planned issues are listed in `docs/roadmap.md`
and are reopened when the work starts.

Issues and pull requests are welcome. The design of the coordination is in
`docs/coordination-design.md`.

## License

MIT — see [LICENSE](LICENSE).

The code is written in Italian; Ciro speaks Italian or English; the documentation is in English.
