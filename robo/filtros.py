"""
Filtros de contexto (etapa 4b): freios que podem cancelar uma compra, mas nunca criar uma.

Cada filtro olha um dado de fora do gráfico da moeda (sentimento, bolsa americana, bitcoin) e diz,
dia a dia, se o robô PODE comprar. A venda continua igual. Os filtros são testados na carteira da
etapa 4, no treino e no período guardado, e comparados com filtros de mentira: o mesmo filtro
deslocado no tempo dentro do período guardado. Ele bloqueia a mesma quantidade de dias, só que nos
dias errados. Se o filtro de verdade não ganhar dos de mentira, o que ele fez foi sorte de calendário.
"""

import json
import zlib

import numpy as np
import pandas as pd

from . import backtest as bt
from . import carteira, funil
from .contexto import em_ms
from .estrategias import ESTRATEGIAS
from .mineracao import nota, periodo_de_treino

UM_DIA = pd.Timedelta(days=1)

CRITERIOS = [
    ("ajuda_no_treino", "Melhora a carteira no treino"),
    ("ajuda_no_guardado", "Melhora a carteira no período guardado"),
    ("melhor_que_acaso", "Ganha dos filtros de mentira"),
]
FALHAS = {
    "ajuda_no_treino": "não melhorou no treino",
    "ajuda_no_guardado": "não melhorou no guardado",
    "melhor_que_acaso": "não ganhou dos filtros de mentira",
}


def definicoes(cfg):
    """Os 4 filtros, com os números do config.py."""
    g = getattr(cfg, "GANANCIA_EXTREMA", 75)
    m = getattr(cfg, "MEDO_EXTREMO", 25)
    d = getattr(cfg, "MEDIA_DA_TENDENCIA", 200)
    return [
        {"id": "ganancia", "serie": "medo_ganancia", "nome": "Não compra com ganância extrema", "acima_de": g,
         "regra": f"Se o índice de Medo e Ganância passou de {g}, o robô não abre compra."},
        {"id": "medo", "serie": "medo_ganancia", "nome": "Não compra com medo extremo", "abaixo_de": m,
         "regra": f"Se o índice de Medo e Ganância ficou abaixo de {m}, o robô não abre compra."},
        {"id": "btc", "serie": "btc", "nome": "Só compra com o bitcoin em alta", "media": d,
         "regra": f"O robô só abre compra se o bitcoin fechou o dia acima da média dos últimos {d} dias."},
        {"id": "nasdaq", "serie": "nasdaq", "nome": "Só compra com a Nasdaq em alta", "media": d,
         "regra": f"O robô só abre compra se a Nasdaq fechou acima da média dos últimos {d} pregões."},
    ]


def motivos(r):
    return [FALHAS[chave] for chave, _ in CRITERIOS if r["checks"].get(chave) is False]


# ---------------------------------------------------------------- do dado de fora à permissão de compra

def permissao_diaria(filtro, serie):
    """Para cada dia de dado, se o filtro deixa comprar.

    Devolve uma tabela com 'disponivel' (desde quando o valor pode ser usado: o dia seguinte, 00:00 UTC),
    'permite', 'ativo' (False enquanto a média ainda não tem dias suficientes; aí o filtro não bloqueia),
    'valor' e 'referencia' (o limite ou a média, para o gráfico).
    """
    valor = serie["valor"].astype(float).reset_index(drop=True)
    if "acima_de" in filtro:
        referencia = pd.Series(float(filtro["acima_de"]), index=valor.index)
        ativo = pd.Series(True, index=valor.index)
        bloqueia = valor > referencia
    elif "abaixo_de" in filtro:
        referencia = pd.Series(float(filtro["abaixo_de"]), index=valor.index)
        ativo = pd.Series(True, index=valor.index)
        bloqueia = valor < referencia
    else:
        dias = int(filtro["media"])
        referencia = valor.rolling(dias, min_periods=dias).mean()
        ativo = referencia.notna()
        bloqueia = ativo & (valor <= referencia)
    return pd.DataFrame({"data": serie["data"].reset_index(drop=True),
                         "disponivel": serie["data"].reset_index(drop=True) + UM_DIA,
                         "permite": ~bloqueia.to_numpy(dtype=bool), "ativo": ativo.to_numpy(dtype=bool),
                         "valor": valor, "referencia": referencia})


