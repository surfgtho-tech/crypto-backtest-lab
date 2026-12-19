"""
Estratégias.

Cada estratégia recebe as velas e devolve:
  entrada     -> True na vela em que aparece o sinal de COMPRA
  saida       -> True na vela em que aparece o sinal de VENDA
  indicadores -> as linhas (na escala do preço) que vale a pena desenhar no gráfico

O sinal aparece no fechamento da vela; quem decide QUANDO executar é o backtest
(na abertura da vela seguinte), para o robô nunca "ver o futuro".

`cache` (opcional) guarda indicadores já calculados: na mineração (etapa 2) a mesma
média é usada por centenas de combinações, então vale calcular uma vez só.
"""

from .formato import pct


# ---------------------------------------------------------------- indicadores

def _guardado(cache, chave, calcular):
    if cache is None:
        return calcular()
    if chave not in cache:
        cache[chave] = calcular()
    return cache[chave]


def ema(velas, periodo, cache=None):
    """Média móvel exponencial do fechamento (dá mais peso aos preços recentes)."""
    return _guardado(cache, ("ema", periodo), lambda: velas["close"].ewm(span=periodo, adjust=False).mean())


def rsi(velas, periodo, cache=None):
    """RSI de Wilder, de 0 a 100: perto de 0 = só caiu nas últimas velas; perto de 100 = só subiu."""
    def calcular():
        variacao = velas["close"].diff()
        ganhos = variacao.clip(lower=0)
        perdas = -variacao.clip(upper=0)
        media_ganhos = ganhos.ewm(alpha=1 / periodo, adjust=False, min_periods=periodo).mean()
        media_perdas = perdas.ewm(alpha=1 / periodo, adjust=False, min_periods=periodo).mean()
        return 100 - 100 / (1 + media_ganhos / media_perdas)
    return _guardado(cache, ("rsi", periodo), calcular)


def maxima_anterior(velas, n, cache=None):
    """Maior máxima das n velas ANTERIORES (a vela atual não entra)."""
    return _guardado(cache, ("max", n), lambda: velas["high"].rolling(n).max().shift(1))


def minima_anterior(velas, n, cache=None):
    """Menor mínima das n velas ANTERIORES (a vela atual não entra)."""
    return _guardado(cache, ("min", n), lambda: velas["low"].rolling(n).min().shift(1))


def _sem_sinal_no_aquecimento(entrada, saida, velas_de_aquecimento):
    """As primeiras velas servem só para os indicadores 'esquentarem': nada de sinal ali."""
    entrada, saida = entrada.copy(), saida.copy()
    entrada.iloc[:velas_de_aquecimento] = False
    saida.iloc[:velas_de_aquecimento] = False
    return entrada, saida


# ---------------------------------------------------------------- estratégias

def cruzamento_medias(velas, media_rapida=20, media_lenta=50, filtro_tendencia=0, cache=None, **_):
    """Compra quando a média rápida cruza para cima da lenta; vende quando cruza para baixo.
    Com filtro_tendencia (ex.: 200), só compra se o preço estiver acima dessa média longa."""
    media_rapida, media_lenta = int(media_rapida), int(media_lenta)
    filtro = int(filtro_tendencia or 0)
    if not 1 <= media_rapida < media_lenta:
        raise SystemExit("No config.py, a media_rapida precisa ser menor que a media_lenta (ex.: 20 e 50).")

    rapida = ema(velas, media_rapida, cache)
    lenta = ema(velas, media_lenta, cache)
    acima = rapida > lenta
    antes = acima.shift(1, fill_value=False)
    entrada = acima & ~antes   # acabou de cruzar para cima
    saida = ~acima & antes     # acabou de cruzar para baixo
    indicadores = {
        f"Média rápida ({media_rapida})": rapida,
        f"Média lenta ({media_lenta})": lenta,
    }
    aquecimento = 2 * media_lenta
    if filtro:
        tendencia = ema(velas, filtro, cache)
        entrada = entrada & (velas["close"] > tendencia)
        indicadores[f"Filtro de tendência ({filtro})"] = tendencia
        aquecimento = max(aquecimento, filtro)
    return (*_sem_sinal_no_aquecimento(entrada, saida, aquecimento), indicadores)


