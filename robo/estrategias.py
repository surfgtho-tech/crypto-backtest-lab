"""
Estratégias.

Cada estratégia recebe as velas e devolve:
  entrada     -> True na vela em que aparece o sinal de COMPRA
  saida       -> True na vela em que aparece o sinal de VENDA
  indicadores -> as linhas que vale a pena desenhar no gráfico

O sinal aparece no fechamento da vela; quem decide QUANDO executar é o backtest
(na abertura da vela seguinte), para o robô nunca "ver o futuro".
"""


def cruzamento_medias(velas, media_rapida=20, media_lenta=50, **_):
    """Compra quando a média rápida cruza para cima da lenta; vende quando cruza para baixo."""
    media_rapida, media_lenta = int(media_rapida), int(media_lenta)
    if not 1 <= media_rapida < media_lenta:
        raise SystemExit("No config.py, a media_rapida precisa ser menor que a media_lenta (ex.: 20 e 50).")

    fechamento = velas["close"]
    rapida = fechamento.ewm(span=media_rapida, adjust=False).mean()
    lenta = fechamento.ewm(span=media_lenta, adjust=False).mean()

    acima = rapida > lenta
    antes = acima.shift(1, fill_value=False)
    entrada = acima & ~antes   # acabou de cruzar para cima
    saida = ~acima & antes     # acabou de cruzar para baixo

    # As primeiras velas servem só para as médias "esquentarem": nada de sinal ali.
    aquecimento = 2 * media_lenta
    entrada.iloc[:aquecimento] = False
    saida.iloc[:aquecimento] = False

    indicadores = {
        f"Média rápida ({media_rapida})": rapida,
        f"Média lenta ({media_lenta})": lenta,
    }
    return entrada, saida, indicadores


ESTRATEGIAS = {
    "cruzamento_medias": cruzamento_medias,
}

DESCRICOES = {
    "cruzamento_medias": "Cruzamento de médias móveis",
}


def resumo_parametros(nome, params):
    """Os parâmetros em português, para o cabeçalho do relatório."""
    if nome == "cruzamento_medias":
        return f"médias de {params.get('media_rapida')} e {params.get('media_lenta')} velas"
    return ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in params.items())
