#!/bin/bash
# Instala la Fábrica de Clips en macOS. Doble clic, o: ./instalar.command
cd "$(dirname "$0")" || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

pausa() { echo; read -r -p "Pulsa Enter para cerrar…" _; }

if ! command -v brew >/dev/null 2>&1; then
  echo "Falta Homebrew (el instalador de programas para Mac)."
  echo "Pega esto en la Terminal, espera a que termine y vuelve a abrir instalar.command:"
  echo
  echo '  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"'
  pausa; exit 1
fi

echo "1/3 Instalando ffmpeg y Python (puede tardar unos minutos)…"
brew install ffmpeg python@3.12 || { echo "Falló la instalación con Homebrew."; pausa; exit 1; }

PY="$(brew --prefix python@3.12)/bin/python3.12"
echo "2/3 Preparando la app…"
"$PY" -m venv .venv || { echo "No pude crear el entorno de Python."; pausa; exit 1; }
.venv/bin/pip install --quiet --upgrade pip
.venv/bin/pip install --quiet -r requirements.txt || { echo "Falló la instalación de dependencias."; pausa; exit 1; }

echo "3/3 Revisando…"
echo
.venv/bin/python -m fabrica revisar
echo
echo "Para usarla: doble clic en iniciar.command"
pausa
