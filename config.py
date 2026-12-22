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
# Outras estratégias que a etapa 1 também testa (troque o "nome" e os números):
#   {"nome": "rompimento", "maxima_de": 20, "minima_de": 10, "stop_loss": 0.08}
#   {"nome": "rsi_reversao", "periodo": 14, "compra_abaixo": 30, "vende_acima": 60, "stop_loss": 0.08}
#   {"nome": "cruzamento_medias", "media_rapida": 20, "media_lenta": 50, "filtro_tendencia": 200, "stop_loss": 0.08}


# ================================================================
#  ETAPA 2 — MINERAR ESTRATÉGIAS (testar muitas combinações)
# ================================================================

# A etapa 2 usa SÓ o período de treino: de DATA_INICIAL até FIM_DO_TREINO.
# Tudo depois disso fica guardado, sem ninguém olhar, para a etapa 3 conferir
# se as melhores combinações eram boas de verdade ou só tiveram sorte.
FIM_DO_TREINO = "2025-06-30"

# Tamanhos de vela testados na mineração.
TIMEFRAMES_ETAPA2 = ["4h", "1d"]

# As combinações testadas. Cada lista é um parâmetro; o programa testa todas as misturas
# (as que não fazem sentido, como média rápida maior que a lenta, ficam de fora).
BUSCA = {
    # compra quando a média rápida cruza para cima da lenta; vende quando cruza para baixo.
    # filtro_tendencia 200 = só compra se o preço estiver acima da média de 200 velas (0 = sem filtro)
    "cruzamento_medias": {
        "media_rapida": [5, 10, 15, 20, 30, 40, 50],
        "media_lenta": [20, 30, 50, 75, 100, 150, 200],
        "filtro_tendencia": [0, 200],
        "stop_loss": [0, 0.05, 0.08, 0.12],
    },
    # compra quando fecha acima da máxima das últimas N velas;
    # vende quando fecha abaixo da mínima das últimas M velas
    "rompimento": {
        "maxima_de": [10, 20, 30, 55],
        "minima_de": [5, 10, 20],
        "stop_loss": [0, 0.08, 0.12],
    },
    # compra quando o RSI cai abaixo de X (preço "esticado" para baixo);
    # vende quando o RSI volta para cima de Y
    "rsi_reversao": {
        "periodo": [7, 14, 21],
        "compra_abaixo": [20, 25, 30, 35],
        "vende_acima": [50, 60, 70],
        "stop_loss": [0, 0.08, 0.12],
    },
}

# Combinação com menos operações que isso no treino é descartada: amostra pequena demais.
MINIMO_OPERACOES = 20

# Quantas candidatas vão para a etapa 3, e no máximo quantas de um mesmo par.
CANDIDATAS = 10
CANDIDATAS_POR_PAR = 3


# ================================================================
#  ETAPA 3 — RE-TESTAR NO PERÍODO GUARDADO (o funil)
# ================================================================

# As candidatas da etapa 2 são testadas só nos dados DEPOIS do fim do treino, que elas nunca viram.
# Para sobreviver, cada candidata precisa passar em TODOS os critérios ligados abaixo
# (para desligar um critério, troque o valor por 0 ou False):
FUNIL = {
    "lucrar": True,               # terminar o período guardado no lucro
    "ganhar_do_buy_hold": True,   # nota melhor que a de quem só comprou e segurou no mesmo período
    "queda_maxima": 0.35,         # não cair mais que 35% a partir do topo
    "minimo_operacoes": 8,        # pelo menos 8 operações (com menos que isso, pode ser sorte)
    "melhor_que_acaso": 0.80,     # ganhar de pelo menos 80% dos robôs que compram em velas sorteadas
}

# Quantos robôs aleatórios comparar com cada candidata.
ROBOS_ALEATORIOS = 300


# ================================================================
#  ETAPA 4 — MONTAR A CARTEIRA
# ================================================================

