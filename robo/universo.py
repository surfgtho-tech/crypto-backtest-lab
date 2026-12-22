"""
O universo da etapa 7: o robô estuda as moedas que ele vai poder operar.

São as moedas com mais volume na corretora de operação (a OKX da Europa, licenciada pela MiCA), em
pares com a moeda de cotação de lá (USDC). Ficam de fora as stablecoins e as versões "embrulhadas"
(WBTC, STETH...), que só copiam o preço de outra moeda.

Para estudar, o robô usa o histórico mais longo que existir: os pares em USDT da corretora de pesquisa,
a mesma das etapas anteriores. USDT e USDC valem praticamente 1 dólar, então os preços andam juntos.

Cuidado que o relatório repete: escolher pelas maiores de HOJE favorece o passado (quem morreu no
caminho não aparece). Por isso a comparação justa é com a cesta dessas mesmas moedas, que tem o
mesmo viés.
"""

import json
import os
from datetime import datetime, timezone

FORA_PADRAO = ["USDT", "USDC", "DAI", "FDUSD", "TUSD", "USDE", "PYUSD", "USDD", "EUR", "EURC", "EURT", "EURI",
               "GBP", "WBTC", "WETH", "STETH", "WSTETH", "WBETH", "CBBTC", "XAUT", "PAXG"]


def ranking(ex, cotacao, fora):
    """(moeda, volume das últimas 24 horas na moeda de cotação), da maior para a menor."""
    ex.load_markets()
    tickers = ex.fetch_tickers()
    fora = {f.upper() for f in fora}
    lista = []
    for simbolo, t in tickers.items():
        mercado = (getattr(ex, "markets", None) or {}).get(simbolo) or {}
        base = mercado.get("base") or simbolo.split("/")[0]
        quote = mercado.get("quote") or (simbolo.split("/")[1].split(":")[0] if "/" in simbolo else "")
        if mercado.get("spot") is False or mercado.get("active") is False or ":" in simbolo:
            continue
        if quote != cotacao or base.upper() in fora:
            continue
        volume = t.get("quoteVolume")
        if volume is None and t.get("baseVolume") is not None and t.get("last") is not None:
            volume = t["baseVolume"] * t["last"]
        if volume:
            lista.append((base, float(volume)))
    return sorted(lista, key=lambda x: (-x[1], x[0]))


def escolher(cfg, criar_operacao, criar_pesquisa=None, avisar=print):
    """Ordena as moedas pelo volume na corretora de operação; se ela não responder, usa a de pesquisa.

    Devolve (lista de (moeda, volume), de onde veio o volume).
    """
    try:
        ex = criar_operacao(cfg.CORRETORA_DE_OPERACAO)
        lista = ranking(ex, cfg.MOEDA_DE_COTACAO, cfg.FORA_DO_UNIVERSO)
        if lista:
            return lista, f"{cfg.CORRETORA_DE_OPERACAO} ({cfg.MOEDA_DE_COTACAO})"
        avisar(f"  - {cfg.CORRETORA_DE_OPERACAO}: não achei pares em {cfg.MOEDA_DE_COTACAO}.")
    except Exception as erro:
        avisar(f"  - {cfg.CORRETORA_DE_OPERACAO}: não respondeu ({type(erro).__name__}).")
    for nome in cfg.CORRETORAS:
        try:
            ex = (criar_pesquisa or criar_operacao)(nome)
            lista = ranking(ex, "USDT", cfg.FORA_DO_UNIVERSO)
            if lista:
                avisar(f"  Usei o volume da {nome} em USDT no lugar. Confira depois se as moedas existem na "
                       f"{cfg.CORRETORA_DE_OPERACAO}.")
                return lista, f"{nome} (USDT)"
        except Exception as erro:
            avisar(f"  - {nome}: não respondeu ({type(erro).__name__}).")
    raise SystemExit("Nenhuma corretora respondeu para eu escolher as moedas. Confira a internet e rode de novo "
                     "(ou rode com --offline para usar o universo já salvo).")


def salvar(caminho, moedas, fonte):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    dados = {"escolhido_em": datetime.now(timezone.utc).isoformat(timespec="seconds"), "fonte": fonte,
             "moedas": moedas}
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")


def carregar(caminho):
    if not os.path.exists(caminho):
        return None
    return json.loads(open(caminho, encoding="utf-8").read())