def permite_nas_velas(timestamps, passo, disponivel_ms, permite):
    """Para cada vela, se o filtro deixava comprar na hora da decisão (o fechamento da vela).

    Usa o último valor já disponível naquela hora. Antes do primeiro valor, o filtro não bloqueia.
    """
    decisao = np.asarray(timestamps, dtype=np.int64) + int(passo)
    i = np.searchsorted(np.asarray(disponivel_ms, dtype=np.int64), decisao, side="right") - 1
    saida = np.ones(len(decisao), dtype=bool)
    tem = i >= 0
    saida[tem] = np.asarray(permite, dtype=bool)[i[tem]]
    return saida


# ---------------------------------------------------------------- backtests com e sem filtro

def preparar_fatia(velas, cand, inicio, fim_do_treino):
    """Calcula uma vez os sinais da regra: no histórico todo (para o guardado, como a etapa 3)
    e só com as velas do treino (para o treino, como a etapa 2)."""
    params = cand["parametros"]
    sinais = {k: v for k, v in params.items() if k != "stop_loss"}
    entrada, saida, _ = ESTRATEGIAS[cand["familia"]](velas, **sinais)
    dentro = (velas["data"] >= inicio).to_numpy()
    if dentro.sum() < 2:
        raise ValueError("o período guardado não tem velas suficientes")
    treino = periodo_de_treino(velas, fim_do_treino)
    if len(treino) < 2:
        raise ValueError("o treino não tem velas suficientes")
    entrada_t, saida_t, _ = ESTRATEGIAS[cand["familia"]](treino, **sinais)
    return {"cand": cand, "velas": velas, "passo": funil._passo(velas), "stop": params.get("stop_loss", 0) or 0,
            "dentro": dentro, "guardado": velas[dentro].reset_index(drop=True),
            "entrada": np.asarray(entrada, dtype=bool), "saida": np.asarray(saida, dtype=bool),
            "treino": treino, "entrada_treino": np.asarray(entrada_t, dtype=bool),
            "saida_treino": np.asarray(saida_t, dtype=bool)}


def rodar(fatia, periodo, capital, taxa, slippage, permite=None, completo=True):
    """Backtest de uma fatia no 'treino' ou no 'guardado'. `permite` vem alinhado às velas completas.
    Com completo=False, pula as métricas detalhadas (para os filtros de mentira, que são muitos)."""
    if periodo == "guardado":
        entrada = fatia["entrada"] if permite is None else fatia["entrada"] & permite
        entrada, saida, velas = entrada[fatia["dentro"]], fatia["saida"][fatia["dentro"]], fatia["guardado"]
    else:
        n = len(fatia["treino"])  # o treino é o começo das velas, então basta cortar a máscara
        entrada = fatia["entrada_treino"] if permite is None else fatia["entrada_treino"] & permite[:n]
        saida, velas = fatia["saida_treino"], fatia["treino"]
    res = bt.backtest(velas, entrada, saida, capital, taxa, slippage, fatia["stop"])
    if completo:
        m = bt.metricas(res)
    else:
        m = {"final": float(res.patrimonio[-1]), "operacoes": len(res.operacoes), "taxas": float(res.taxas_total)}
    return {"res": res, "m": m, "cand": fatia["cand"], "sinais": int(entrada.sum())}


def nota_rapida(resultados, capital):
    """Só a nota da carteira (resultado por ano ÷ queda máxima), sem montar o resto."""
    n = len(resultados)
    tempos = np.unique(np.concatenate([np.asarray(r["res"].timestamps, dtype=np.int64) for r in resultados]))
    pat = np.zeros(len(tempos))
    for r in resultados:
        pat += carteira.no_mesmo_tempo(r["res"].timestamps, r["res"].patrimonio / n, tempos, capital / n)
    dias = (int(tempos[-1]) - int(tempos[0])) / 86_400_000
    return nota(bt._por_ano(dias, pat[-1], capital), float(bt.queda_do_topo(pat).min()))


def deslocados(disponivel_ms, permite, inicio_ms, fim_ms, quantos, semente, margem=30):
    """Filtros de mentira: a mesma sequência de dias liberados e bloqueados dentro do período guardado,
    girada no tempo (o que sai pelo fim volta pelo começo). Bloqueia a mesma quantidade de dias."""
    disponivel_ms = np.asarray(disponivel_ms, dtype=np.int64)
    permite = np.asarray(permite, dtype=bool)
    idx = np.flatnonzero((disponivel_ms >= inicio_ms) & (disponivel_ms <= fim_ms))
    n = len(idx)
    if n < 2 * margem + 10:
        return []
    rng = np.random.default_rng(semente)
    passos = rng.choice(np.arange(margem, n - margem), size=min(quantos, n - 2 * margem), replace=False)
    saida = []
    for k in passos:
        p = permite.copy()
        p[idx] = np.roll(permite[idx], int(k))
        saida.append(p)
    return saida