# Sobreviventes que sobem e descem juntas contam como uma ideia só (a mesma regra com números parecidos).
# Mede-se pela correlação dos resultados de cada dia: 1 = sempre juntas, 0 = sem relação.
# 0.70 = correlação de 0,70 ou mais conta como a mesma ideia.
CORRELACAO_MESMA_IDEIA = 0.70

# Cada ideia é testada nestes pares com os mesmos números, sem reajustar nada. A carteira divide
# o dinheiro (o mesmo capital das etapas 2 e 3) igual entre todas as combinações ideia × par.
PARES_DA_CARTEIRA = PARES


# ================================================================
#  ETAPA 4b — FILTROS DE SENTIMENTO E MACRO
# ================================================================

# Cada filtro só pode CANCELAR uma compra (nunca cria uma); a venda continua igual.
# Índice de Medo e Ganância, de 0 a 100: acima de GANANCIA_EXTREMA o filtro "ganância" não deixa
# comprar; abaixo de MEDO_EXTREMO, o filtro "medo" não deixa.
GANANCIA_EXTREMA = 75
MEDO_EXTREMO = 25

# Dias da média que diz se o bitcoin e a Nasdaq estão em alta (200 é o mais usado).
MEDIA_DA_TENDENCIA = 200

# Cada filtro é comparado com filtros de mentira: ele mesmo, deslocado no tempo. Para passar,
# precisa ganhar de FILTRO_MELHOR_QUE_ACASO deles (0.80 = de 80%).
FILTROS_DE_MENTIRA = 200
FILTRO_MELHOR_QUE_ACASO = 0.80


# ================================================================
#  ETAPA 5 — PAPER TRADING (DINHEIRO DE MENTIRA, PREÇOS DE VERDADE)
# ================================================================

# Dinheiro de mentira da conta, dividido igual entre as fatias da carteira da etapa 4.
CAPITAL_DO_PAPER = 1000.0

# Onde a conta de mentira fica guardada. None = numa pasta "robo-cripto-paper" dentro da sua pasta de
# usuário (no Windows, C:/Users/<você>/robo-cripto-paper). Fica fora do projeto de propósito: assim a
# conta continua valendo quando você baixar uma versão nova do código.
PASTA_DO_PAPER = None

# Critérios para dizer que o robô funciona ao vivo do jeito que foi testado e pode ir para a conta
# demo da corretora. Não são critérios de lucro.
PAPER_DIAS_MINIMOS = 90
PAPER_OPERACOES_MINIMAS = 10
PAPER_AO_VIVO_MINIMO = 0.90  # parte das ordens que precisam sair ao vivo, com o robô ligado


# ================================================================
#  ETAPA 6 — BASE ESTATÍSTICA (O ROBÔ SE AUDITA)
# ================================================================

# Walk-forward: o robô escolhe as combinações olhando WF_TREINO_MESES meses, opera os WF_TESTE_MESES
# meses seguintes (que ele nunca viu), anda WF_TESTE_MESES meses e repete até hoje.
WF_TREINO_MESES = 12
WF_TESTE_MESES = 3
# Mínimo de operações nos meses de treino de cada janela (o mesmo papel de MINIMO_OPERACOES na etapa 2).
WF_MINIMO_OPERACOES = 8
# Quantas vezes repetir o processo escolhendo no sorteio, e de quantas dessas escolhas o método
# precisa ganhar (0.80 = de 80%).
WF_SORTEIOS = 500
WF_MELHOR_QUE_SORTEIO = 0.80

# Bootstrap: quantos históricos alternativos sortear para o teste de Hansen, e o tamanho médio dos
# blocos de dias seguidos (no mercado, um dia ruim costuma puxar outro).
BOOTSTRAP_AMOSTRAS = 1000
BOOTSTRAP_BLOCO_DIAS = 10

# Monte Carlo: quantos anos possíveis simular para medir o risco. O limite de queda é o
# "queda_maxima" do FUNIL (35%): a queda de 1 em cada 20 anos simulados precisa caber nele.
MONTE_CARLO_CAMINHOS = 10000

# Confiança exigida no Sharpe deflacionado e no teste de Hansen (0.95 = 95%).
CONFIANCA_MINIMA = 0.95


