# Robô cripto — Etapa 1: baixar dados e testar uma estratégia

**Nada aqui usa dinheiro de verdade.** O programa só lê preços públicos e faz uma simulação com o passado.

## O que ele faz

1. **Baixa o histórico de preços** (`data_download`) de BTC, ETH, SOL, BNB e DOGE, em velas de 4 horas, desde 01/01/2023. São dados públicos: não precisa de conta na corretora nem de chave de API.
2. **Testa a estratégia vela por vela** (cruzamento de médias, com stop de 8%), cobrando 0,1% de taxa e 0,05% de slippage em cada ordem, como na vida real. O sinal aparece no fechamento de uma vela e a ordem entra na abertura da seguinte, então o robô nunca "vê o futuro".
3. **Gera um relatório** e abre no navegador: resultado, comparação com o buy & hold, quedas, mês a mês, onde ele comprou e vendeu, e cada operação.

## Como rodar no Windows

1. **Instale o Python** (só uma vez): baixe em <https://www.python.org/downloads/>, abra o instalador e **marque "Add python.exe to PATH"** antes de clicar em *Install Now*.
2. **Extraia este zip** numa pasta, por exemplo `Documentos\robo-cripto` (botão direito no zip → *Extrair tudo*).
3. **Dê dois cliques em `rodar_windows.bat`.**
   - Na primeira vez ele prepara tudo (1 a 2 minutos) e depois baixa os preços (mais 1 a 3 minutos).
   - No fim, o relatório abre sozinho no navegador.
   - Se aparecer "O Windows protegeu o computador", clique em *Mais informações* → *Executar assim mesmo*. É o aviso padrão para arquivos baixados da internet.

## No Mac ou no Linux

Abra o Terminal dentro da pasta e rode: `sh rodar_mac_linux.sh`

## Mudar o teste

Abra o `config.py` com o Bloco de Notas (botão direito → *Abrir com* → *Bloco de Notas*) e mude o que quiser: pares, tamanho das velas, data inicial, capital, taxas e os números da estratégia. Salve e rode de novo. Os preços já baixados são reaproveitados: ele só baixa o que falta.

Ideias para os primeiros testes:

- troque as médias para 10 e 30 e veja o que acontece com o número de operações e com as taxas;
- troque o `TIMEFRAME` para `"1h"` ou `"1d"`;
- coloque `"stop_loss": 0` e compare a queda máxima.

Sem internet, usando os dados já baixados: no Prompt de Comando, dentro da pasta, rode `rodar_windows.bat --offline` (no Mac ou no Linux: `sh rodar_mac_linux.sh --offline`).

## Onde fica cada coisa

| Arquivo ou pasta | O que é |
|---|---|
| `config.py` | as configurações (o único arquivo que você precisa mexer) |
| `etapa1.py` | o programa principal |
| `robo/` | as peças: `dados.py` (download), `estrategias.py`, `backtest.py` (o motor) e `relatorio.py` |
| `dados/` | os preços baixados, em CSV (abre no Excel) |
| `resultados/relatorio_etapa1.html` | o relatório |
| `resultados/operacoes_BTCUSDT.csv` | cada operação simulada (um arquivo por par) |
| `testes/` | testes automáticos que conferem as contas do motor |
| `.venv/` | o ambiente do robô, criado na primeira vez (pode ignorar) |

## Como ler o resultado sem se enganar

- **Compare sempre com o buy & hold.** Se a estratégia ganhou menos que "só comprar e segurar", o robô não está ajudando.
- **Olhe a queda máxima, não só o lucro.** Ela mostra quanto a conta chegou a cair no pior momento.
- **Mais operações = mais taxas.** O relatório mostra quanto as taxas levaram.
- **Resultado bonito ainda não prova nada.** É fácil achar uma configuração que foi bem no passado por sorte. A etapa 3 existe para testar isso em dados que a estratégia nunca viu.

## Se der erro

- **"Não achei o Python"**: o `rodar_windows.bat` procura o Python pelo atalho `py`, pelo PATH e nas pastas padrão de instalação (`AppData\Local\Programs\Python` e `Arquivos de Programas`). Se mesmo assim não achar, instale (passo 1) marcando *Add python.exe to PATH* e rode de novo.
- **Atualizou ou desinstalou o Python?** Sem problema: o `rodar_windows.bat` percebe e recria o ambiente do robô sozinho.
- **"Nenhuma corretora respondeu"**: confira a internet. O programa tenta Binance, Bybit e OKX, nessa ordem.
- **Algo estranho depois de mexer em tudo**: apague a pasta `.venv` e rode de novo. Para baixar os preços do zero, apague a pasta `dados`.

## Testes automáticos (opcional)

No Windows, dentro da pasta (Terminal ou Prompt de Comando):

```
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest testes
```

No Mac ou no Linux, troque `.venv\Scripts\python` por `.venv/bin/python`. São 30 testes que conferem cada regra do motor (abertura seguinte, taxa, slippage, stop, "não ver o futuro") com contas feitas à mão.

## Próximas etapas

1. ✅ **data_download + backtest** (esta)
2. **mine_strategies**: testar milhares de combinações de regras automaticamente
3. **retest_funnel**: testar de novo as melhores em dados que elas nunca viram, para descartar sorte
4. **portfolio_run**: juntar as que sobreviverem numa carteira
5. **deploy_paper**: rodar ao vivo com dinheiro de mentira (paper trading)
6. **exec_status**: operar de verdade, com limites rígidos de perda

> **Para quando chegar a hora de operar da Irlanda:** as grandes corretoras na União Europeia tiraram os pares à vista em USDT (regra MiCA). Para testar, USDT é ótimo porque tem o histórico mais longo; para operar, a gente vai usar pares em USDC ou EUR.