def rompimento(velas, maxima_de=20, minima_de=10, cache=None, **_):
    """Compra quando o preço fecha acima da máxima das últimas N velas (rompeu para cima);
    vende quando fecha abaixo da mínima das últimas M velas."""
    n_entrada, n_saida = int(maxima_de), int(minima_de)
    if n_entrada < 2 or n_saida < 2:
        raise SystemExit("No rompimento, maxima_de e minima_de precisam ser de 2 velas ou mais.")
    teto = maxima_anterior(velas, n_entrada, cache)
    piso = minima_anterior(velas, n_saida, cache)
    entrada = velas["close"] > teto
    saida = velas["close"] < piso
    indicadores = {f"Máxima de {n_entrada} velas": teto, f"Mínima de {n_saida} velas": piso}
    return (*_sem_sinal_no_aquecimento(entrada, saida, max(n_entrada, n_saida) + 1), indicadores)


def rsi_reversao(velas, periodo=14, compra_abaixo=30, vende_acima=60, cache=None, **_):
    """Compra quando o RSI cai abaixo de X (preço 'esticado' para baixo); vende quando volta acima de Y.
    O RSI vai de 0 a 100, não é preço, então não entra no gráfico de preço."""
    periodo = int(periodo)
    if not 0 < compra_abaixo < vende_acima < 100:
        raise SystemExit("No RSI, compra_abaixo precisa ser menor que vende_acima (ex.: 30 e 60).")
    indice = rsi(velas, periodo, cache)
    entrada = indice < compra_abaixo
    saida = indice > vende_acima
    return (*_sem_sinal_no_aquecimento(entrada, saida, 3 * periodo), {})


ESTRATEGIAS = {
    "cruzamento_medias": cruzamento_medias,
    "rompimento": rompimento,
    "rsi_reversao": rsi_reversao,
}

DESCRICOES = {
    "cruzamento_medias": "Cruzamento de médias móveis",
    "rompimento": "Rompimento de máximas e mínimas",
    "rsi_reversao": "Reversão pelo RSI",
}


def valida(familia, params):
    """Combinações que não fazem sentido ficam de fora da mineração."""
    if familia == "cruzamento_medias":
        return params["media_rapida"] < params["media_lenta"]
    if familia == "rsi_reversao":
        return params["compra_abaixo"] < params["vende_acima"]
    return True


def resumo_parametros(nome, params):
    """Os parâmetros em português, para o cabeçalho do relatório da etapa 1."""
    if nome == "cruzamento_medias":
        texto = f"médias de {params.get('media_rapida')} e {params.get('media_lenta')} velas"
        if params.get("filtro_tendencia"):
            texto += f", filtro de tendência de {params['filtro_tendencia']} velas"
        return texto
    if nome == "rompimento":
        return f"máxima de {params.get('maxima_de')} e mínima de {params.get('minima_de')} velas"
    if nome == "rsi_reversao":
        return (f"RSI de {params.get('periodo')} velas, compra abaixo de {params.get('compra_abaixo')} "
                f"e vende acima de {params.get('vende_acima')}")
    return ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in params.items())


def descrever(familia, params):
    """Nome curto de uma combinação, ex.: 'Médias 20/50 + filtro 200 · stop 8%'."""
    if familia == "cruzamento_medias":
        texto = f"Médias {params['media_rapida']}/{params['media_lenta']}"
        if params.get("filtro_tendencia"):
            texto += f" + filtro {params['filtro_tendencia']}"
    elif familia == "rompimento":
        texto = f"Rompimento {params['maxima_de']}/{params['minima_de']}"
    elif familia == "rsi_reversao":
        texto = f"RSI {params['periodo']}: compra < {params['compra_abaixo']}, vende > {params['vende_acima']}"
    else:
        texto = f"{familia} " + ", ".join(f"{k}={v}" for k, v in params.items() if k != "stop_loss")
    stop = params.get("stop_loss", 0) or 0
    return texto + (f" · stop {pct(stop, 0, sinal=False)}" if stop else " · sem stop")
