"""
data_download(): baixa o histórico de preços (velas OHLCV) de uma corretora.

- Usa só dados públicos: não precisa de conta nem de chave de API.
- Guarda tudo em CSV na pasta dados/. Nas próximas vezes, baixa só o que falta.
- Só guarda velas já fechadas (a vela que ainda está se formando fica de fora).
"""

import os
import time

import pandas as pd

from .formato import data_hora_pc

PASTA_DADOS = "dados"
COLUNAS = ["timestamp", "open", "high", "low", "close", "volume"]

# Lê os números do CSV exatamente como foram salvos. Do pandas 3.1 em diante isso já é o padrão.
_VERSAO_PANDAS = tuple(int(p) for p in pd.__version__.split(".")[:2] if p.isdigit())
_LEITURA_EXATA = {"float_precision": "round_trip"} if _VERSAO_PANDAS < (3, 1) else {}


def nome_arquivo(corretora, par, timeframe, data_inicial):
    """Ex.: binance_BTCUSDT_4h_desde_2023-01-01.csv"""
    return f"{corretora}_{par.replace('/', '')}_{timeframe}_desde_{data_inicial}.csv"


def criar_corretora(nome):
    """Cria a conexão pública com a corretora (só o mercado à vista, 'spot')."""
    import ccxt

    classe = getattr(ccxt, nome, None)
    if classe is None:
        raise ValueError(f"'{nome}' não é uma corretora conhecida pelo ccxt")
    ex = classe({"enableRateLimit": True})
    opcao = ex.options.get("fetchMarkets")
    if isinstance(opcao, dict) and "types" in opcao:
        opcao["types"] = ["spot"]  # carrega só o mercado à vista: mais rápido
    return ex


def conectar(corretoras, pares, timeframes, criar=criar_corretora):
    """Tenta cada corretora, em ordem. Devolve (corretora, pares que existem nela).
    `timeframes` pode ser um tamanho de vela ("4h") ou uma lista deles (["4h", "1d"])."""
    if isinstance(timeframes, str):
        timeframes = [timeframes]
    for nome in corretoras:
        try:
            ex = criar(nome)
            ex.load_markets()
        except Exception as erro:
            print(f"  - {nome}: não respondeu ({type(erro).__name__}). Tentando a próxima...")
            continue
        sem_vela = [tf for tf in timeframes if tf not in ex.timeframes]
        if sem_vela:
            print(f"  - {nome}: não tem velas de {', '.join(sem_vela)}. Tentando a próxima...")
            continue
        disponiveis = [p for p in pares if p in ex.markets]
        if not disponiveis:
            print(f"  - {nome}: nenhum dos pares existe lá. Tentando a próxima...")
            continue
        for p in pares:
            if p not in disponiveis:
                print(f"  - {nome}: o par {p} não existe lá, vou pular esse.")
        print(f"  Conectado na {nome} (dados públicos).")
        return ex, disponiveis
    raise SystemExit(
        "\nNenhuma corretora respondeu. Confira a internet e rode de novo.\n"
        "Se você já baixou os dados antes, dá para rodar sem internet com a opção --offline\n"
        "(no Windows:  rodar_windows.bat --offline)"
    )


def _limite_por_pedido(ex):
    """Quantas velas a corretora entrega por pedido (Binance 1000, OKX 300...)."""
    try:
        limite = int(ex.features["spot"]["fetchOHLCV"]["limit"])
        if limite > 0:
            return limite
    except Exception:
        pass
    return 500


def _pedir(ex, par, timeframe, desde, limite, passo, tentativas=4):
    """Pede uma janela de velas [desde, desde + limite velas). Tenta de novo se a rede falhar."""
    import ccxt

    params = {"until": desde + limite * passo - 1}
    for tentativa in range(1, tentativas + 1):
        try:
            return ex.fetch_ohlcv(par, timeframe, since=desde, limit=limite, params=params)
        except ccxt.NetworkError as erro:
            if tentativa == tentativas:
                raise
            espera = 3 * tentativa
            print(f"\n    conexão falhou ({type(erro).__name__}); tentando de novo em {espera}s...")
            time.sleep(espera)