# ================================================================
#  ETAPA 7 — MAIS DADOS E IDEIAS (A CESTA DE MOEDAS)
# ================================================================

# Onde o robô vai operar no fim: a OKX da Europa (licença MiCA por Malta). É ela que define as moedas.
CORRETORA_DE_OPERACAO = "myokx"
# Na União Europeia, os pares à vista são em USDC ou EUR (USDT não é aceito pela MiCA).
MOEDA_DE_COTACAO = "USDC"
# Quantas moedas, das com mais volume, e quais nunca entram (stablecoins e moedas "embrulhadas").
TAMANHO_DO_UNIVERSO = 20
FORA_DO_UNIVERSO = ["USDT", "USDC", "DAI", "FDUSD", "TUSD", "USDE", "PYUSD", "USDD", "EUR", "EURC", "EURT", "EURI",
                    "GBP", "WBTC", "WETH", "STETH", "WSTETH", "WBETH", "CBBTC", "XAUT", "PAXG"]
# Mais anos de dados dão mais poder aos testes. Moeda com menos de 1 ano de velas fica de fora.
DATA_INICIAL_ETAPA7 = "2021-01-01"
MINIMO_DIAS_DE_HISTORICO = 365
# Moedas menores custam mais para negociar que o bitcoin: 0,2% de slippage em cada ordem.
SLIPPAGE_ETAPA7 = 0.002
# Quantas ideias escolher em cada janela (no máximo 2 do mesmo tipo).
CANDIDATAS_ETAPA7 = 4

# Freios de contexto: com eles ligados, a força relativa vai para o caixa e a explosão não compra.
VIX_ALTO = 30            # o VIX (medo da bolsa americana) acima de 30
DOLAR_SUBINDO = 0.02     # o índice do dólar do Fed subiu mais de 2% em 20 dias
FUNDING_ALTO = 0.0005    # funding do bitcoin acima de 0,05% a cada 8 horas (alavancagem eufórica)

# As ideias (poucas e com base em pesquisa; cada combinação conta como um teste na auditoria).
#   forca_relativa: todo domingo, as `quantas` moedas que mais subiram em `janela` dias; com tendência,
#                   só as que estão acima da própria média de 50 dias.
#   explosao: compra a moeda que fecha na maior alta de `rompimento` dias com volume `volume` vezes acima
#             do normal; vende depois de `dias` dias ou com 10% de queda.
BUSCA_ETAPA7 = {
    "forca_relativa": {"janela": [7, 14, 28, 56], "quantas": [3, 5], "tendencia": [0, 1],
                       "contexto": ["nenhum", "vix", "dolar", "funding"]},
    "explosao": {"volume": [2, 3], "rompimento": [20, 55], "dias": [5, 10],
                 "contexto": ["nenhum", "vix", "dolar", "funding"]},
}


# ================================================================
#  ETAPA 8 — RADAR COM AVISO NO TELEGRAM
# ================================================================

# Arquivo com a chave do seu bot do Telegram. None = o lugar padrão, FORA da pasta do projeto:
#   <sua pasta de usuário>/robo-cripto-chaves/telegram.json
# O passo a passo para criar o bot e esse arquivo está no LEIA-ME. O robô nunca mostra a chave na tela.
TELEGRAM_CHAVES = None
# O resumo do dia chega na primeira rodada depois desta hora (relógio do seu PC).
RADAR_HORA_DO_RESUMO = 8
# Entre estas duas horas, os avisos chegam sem som. None = sempre com som.
RADAR_SILENCIO = (23, 7)


# ================================================================
#  ETAPA 9 — APRENDE SOZINHO (CAMPEÃ E DESAFIANTES)
# ================================================================

