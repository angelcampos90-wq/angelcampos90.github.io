#!/bin/bash
# Abre el panel de la Fábrica de Clips. Doble clic, o: ./iniciar.command
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [ ! -x .venv/bin/python ]; then
  echo "Primero ejecuta instalar.command"
  read -r -p "Pulsa Enter para cerrar…" _
  exit 1
fi

(sleep 2; open "http://localhost:8765") &
exec .venv/bin/python -m fabrica