def ler_csv(caminho):
    df = pd.read_csv(caminho, **_LEITURA_EXATA)
    faltando = [c for c in COLUNAS if c not in df.columns]
    if faltando:
        raise ValueError(f"{caminho}: faltam as colunas {faltando}")
    return df[COLUNAS]


def preparar(df):
    """Tipos certos, em ordem, sem repetidas; e uma coluna 'data' (horário UTC)."""
    df = df[COLUNAS].copy()
    for col in COLUNAS:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.dropna()
    df["timestamp"] = df["timestamp"].astype("int64")
    df = df.drop_duplicates("timestamp", keep="last").sort_values("timestamp").reset_index(drop=True)
    df["data"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return df


def velas_faltando(df, passo):
    """Quantas velas faltam no meio do histórico (corretora fora do ar, etc.)."""
    if len(df) < 2:
        return 0
    saltos = df["timestamp"].diff().iloc[1:]
    return int(((saltos // passo) - 1).clip(lower=0).sum())


def contagem(n, singular, plural):
    """1 vela nova, 2 velas novas, 1.234 velas novas."""
    return f"{n:,}".replace(",", ".") + " " + (singular if n == 1 else plural)


def data_download(ex, par, timeframe, data_inicial, pasta=PASTA_DADOS, mostrar=True):
    """Baixa (ou completa) o histórico de um par e devolve as velas numa tabela."""
    os.makedirs(pasta, exist_ok=True)
    caminho = os.path.join(pasta, nome_arquivo(ex.id, par, timeframe, data_inicial))
    passo = int(ex.parse_timeframe(timeframe) * 1000)  # duração de uma vela, em ms
    inicio = ex.parse8601(f"{data_inicial}T00:00:00Z")
    if inicio is None:
        raise SystemExit(f"DATA_INICIAL inválida: {data_inicial!r}. Use ano-mês-dia, ex.: 2023-01-01")

    antigo = ler_csv(caminho) if os.path.exists(caminho) else None
    if antigo is not None and len(antigo):
        desde = int(antigo["timestamp"].max()) + passo  # continua de onde parou
    else:
        desde = inicio

    limite = _limite_por_pedido(ex)
    janela = limite * passo
    agora = ex.milliseconds()
    novas = []
    while desde + passo <= agora:  # ainda existe vela fechada para buscar
        lote = _pedir(ex, par, timeframe, desde, limite, passo) or []
        fim = desde + janela
        novas.extend(v for v in lote if desde <= v[0] < fim and v[0] + passo <= agora)
        desde = fim
        if mostrar and novas:
            ultima = (pd.to_datetime(novas[-1][0], unit="ms", utc=True).strftime("%d/%m/%Y") if passo >= 86_400_000
                      else data_hora_pc(novas[-1][0]))  # velas do dia: a data da corretora; menores: o relógio do PC
            print(f"\r  {par} {timeframe}: {contagem(len(novas), 'vela nova', 'velas novas')} (até {ultima})",
                  end="", flush=True)
    if mostrar:
        if novas:
            print()
        else:
            print(f"  {par} {timeframe}: já estava atualizado.")

    partes = [p for p in (antigo, pd.DataFrame(novas, columns=COLUNAS) if novas else None) if p is not None]
    df = preparar(pd.concat(partes, ignore_index=True) if partes else pd.DataFrame(columns=COLUNAS))
    df[COLUNAS].to_csv(caminho, index=False)

    buracos = velas_faltando(df, passo)
    if mostrar and buracos:
        print(f"    (aviso: {contagem(buracos, 'vela faltando', 'velas faltando')} no meio do histórico; "
              "normal se a corretora parou)")
    return df


def ler_salvo(corretoras, par, timeframe, data_inicial, pasta=PASTA_DADOS):
    """Modo offline: usa o CSV já baixado (da primeira corretora que tiver)."""
    for nome in corretoras:
        caminho = os.path.join(pasta, nome_arquivo(nome, par, timeframe, data_inicial))
        if os.path.exists(caminho):
            return nome, preparar(ler_csv(caminho))
    return None, None
