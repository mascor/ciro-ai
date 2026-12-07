#!/bin/bash
# Linux: starts Ciro's local server and opens the page (#90). Same as avvia.command on macOS.
#   ciro/linux/avvia.sh            server + browser
#   ciro/linux/avvia.sh --server   server only (used by the systemd service)
cd "$(dirname "$0")/.." || exit 1
PORTA="${FACCIA_PORTA:-8765}"
SOLO_SERVER=0
[ "${1:-}" = "--server" ] && SOLO_SERVER=1

apri() { xdg-open "http://127.0.0.1:${PORTA}/" >/dev/null 2>&1 || true; }

if curl -s -o /dev/null --max-time 1 "http://127.0.0.1:${PORTA}/api/stato"; then
  [ "$SOLO_SERVER" = 0 ] && apri
  exit 0
fi

if [ "$SOLO_SERVER" = 0 ]; then
  (
    for _ in $(seq 1 40); do
      if curl -s -o /dev/null --max-time 1 "http://127.0.0.1:${PORTA}/api/stato"; then apri; exit 0; fi
      sleep 0.25
    done
  ) &
fi

# personal settings, kept outside the repository (CIRO_UTENTE, CIRO_NOMI_UTENTE, CIRO_PYTHON...)
[ -f "$HOME/.config/ciro/env" ] && . "$HOME/.config/ciro/env"

PY="${CIRO_PYTHON:-$HOME/.local/share/kokoro/venv/bin/python}"
exec "$PY" -I ./server.py "$PORTA"
