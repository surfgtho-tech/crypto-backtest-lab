#!/bin/sh
# Roda o robô no Mac ou no Linux. No Terminal, dentro desta pasta:  sh rodar_mac_linux.sh
cd "$(dirname "$0")" || exit 1

if [ ! -x .venv/bin/python ] || ! .venv/bin/python --version >/dev/null 2>&1; then
  rm -rf .venv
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

echo
echo "Qual etapa você quer rodar?"
echo "  1 - Etapa 1: baixar os preços e testar a estratégia do config.py"
echo "  2 - Etapa 2: minerar estratégias (testa milhares de combinações)"
echo "  3 - Etapa 3: re-testar as candidatas nos dados que elas nunca viram"
echo "  4 - Etapa 4: montar a carteira com as sobreviventes"
echo "  4b - Etapa 4b: testar filtros de sentimento e macro na carteira"
printf "Digite 1, 2, 3, 4 ou 4b e aperte Enter: "
read -r ETAPA
[ -z "$ETAPA" ] && ETAPA=1
case "$ETAPA" in
  1|2|3|4|4b) ;;
  4B) ETAPA=4b ;;
  *) echo "Essa etapa não existe. Rode de novo e digite 1, 2, 3, 4 ou 4b."; exit 1 ;;
esac

.venv/bin/python "etapa$ETAPA.py" "$@"
