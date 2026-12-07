# Portability: Linux and Windows (#17)

Status: **draft for approval**. Ciro runs today only on macOS (Apple Silicon). This note lists
what is tied to macOS, what each platform needs instead, and a proposed order of work.

## What already works everywhere

- The page (voice playback, microphone, panel) runs in Chrome; the Chrome extension too.
- Python server, mailbox (`posta.py`), coordination, tests: standard library, no macOS APIs.
- Kokoro voice (`kokoro-onnx`) and whisper.cpp exist for Linux and Windows.
- The new install scripts are macOS-only (`installa_dipendenze.sh`); the model download
  (`scarica_modelli.py`) is plain Python and works anywhere.

## What is tied to macOS

| Area | macOS today (where) | Linux | Windows |
|---|---|---|---|
| Program paths | `/opt/homebrew/bin/whisper-cli`, `whisper-server`, `ffmpeg` hard-coded (`server.py`, `whisper_caricato.py`, `banco_voce.py`, `avvia.command`) | `shutil.which()` + env override | same, `.exe` |
| Secrets (DeepSeek key, calendar token) | `security` Keychain (`cervello.py`, `server.py`, `calendario.py`, `collega_calendario.py`) | Secret Service via `secret-tool` (libsecret) | Credential Manager (PowerShell `CredentialManager` or the `keyring` package) |
| Notifications and sounds (mailbox) | `osascript`, `afplay`, `say` (`posta.py`) | `notify-send`, `paplay` | PowerShell toast, `System.Media.SoundPlayer` |
| Process list / stop | `/bin/ps -axo command` (`claude_stato.py`), `pkill -f` (`whisper_caricato.py`) | same commands work | `tasklist` / `taskkill`, or `psutil` |
| Fast transcription | Hex (`/Applications/Hex.app`, macOS only) | none: whisper only (already the fallback) | none: whisper only |
| Start at login | LaunchAgent `com.mascor.ciro`, `~/.local/bin/ciro`, `avvia.command` | systemd user unit | Task Scheduler entry, `.cmd` launcher |
| Dependencies | Homebrew (`installa_dipendenze.sh`) | apt / dnf | winget (ffmpeg), whisper.cpp release binaries |
| Data folders | `~/.config/faccia`, `~/.local/share/...` | same (XDG) | `%APPDATA%` / `%LOCALAPPDATA%` |

## Proposed order of work

1. **One `piattaforma.py` module** (on macOS too, no behaviour change): program paths via
   `shutil.which()` with the current paths as fallback, secrets (`leggi_segreto`,
   `salva_segreto`), notification and sound, process list. All the code above calls it.
   The full test suite must stay green on macOS. *This is the step that unlocks the others.*
2. **Linux**, the closer one: `secret-tool`, `notify-send`/`paplay`, systemd user unit,
   install script for apt/dnf. Test on Ubuntu LTS (VM or a spare machine).
3. **Windows**: Credential Manager, toast and sounds, `taskkill`, Task Scheduler, data under
   `%APPDATA%`, paths with `pathlib` everywhere. Test on Windows 11.
4. **CI**: GitHub Actions running the test suite on macOS, Ubuntu and Windows (no models:
   `CIRO_TEST_SENZA_WHISPER=1`, from #81).

Out of scope: Hex on other systems (whisper stays the fallback), Intel Macs.

## Proposed issues (new milestone, to approve)

Milestone **"M10 Portable core"**, done when the suite passes on macOS, Ubuntu and Windows in CI:

1. `piattaforma.py`: program paths through one module (macOS unchanged)
2. `piattaforma.py`: secrets through one module (Keychain on macOS)
3. `piattaforma.py`: notifications, sounds and process list through one module
4. CI: test suite on macOS, Ubuntu and Windows
5. Linux: secrets, notifications, autostart and install script
6. Windows: secrets, notifications, autostart and install notes

## Open questions for the maintainer

- Linux and Windows: who tests on real machines (co-maintainers, contributors)? The plan assumes a
  VM for Linux and one real Windows 11 PC.
- Secrets on Windows/Linux: the `keyring` package (one dependency, all platforms) or
  native commands only (no dependency, more code)? Proposal: native commands, as today on macOS.
