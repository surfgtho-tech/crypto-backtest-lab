"""
Dados de contexto para os filtros da etapa 4b: sentimento, bolsa americana e bitcoin.

- Medo e Ganância (alternative.me): um número de 0 a 100 por dia, desde 2018. Grátis, sem chave.
- Nasdaq Composite (FRED, do Federal Reserve de St. Louis): o fechamento de cada pregão. Grátis, sem chave.
- Bitcoin diário: vem da mesma corretora das outras etapas (a etapa 4b baixa junto com os preços).

Regra de ouro: um valor do dia D só pode ser usado a partir de 00:00 UTC do dia D+1. Assim o robô
nunca decide com uma informação que, naquela hora, ainda não existia.
"""

import io
import json
import os
import time
import urllib.request

import numpy as np
import pandas as pd

from .dados import _LEITURA_EXATA

URL_MEDO_GANANCIA = "https://api.alternative.me/fng/?limit=0&format=json"
URL_FRED = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={serie}"
AGENTE = "crypto-backtest-lab/1.0 (+https://github.com/surfgtho-tech/crypto-backtest-lab)"

# nome da série -> (de onde vem, arquivo na pasta dados/, nome bonito)
FONTES = {
    "medo_ganancia": ("alternative.me", "contexto_medo_ganancia.csv", "Medo e Ganância"),
    "nasdaq": ("FRED · NASDAQCOM", "contexto_nasdaq.csv", "Nasdaq"),
    "vix": ("FRED · VIXCLS", "contexto_vix.csv", "VIX"),
    "dolar": ("FRED · DTWEXBGS", "contexto_dolar.csv", "Dólar"),
    "funding": ("contratos perpétuos de BTC", "contexto_funding_btc.csv", "Funding do bitcoin"),
}
SERIES_DO_FRED = {"nasdaq": "NASDAQCOM", "vix": "VIXCLS", "dolar": "DTWEXBGS"}
CORRETORAS_DE_FUNDING = ["binanceusdm", "bybit", "okx"]
SIMBOLO_DO_FUNDING = "BTC/USDT:USDT"
EPOCA = pd.Timestamp("1970-01-01", tz="UTC")


def baixar_texto(url, tentativas=3, espera=2.0, timeout=30):
    """Baixa uma página como texto, tentando de novo se a internet falhar."""
    erro = None
    for k in range(tentativas):
        try:
            pedido = urllib.request.Request(url, headers={"User-Agent": AGENTE})
            with urllib.request.urlopen(pedido, timeout=timeout) as resposta:
                return resposta.read().decode("utf-8")
        except Exception as e:  # sem internet, site fora do ar, tempo esgotado...
            erro = e
            if k < tentativas - 1:
                time.sleep(espera * (k + 1))
    raise ConnectionError(f"{type(erro).__name__}: {erro}")


def _arrumar(df):
    return df.drop_duplicates("data", keep="last").sort_values("data").reset_index(drop=True)


def ler_medo_ganancia(texto):
    """JSON da alternative.me → tabela com 'data' (o dia, em UTC) e 'valor' (0 a 100)."""
    dados = json.loads(texto)
    erro = (dados.get("metadata") or {}).get("error")
    if erro:
        raise ValueError(f"a alternative.me respondeu com erro: {erro}")
    linhas = [(pd.Timestamp(int(item["timestamp"]), unit="s", tz="UTC").normalize(), float(item["value"]))
              for item in dados.get("data") or []]
    if not linhas:
        raise ValueError("a alternative.me não mandou nenhum dia")
    return _arrumar(pd.DataFrame(linhas, columns=["data", "valor"]))


def ler_fred(texto, serie):
    """CSV do FRED → tabela com 'data' e 'valor'. Dias sem pregão vêm com '.', e ficam de fora."""
    df = pd.read_csv(io.StringIO(texto), na_values=".")
    coluna_data = next((c for c in ("observation_date", "DATE", "date") if c in df.columns), df.columns[0])
    if serie not in df.columns:
        raise ValueError(f"o FRED não mandou a série {serie}")
    tabela = pd.DataFrame({"data": pd.to_datetime(df[coluna_data], utc=True).dt.normalize(),
                           "valor": pd.to_numeric(df[serie], errors="coerce")})
    tabela = tabela.dropna()
    if tabela.empty:
        raise ValueError(f"a série {serie} do FRED veio vazia")
    return _arrumar(tabela)


def diario_das_velas(velas):
    """Velas diárias da corretora → tabela 'data' (o dia da vela) e 'valor' (o fechamento do dia)."""
    return _arrumar(pd.DataFrame({"data": velas["data"].dt.normalize(), "valor": velas["close"].astype(float)}))


def salvar(df, caminho):
    os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
    df.assign(data=df["data"].dt.strftime("%Y-%m-%d")).to_csv(caminho, index=False)


