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
echo "  5 - Etapa 5: paper trading (uma rodada agora, com dinheiro de mentira)"
echo "  5s - Etapa 5 sempre ligada (uma rodada por hora; deixe o Terminal aberto)"
echo "  6 - Etapa 6: base estatística (o robô se audita: sorte ou vantagem)"
echo "  7 - Etapa 7: mais dados e ideias (a cesta das 20 moedas da OKX)"
echo "  8 - Etapa 8: radar (o que as estratégias fazem agora, com aviso no Telegram)"
echo "  8s - Radar sempre ligado (paper trading e radar, uma rodada por hora; deixe o Terminal aberto)"
echo "  8t - Testar o Telegram (manda uma mensagem de teste para o seu celular)"
echo "  8c - Descobrir o número da sua conversa com o bot (o chat_id)"
echo "  9 - Etapa 9: aprende sozinho (campeã e desafiantes, com prova em dados novos)"
echo "  9v - Voltar para a campeã anterior da etapa 9"
echo "  10 - Etapa 10: disjuntores (limites de perda e tamanho das compras)"
echo "  10p - PARAR TUDO agora (o robô não compra mais até você religar)"
echo "  10r - Religar depois de uma parada"
echo "  11 - Etapa 11: conta demo da OKX (uma rodada, com dinheiro de mentira)"
echo "  11t - Testar a chave demo da OKX (sem mandar nenhuma ordem)"
echo "  12 - Etapa 12: dinheiro de verdade (TRAVADO até todas as travas passarem)"
echo "  12s - Ver as travas da etapa 12 (sem mandar nenhuma ordem)"
echo "  12c - Confirmar o teto da etapa 12, digitando a frase"
printf "Digite 1, 2, 3, 4, 4b, 5, 5s, 6, 7, 8, 8s, 8t, 8c, 9, 9v, 10, 10p, 10r, 11, 11t, 12, 12s ou 12c e aperte Enter: "
read -r ETAPA
[ -z "$ETAPA" ] && ETAPA=1
case "$ETAPA" in
  1|2|3|4|4b|5|6|7|8|9|10|11|12) ;;
  4B) ETAPA=4b ;;
  5s|5S)
    # no Mac, o caffeinate impede o computador de dormir enquanto o robô estiver ligado
    if command -v caffeinate >/dev/null 2>&1; then
      exec caffeinate -i .venv/bin/python etapa5.py --sempre "$@"
    fi
    exec .venv/bin/python etapa5.py --sempre "$@" ;;
  8s|8S)
    if command -v caffeinate >/dev/null 2>&1; then
      exec caffeinate -i .venv/bin/python etapa8.py --sempre "$@"
    fi
    exec .venv/bin/python etapa8.py --sempre "$@" ;;
  8t|8T) exec .venv/bin/python etapa8.py --testar-telegram ;;
  8c|8C) exec .venv/bin/python etapa8.py --descobrir-chat ;;
  9v|9V) exec .venv/bin/python etapa9.py --voltar ;;
  10p|10P) exec .venv/bin/python etapa10.py --parar ;;
  10r|10R) exec .venv/bin/python etapa10.py --religar ;;
  11t|11T) exec .venv/bin/python etapa11.py --testar ;;
  12s|12S) exec .venv/bin/python etapa12.py --status ;;
  12c|12C) exec .venv/bin/python etapa12.py --confirmar ;;
  *) echo "Essa etapa não existe. Rode de novo e digite 1, 2, 3, 4, 4b, 5, 5s, 6, 7, 8, 8s, 8t, 8c, 9, 9v, 10, 10p, 10r, 11, 11t, 12, 12s ou 12c."; exit 1 ;;
esac

.venv/bin/python "etapa$ETAPA.py" "$@"
