#!/bin/bash
# Linux: checks and installs what Ciro needs (#90). Debian/Ubuntu (apt) and Fedora (dnf).
# Safe to run again: what is already there is skipped.
#
#   ciro/linux/installa.sh             check and install the missing packages (asks for sudo)
#   ciro/linux/installa.sh --check     only check, install nothing
#   ciro/linux/installa.sh --service   also start Ciro at login (systemd user service)
#
# Exit code: 0 everything is there, 1 something is still missing (see the messages).

set -u
SOLO_CONTROLLO=0
SERVIZIO=0
for argomento in "$@"; do
  case "$argomento" in
    --check) SOLO_CONTROLLO=1 ;;
    --service) SERVIZIO=1 ;;
  esac
done
QUI="$(cd "$(dirname "$0")" && pwd)"
MANCA=0
ok()    { echo "ok       $1"; }
manca() { echo "MISSING  $1"; MANCA=1; }

if [ "$(uname -s)" != "Linux" ]; then
  manca "Linux: this script is for Linux (macOS: ciro/strumenti/installa_dipendenze.sh)"
  exit 1
fi

if command -v apt-get >/dev/null 2>&1; then
  GESTORE=apt
  # program -> package
  PACCHETTI="ffmpeg:ffmpeg python3:python3 curl:curl secret-tool:libsecret-tools notify-send:libnotify-bin paplay:pulseaudio-utils spd-say:speech-dispatcher xdg-open:xdg-utils"
  installa_pacchetto() { sudo apt-get install -y "$1"; }
elif command -v dnf >/dev/null 2>&1; then
  GESTORE=dnf
  PACCHETTI="ffmpeg:ffmpeg-free python3:python3 curl:curl secret-tool:libsecret notify-send:libnotify paplay:pulseaudio-utils spd-say:speech-dispatcher-utils xdg-open:xdg-utils"
  installa_pacchetto() { sudo dnf install -y "$1"; }
else
  manca "a package manager: apt or dnf (install the programs listed in docs/portability.md by hand)"
  exit 1
fi
ok "package manager ($GESTORE)"

for coppia in $PACCHETTI; do
  programma="${coppia%%:*}"
  pacchetto="${coppia#*:}"
  if command -v "$programma" >/dev/null 2>&1; then
    ok "$programma"
  elif [ "$SOLO_CONTROLLO" = 1 ]; then
    manca "$programma (package $pacchetto)"
  else
    echo "install  $pacchetto"
    if installa_pacchetto "$pacchetto" && command -v "$programma" >/dev/null 2>&1; then ok "$programma"
    else manca "$programma: installing $pacchetto failed"; fi
  fi
done

# whisper.cpp has no distribution package: build it (github.com/ggml-org/whisper.cpp)
for programma in whisper-cli whisper-server; do
  command -v "$programma" >/dev/null 2>&1 && ok "$programma" \
    || manca "$programma: build whisper.cpp (github.com/ggml-org/whisper.cpp) and put it in the PATH"
done
command -v opencode >/dev/null 2>&1 && ok "OpenCode" || manca "OpenCode: see https://opencode.ai"

if [ "$SERVIZIO" = 1 ]; then
  UNITA="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user/ciro.service"
  if [ "$SOLO_CONTROLLO" = 1 ]; then
    [ -f "$UNITA" ] && ok "systemd service ($UNITA)" || manca "systemd service (run with --service)"
  else
    mkdir -p "$(dirname "$UNITA")"
    sed "s#@AVVIA@#$QUI/avvia.sh#" "$QUI/ciro.service" > "$UNITA"
    if systemctl --user daemon-reload && systemctl --user enable --now ciro.service; then
      ok "systemd service ($UNITA)"
    else
      manca "systemd service: systemctl --user enable failed"
    fi
  fi
fi

[ "$MANCA" = 0 ] && echo "All the dependencies are there. Next: python3 ciro/strumenti/scarica_modelli.py"
exit "$MANCA"