def _melhor(com, sem):
    """Melhorou com as mesmas 2 casas que o relatório mostra (0,41 → 0,41 não conta como melhora)."""
    return bool(com is not None and sem is not None and round(com, 2) > round(sem, 2))


def testar_filtro(filtro, permissao, fatias, capital, taxa, slippage, base, inicio_ms, fim_ms, quantos, limite_acaso):
    """Testa um filtro na carteira toda. `base` = a carteira sem filtro, no treino e no guardado."""
    disp = em_ms(permissao["disponivel"])
    perm = permissao["permite"].to_numpy(dtype=bool)
    mascaras = [permite_nas_velas(f["velas"]["timestamp"].to_numpy(), f["passo"], disp, perm) for f in fatias]
    treino = [rodar(f, "treino", capital, taxa, slippage, p) for f, p in zip(fatias, mascaras)]
    guardado = [rodar(f, "guardado", capital, taxa, slippage, p) for f, p in zip(fatias, mascaras)]
    cart_treino = carteira.montar_carteira(treino, capital)
    cart_guardado = carteira.montar_carteira(guardado, capital)
    nota_treino, nota_guardado = cart_treino["resumo"]["nota"], cart_guardado["resumo"]["nota"]

    semente = zlib.crc32(f"{filtro['id']}|{inicio_ms}".encode("utf-8"))
    notas_mentira = []
    for p in deslocados(disp, perm, inicio_ms, fim_ms, quantos, semente):
        resultados = [rodar(f, "guardado", capital, taxa, slippage,
                            permite_nas_velas(f["velas"]["timestamp"].to_numpy(), f["passo"], disp, p), completo=False)
                      for f in fatias]
        notas_mentira.append(nota_rapida(resultados, capital))
    validas = np.array([x for x in notas_mentira if x is not None], dtype=float)
    acaso = funil.percentil(nota_guardado, validas) if nota_guardado is not None and len(validas) else None

    janela = (disp >= inicio_ms) & (disp <= fim_ms)
    dias_bloqueados = float((~perm[janela]).mean()) if janela.any() else None
    cancelados_guardado = sum(int((f["entrada"][f["dentro"]] & ~p[f["dentro"]]).sum()) for f, p in zip(fatias, mascaras))
    cancelados_treino = sum(int((f["entrada_treino"] & ~p[:len(f["treino"])]).sum()) for f, p in zip(fatias, mascaras))
    checks = {
        "ajuda_no_treino": _melhor(nota_treino, base["treino"]["resumo"]["nota"]),
        "ajuda_no_guardado": _melhor(nota_guardado, base["guardado"]["resumo"]["nota"]),
        "melhor_que_acaso": bool(acaso is not None and acaso >= limite_acaso),
    }
    return {
        "filtro": filtro, "permissao": permissao, "treino": cart_treino, "guardado": cart_guardado,
        "por_fatia_treino": treino, "por_fatia_guardado": guardado,
        "acaso": acaso, "mentiras": validas, "dias_bloqueados": dias_bloqueados,
        "sinais_cancelados": {"treino": cancelados_treino, "guardado": cancelados_guardado},
        "checks": checks, "passou": bool(all(checks.values())),
    }


def escolher(testados):
    """Entre os filtros que passaram, o de melhor nota no período guardado (ou None)."""
    aprovados = [t for t in testados if t["passou"]]
    if not aprovados:
        return None
    return max(aprovados, key=lambda t: t["guardado"]["resumo"]["nota"])


# ---------------------------------------------------------------- arquivo para a etapa 5

def _numero(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def _resumo(r):
    return {k: _numero(r[k]) for k in ("retorno", "retorno_ano", "queda_maxima", "nota", "pior_mes", "investido_medio")}


def salvar(caminho, meta, base, testados, escolhido, fatias):
    dados = {
        "meta": meta,
        "sem_filtro": {"treino": _resumo(base["treino"]["resumo"]), "guardado": _resumo(base["guardado"]["resumo"])},
        "filtros": [{
            **{k: v for k, v in t["filtro"].items()},
            "treino": _resumo(t["treino"]["resumo"]), "guardado": _resumo(t["guardado"]["resumo"]),
            "acaso": _numero(t["acaso"]), "dias_bloqueados": _numero(t["dias_bloqueados"]),
            "sinais_cancelados": t["sinais_cancelados"], "checks": t["checks"], "passou": t["passou"],
        } for t in testados],
        "escolhido": escolhido["filtro"]["id"] if escolhido else None,
        "fatias": fatias,
    }
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return caminho
