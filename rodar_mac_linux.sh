#!/bin/sh
# Roda a etapa 1 no Mac ou no Linux. No Terminal, dentro desta pasta:  sh rodar_mac_linux.sh
cd "$(dirname "$0")" || exit 1

if [ ! -x .venv/bin/python ]; then
  echo "Criando o ambiente do robô (só na primeira vez)..."
  python3 -m venv .venv || {
    echo "Não consegui criar o ambiente. Instale o Python 3: https://www.python.org/downloads/"
    echo "(No Ubuntu/Debian também pode faltar o pacote python3-venv: sudo apt install python3-venv)"
    exit 1
  }
fi

echo "Conferindo as bibliotecas (na primeira vez demora 1 a 2 minutos)..."
.venv/bin/python -m pip install --disable-pip-version-check -q -r requirements.txt || {
  echo "Não consegui instalar as bibliotecas. Confira a internet e tente de novo."
  exit 1
}

.venv/bin/python etapa1.py "$@"