# A cada quantos dias o robô refaz a escolha da etapa 7 com os 12 meses mais recentes (e o espaço entre
# um julgamento e outro de cada desafiante).
APRENDER_A_CADA_DIAS = 30
# O primeiro julgamento de uma desafiante vem com tantos dias de dados novos...
APRENDER_DIAS_MINIMOS = 90
# ...e o último, aqui: quem não provar até ele sai do teste (90, 120, 150 e 180 dias = 4 julgamentos).
APRENDER_DIAS_MAXIMOS = 180
# A prova: chance de não ser sorte (0.95 = 95%), dividida entre as desafiantes julgadas na mesma rodada.
APRENDER_CONFIANCA = 0.95
# Históricos sorteados no bootstrap de cada julgamento, e quantas desafiantes podem ficar em teste ao mesmo tempo.
APRENDER_AMOSTRAS = 2000
APRENDER_MAXIMO_DESAFIANTES = 6


# ================================================================
#  ETAPA 10 — DISJUNTORES
# ================================================================

# Os disjuntores olham o fechamento de cada dia (00:00 UTC) e decidem para o dia seguinte. Cripto oscila
# muito: uma cesta perde 3% num dia com frequência; os limites abaixo pegam os dias e meses ruins de verdade.
PERDA_MAXIMA_DIA = 0.05     # o dia fechou perdendo mais de 5%: sem compras novas no dia seguinte
PERDA_MAXIMA_SEMANA = 0.10  # a semana já perde mais de 10%: sem compras novas até o fim da semana
PERDA_MAXIMA_MES = 0.15     # o mês já perde mais de 15%: sem compras novas até o fim do mês
# A queda desde o topo que vende tudo e para até você religar. None = a queda de 1 em 20 anos do Monte Carlo
# da auditoria (etapa 6 para a conta de mentira, etapa 7 para a cesta), sem passar da queda_maxima do FUNIL.
QUEDA_PARA_PARAR = None
# O tamanho das compras: volatilidade alvo ao ano, medida em tantos dias; a compra nunca fica abaixo do mínimo.
VOLATILIDADE_ALVO = 0.60
VOLATILIDADE_JANELA_DIAS = 30
TAMANHO_MINIMO = 0.25


# ================================================================
#  ETAPA 11 — CONTA DEMO DA OKX
# ================================================================

# Arquivo com a chave DEMO da OKX. None = o lugar padrão, FORA da pasta do projeto:
#   <sua pasta de usuário>/robo-cripto-chaves/okx_demo.json
# O passo a passo para criar a chave demo está no LEIA-ME. O robô nunca mostra a chave na tela.
OKX_DEMO_CHAVES = None
# Quantos USDC da conta demo o robô usa (o resto da conta demo fica de fora).
DEMO_CAPITAL = 1000.0
# Diferenças menores que isto (da conta) não viram ordem: evita pagar taxa por pouco.
DEMO_TOLERANCIA = 0.02
# O checklist "Pronto para dinheiro de verdade?": dias de conta demo, ordens executadas, parte máxima de
# ordens recusadas e a diferença máxima entre a conta demo e o backtest das mesmas estratégias.
DEMO_DIAS_MINIMOS = 60
DEMO_ORDENS_MINIMAS = 20
DEMO_RECUSADAS_MAXIMO = 0.05
DEMO_DIFERENCA_MAXIMA = 0.03


# ================================================================
#  ETAPA 12 — DINHEIRO DE VERDADE (TRAVADO)
# ================================================================

# Fica False até TODAS as outras travas passarem: auditoria da cesta 5 de 5, paper trading e conta demo
# com o checklist todo verde, a chave de verdade criada e a sua confirmação digitada (opção 12c).
# Isto não é recomendação de investimento: a decisão de ligar é sua.
REAL_HABILITADO = False
# Arquivo com a chave DE VERDADE da OKX (só permissões de ler e negociar, NUNCA de saque). None = o lugar
# padrão, fora do projeto: <sua pasta de usuário>/robo-cripto-chaves/okx_real.json
OKX_REAL_CHAVES = None
# O máximo que o robô usa da conta de verdade (o código não aceita mais que 1.000 USDC) e o máximo por compra.
CAPITAL_MAXIMO_REAL = 100.0
ORDEM_MAXIMA_REAL = 25.0
