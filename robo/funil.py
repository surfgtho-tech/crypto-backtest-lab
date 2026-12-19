"""
retest_funnel(): testa as candidatas da etapa 2 no PERÍODO GUARDADO, os dados que elas nunca viram.

Como o teste é feito:
  * Os indicadores usam o histórico inteiro até cada vela (uma média de 200 velas precisa do
    passado para "esquentar"; isso não é ver o futuro, é o que um robô ao vivo também teria).
  * A conta começa ZERADA na primeira vela do período guardado e só opera nele.
  * O buy & hold compra na mesma vela e segura até o fim, com os mesmos custos.
  * Robôs aleatórios: centenas de robôs que fazem o mesmo número de operações, segurando o mesmo
    tempo e com o mesmo stop, mas compram em velas sorteadas. Se a candidata não ganha da maioria
    deles, a "vantagem" dela pode ser só o mercado subindo ou caindo.

Para sobreviver, a candidata precisa passar em todos os critérios do FUNIL (config.py).
"""

import json
import zlib

import numpy as np
import pandas as pd

from . import backtest as bt
from .estrategias import ESTRATEGIAS
from .mineracao import nota

CRITERIOS = [
    ("lucrar", "Lucrou no período guardado"),
    ("ganhar_do_buy_hold", "Nota melhor que a do buy & hold"),
    ("queda_maxima", "Queda máxima aceitável"),
    ("minimo_operacoes", "Operações suficientes"),
    ("melhor_que_acaso", "Melhor que o acaso"),
]

# como dizer, em poucas palavras, por que uma candidata foi reprovada
FALHAS = {
    "lucrar": "não lucrou",
    "ganhar_do_buy_hold": "perdeu para o buy & hold",
    "queda_maxima": "caiu demais",
    "minimo_operacoes": "operou pouco",
    "melhor_que_acaso": "não ganhou do acaso",
}


def motivos(r):
    """Os motivos da reprovação, na ordem do funil (lista vazia = sobreviveu)."""
    return [FALHAS[chave] for chave, _ in CRITERIOS if r["checks"].get(chave) is False]


def carregar_candidatas(caminho):
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return dados["meta"], dados["candidatas"]


def inicio_do_guardado(fim_do_treino):
    """A primeira vela do período guardado: meia-noite (UTC) do dia seguinte ao fim do treino."""
    return pd.Timestamp(fim_do_treino, tz="UTC") + pd.Timedelta(days=1)


def testar_no_guardado(velas, candidata, inicio, capital, taxa, slippage):
    """Devolve (velas do período guardado, sinais de entrada e saída nele, resultado, métricas)."""
    params = candidata["parametros"]
    sinais = {k: v for k, v in params.items() if k != "stop_loss"}
    entrada, saida, _ = ESTRATEGIAS[candidata["familia"]](velas, **sinais)
    dentro = (velas["data"] >= inicio).to_numpy()
    if dentro.sum() < 2:
        raise ValueError("o período guardado não tem velas suficientes")
    guardado = velas[dentro].reset_index(drop=True)
    entrada = np.asarray(entrada, dtype=bool)[dentro]
    saida = np.asarray(saida, dtype=bool)[dentro]
    res = bt.backtest(guardado, entrada, saida, capital, taxa, slippage, params.get("stop_loss", 0) or 0)
    return guardado, entrada, saida, res, bt.metricas(res)


def _passo(velas):
    return int(np.median(np.diff(velas["timestamp"].to_numpy()))) if len(velas) > 1 else 1


def duracao_media_em_velas(res, passo):
    if not res.operacoes:
        return 0.0
    return float(np.mean([(op.saida_ts - op.entrada_ts) / passo for op in res.operacoes]))


def sinais_aleatorios(n_velas, n_operacoes, duracao, rng):
    """Sorteia n operações que não se sobrepõem, cada uma segurando `duracao` velas.

    Truque das "estrelas e barras": sorteia n posições numa linha mais curta e espaça cada uma
    por duracao + 1 velas; assim nunca há duas operações ao mesmo tempo.
    """
    folga = n_velas - 2 - n_operacoes * (duracao + 1)
    if n_operacoes < 1 or duracao < 1 or folga < 0:
        return None
    bases = np.sort(rng.integers(0, folga + 1, size=n_operacoes))
    inicios = bases + np.arange(n_operacoes) * (duracao + 1)
    entrada = np.zeros(n_velas, dtype=bool)
    saida = np.zeros(n_velas, dtype=bool)
    entrada[inicios] = True
    saida[inicios + duracao] = True
    return entrada, saida


