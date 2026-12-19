"""
CONFIGURAÇÃO DO ROBÔ — ETAPA 1 (baixar dados + testar a estratégia)

Mude os valores abaixo, salve o arquivo e rode de novo.
Nada aqui usa dinheiro de verdade nem chave de API.
"""

# Corretoras de onde baixar os preços, em ordem de preferência.
# Se a primeira não responder, o programa tenta a próxima.
# São dados públicos: você NÃO precisa ter conta em nenhuma delas.
CORRETORAS = ["binance", "bybit", "okx"]

# Pares que vão ser testados (cada um com o seu próprio dinheiro de mentira).
# Os pares em USDT têm o histórico mais longo, por isso são o padrão para testar.
PARES = ["BTC/USDT", "ETH/USDT", "SOL/USDT", "BNB/USDT", "DOGE/USDT"]

# Tamanho de cada vela (candle): "15m", "1h", "4h" ou "1d".
# Velas menores = mais operações = mais taxas.
TIMEFRAME = "4h"

# A partir de quando baixar o histórico (ano-mês-dia).
DATA_INICIAL = "2023-01-01"

# Dinheiro de mentira com que cada par começa, em USDT.
CAPITAL_INICIAL = 1000.0

# Custo de cada ordem (compra ou venda):
TAXA = 0.001        # 0,1% por ordem (taxa padrão do mercado à vista da Binance)
SLIPPAGE = 0.0005   # 0,05%: diferença entre o preço que você queria e o que conseguiu

# ESTRATÉGIA: cruzamento de médias móveis
#   compra quando a média rápida cruza para CIMA da média lenta
#   vende  quando a média rápida cruza para BAIXO da média lenta
ESTRATEGIA = {
    "nome": "cruzamento_medias",
    "media_rapida": 20,   # quantas velas entram na média rápida
    "media_lenta": 50,    # quantas velas entram na média lenta
    "stop_loss": 0.08,    # vende se cair 8% abaixo do preço de compra (0 = sem stop)
}