def ler(caminho):
    df = pd.read_csv(caminho, **_LEITURA_EXATA)
    return _arrumar(pd.DataFrame({"data": pd.to_datetime(df["data"], utc=True), "valor": df["valor"].astype(float)}))


def _baixar_serie(nome, baixar):
    if nome == "medo_ganancia":
        return ler_medo_ganancia(baixar(URL_MEDO_GANANCIA))
    if nome in SERIES_DO_FRED:
        serie = SERIES_DO_FRED[nome]
        return ler_fred(baixar(URL_FRED.format(serie=serie)), serie)
    raise ValueError(f"série desconhecida: {nome}")


def criar_corretora_de_derivativos(nome):
    """Conexão pública com os contratos perpétuos (só para ler o funding; nada de ordens)."""
    import ccxt

    opcoes = {"enableRateLimit": True}
    if nome != "binanceusdm":
        opcoes["options"] = {"defaultType": "swap"}
    return getattr(ccxt, nome)(opcoes)


def funding_por_dia(eventos):
    """Eventos de funding (a cada 8 horas) → tabela 'data' (o dia, UTC) e 'valor' (a média do dia)."""
    linhas = [(int(e["timestamp"]), float(e["fundingRate"])) for e in eventos
              if e.get("timestamp") is not None and e.get("fundingRate") is not None]
    if not linhas:
        raise ValueError("nenhum funding veio")
    df = pd.DataFrame(linhas, columns=["ts", "valor"]).drop_duplicates("ts")
    df["data"] = pd.to_datetime(df["ts"], unit="ms", utc=True).dt.normalize()
    return _arrumar(df.groupby("data", as_index=False)["valor"].mean())


def baixar_funding(ex, desde_ms, limite=1000, maximo_de_pedidos=400):
    """Todo o histórico de funding do BTC desde `desde_ms`, pedido em lotes."""
    eventos, desde, ultimo = [], int(desde_ms), -1
    agora = ex.milliseconds()
    for _ in range(maximo_de_pedidos):
        lote = ex.fetch_funding_rate_history(SIMBOLO_DO_FUNDING, since=desde, limit=limite) or []
        lote = [e for e in lote if e.get("timestamp") is not None and e["timestamp"] >= desde]
        if not lote:
            break
        eventos.extend(lote)
        maior = max(int(e["timestamp"]) for e in lote)
        if maior <= ultimo or maior >= agora - 8 * 3_600_000:
            break
        ultimo, desde = maior, maior + 1
    return eventos


def obter_funding(pasta, offline=False, criar=None, desde=None):
    """Funding médio de cada dia dos contratos perpétuos de BTC, guardado em dados/.

    Devolve (tabela ou None, frase curta dizendo de onde veio), como obter().
    """
    caminho = os.path.join(pasta, FONTES["funding"][1])
    if offline:
        return (ler(caminho), "dados salvos") if os.path.exists(caminho) else (None, "não achei dados salvos")
    desde_ms = int(pd.Timestamp(desde or "2021-01-01", tz="UTC").value // 1_000_000)
    erros = []
    for nome in CORRETORAS_DE_FUNDING:
        try:
            ex = (criar or criar_corretora_de_derivativos)(nome)
            ex.load_markets()
            df = funding_por_dia(baixar_funding(ex, desde_ms))
            salvar(df, caminho)
            return ler(caminho), f"atualizado ({nome})"
        except Exception as erro:  # corretora fora do ar ou sem o contrato: tenta a próxima
            erros.append(f"{nome}: {type(erro).__name__}")
    if os.path.exists(caminho):
        return ler(caminho), f"não consegui atualizar ({'; '.join(erros)}); usando os dados salvos"
    return None, f"não consegui baixar ({'; '.join(erros)})"


def obter(nome, pasta, offline=False, baixar=None, desde=None):
    """Baixa uma série de contexto e guarda em dados/. Sem internet, usa o que já estiver salvo.

    Devolve (tabela ou None, frase curta dizendo de onde veio).
    """
    caminho = os.path.join(pasta, FONTES[nome][1])
    if offline:
        if not os.path.exists(caminho):
            return None, "não achei dados salvos"
        return ler(caminho), "dados salvos"
    try:
        df = _baixar_serie(nome, baixar or baixar_texto)
        if desde is not None:
            df = df[df["data"] >= pd.Timestamp(desde, tz="UTC")].reset_index(drop=True)
        salvar(df, caminho)
        return ler(caminho), "atualizado"  # relê do arquivo: online e offline dão exatamente o mesmo número
    except (ConnectionError, ValueError) as erro:
        if os.path.exists(caminho):
            return ler(caminho), f"não consegui atualizar ({erro}); usando os dados salvos"
        return None, f"não consegui baixar ({erro})"


def em_ms(datas):
    """Datas (com fuso UTC) → milissegundos desde 1970, no mesmo formato dos horários das velas."""
    return ((pd.Series(datas).reset_index(drop=True) - EPOCA) // pd.Timedelta(milliseconds=1)).to_numpy(dtype=np.int64)