def robos_aleatorios(guardado, res, stop, capital, taxa, slippage, quantos, semente):
    """Retornos de `quantos` robôs aleatórios comparáveis à candidata (mesmo nº de operações,
    mesma duração média, mesmo stop). Devolve um array vazio se não der para comparar."""
    n_operacoes = len(res.operacoes)
    if n_operacoes < 1 or quantos < 1:
        return np.array([])
    duracao = max(1, int(round(duracao_media_em_velas(res, _passo(guardado)))))
    duracao = min(duracao, (len(guardado) - 2) // n_operacoes - 1)
    rng = np.random.default_rng(semente)
    retornos = []
    for _ in range(quantos):
        sinais = sinais_aleatorios(len(guardado), n_operacoes, duracao, rng)
        if sinais is None:
            return np.array([])
        r = bt.backtest(guardado, sinais[0], sinais[1], capital, taxa, slippage, stop)
        retornos.append(r.patrimonio[-1] / capital - 1)
    return np.array(retornos)


def percentil(valor, amostra):
    """Que fração da amostra ficou abaixo de `valor` (empates contam metade)."""
    if len(amostra) == 0:
        return None
    return float((np.sum(amostra < valor) + 0.5 * np.sum(amostra == valor)) / len(amostra))


def semente_de(candidata):
    """Semente fixa por candidata: rodar de novo sorteia os mesmos robôs."""
    chave = json.dumps([candidata["par"], candidata["timeframe"], candidata["familia"], candidata["parametros"]],
                       sort_keys=True)
    return zlib.crc32(chave.encode("utf-8"))


def avaliar(m, nota_oos, nota_bh_oos, pct_acaso, regras):
    """Confere cada critério do funil. Devolve {criterio: True/False} só dos critérios ligados."""
    checks = {}
    if regras.get("lucrar"):
        checks["lucrar"] = m["retorno"] > 0
    if regras.get("ganhar_do_buy_hold"):
        checks["ganhar_do_buy_hold"] = nota_oos is not None and nota_bh_oos is not None and nota_oos > nota_bh_oos
    if regras.get("queda_maxima"):
        checks["queda_maxima"] = m["queda_maxima"] >= -abs(regras["queda_maxima"])
    if regras.get("minimo_operacoes"):
        checks["minimo_operacoes"] = m["operacoes"] >= regras["minimo_operacoes"]
    if regras.get("melhor_que_acaso"):
        checks["melhor_que_acaso"] = pct_acaso is not None and pct_acaso >= regras["melhor_que_acaso"]
    return checks


def retestar(candidata, velas, inicio, capital, taxa, slippage, regras, quantos_robos):
    """Faz o teste completo de uma candidata no período guardado."""
    guardado, entrada, saida, res, m = testar_no_guardado(velas, candidata, inicio, capital, taxa, slippage)
    stop = candidata["parametros"].get("stop_loss", 0) or 0
    aleatorios = robos_aleatorios(guardado, res, stop, capital, taxa, slippage, quantos_robos, semente_de(candidata))
    pct_acaso = percentil(m["retorno"], aleatorios)
    nota_oos = nota(m["retorno_ano"], m["queda_maxima"])
    nota_bh_oos = nota(m["retorno_ano_bh"], m["queda_maxima_bh"])
    nota_treino = candidata["treino"]["nota"]
    checks = avaliar(m, nota_oos, nota_bh_oos, pct_acaso, regras)
    return {
        "candidata": candidata,
        "velas": guardado,
        "res": res,
        "m": m,
        "nota": nota_oos,
        "nota_bh": nota_bh_oos,
        "nota_treino": nota_treino,
        "nota_mantida": nota_oos / nota_treino if nota_oos is not None and nota_treino and nota_treino > 0 else None,
        "aleatorios": aleatorios,
        "acaso": pct_acaso,
        "checks": checks,
        "sobreviveu": bool(checks) and all(checks.values()),
    }


def contagem_do_funil(resultados):
    """Quantas candidatas continuam depois de cada critério, aplicados em ordem."""
    etapas = [("Candidatas da etapa 2", len(resultados))]
    vivas = list(resultados)
    for chave, nome in CRITERIOS:
        if not any(chave in r["checks"] for r in resultados):
            continue
        vivas = [r for r in vivas if r["checks"].get(chave, True)]
        etapas.append((nome, len(vivas)))
    return etapas


def _numero(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def salvar_sobreviventes(resultados, caminho, meta):
    """Grava as sobreviventes num JSON que a etapa 4 (carteira) vai ler."""
    itens = []
    for r in resultados:
        if not r["sobreviveu"]:
            continue
        c, m = r["candidata"], r["m"]
        itens.append({
            "par": c["par"], "timeframe": c["timeframe"], "familia": c["familia"],
            "parametros": c["parametros"], "descricao": c["descricao"],
            "treino": c["treino"],
            "guardado": {
                "retorno": _numero(m["retorno"]), "retorno_bh": _numero(m["retorno_bh"]),
                "queda_maxima": _numero(m["queda_maxima"]), "operacoes": int(m["operacoes"]),
                "nota": _numero(r["nota"]), "nota_bh": _numero(r["nota_bh"]), "acaso": _numero(r["acaso"]),
            },
        })
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps({"meta": meta, "sobreviventes": itens}, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    return caminho
