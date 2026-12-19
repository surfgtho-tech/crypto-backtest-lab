"""
mine_strategies(): testa automaticamente muitas combinações de estratégia.

Regra de ouro: tudo aqui usa só o PERÍODO DE TREINO (até FIM_DO_TREINO).
O que vem depois fica guardado, sem ninguém olhar, para a etapa 3 conferir
se as melhores combinações eram boas de verdade ou só tiveram sorte.

Como as combinações são comparadas:
  nota          = retorno por ano ÷ queda máxima (nota 1 = rende por ano o tanto que chegou a cair)
  nota robusta  = mediana da nota da combinação e das "vizinhas" (um passo acima ou abaixo
                  em um parâmetro). Uma combinação boa de verdade costuma ter vizinhas boas;
                  um pico isolado, cercado de notas ruins, é sinal de sorte.
"""

import itertools
import json

import numpy as np
import pandas as pd

from . import backtest as bt
from .estrategias import ESTRATEGIAS, descrever, valida


def combinacoes(busca):
    """Todas as combinações válidas da grade, como (família, parâmetros)."""
    for familia, grade in busca.items():
        if familia not in ESTRATEGIAS:
            raise SystemExit(f"No config.py, BUSCA tem uma estratégia que não existe: {familia!r}. "
                             f"As que existem: {', '.join(ESTRATEGIAS)}")
        nomes = list(grade)
        for valores in itertools.product(*(grade[nome] for nome in nomes)):
            params = dict(zip(nomes, valores))
            if valida(familia, params):
                yield familia, params


def periodo_de_treino(velas, fim_do_treino):
    """Só as velas até o fim do dia FIM_DO_TREINO (horário UTC)."""
    limite = pd.Timestamp(fim_do_treino, tz="UTC") + pd.Timedelta(days=1)
    return velas[velas["data"] < limite].reset_index(drop=True)


def nota(retorno_ano, queda_maxima):
    """Retorno por ano ÷ queda máxima. Negativa quando perdeu dinheiro."""
    if retorno_ano is None or queda_maxima is None:
        return None
    return retorno_ano / max(abs(queda_maxima), 0.01)


def minerar(conjuntos, busca, capital, taxa, slippage, minimo_operacoes, avisar=None):
    """Roda um backtest para cada combinação em cada (par, vela).

    conjuntos: lista de (par, timeframe, velas do período de treino).
    Devolve uma tabela com uma linha por combinação testada.
    """
    lista = list(combinacoes(busca))
    total, feitas = len(lista) * len(conjuntos), 0
    linhas = []
    for par, timeframe, velas in conjuntos:
        cache = {}  # indicadores calculados uma vez por (par, vela) e reaproveitados
        for familia, params in lista:
            sinais = {k: v for k, v in params.items() if k != "stop_loss"}
            entrada, saida, _ = ESTRATEGIAS[familia](velas, cache=cache, **sinais)
            res = bt.backtest(velas, entrada, saida, capital, taxa, slippage, params.get("stop_loss", 0) or 0)
            m = bt.metricas(res)
            linhas.append({
                "par": par,
                "timeframe": timeframe,
                "familia": familia,
                "parametros": json.dumps(params, sort_keys=True),
                "descricao": descrever(familia, params),
                "retorno": m["retorno"],
                "retorno_ano": m["retorno_ano"],
                "queda_maxima": m["queda_maxima"],
                "operacoes": m["operacoes"],
                "acerto": m["acerto"],
                "fator_lucro": m["fator_lucro"],
                "taxas": m["taxas"],
                "retorno_bh": m["retorno_bh"],
                "queda_maxima_bh": m["queda_maxima_bh"],
                "nota": nota(m["retorno_ano"], m["queda_maxima"]),
                "nota_bh": nota(m["retorno_ano_bh"], m["queda_maxima_bh"]),
                "inicio": m["inicio"],
                "fim": m["fim"],
            })
            feitas += 1
            if avisar:
                avisar(feitas, total, par, timeframe)
    tabela = pd.DataFrame(linhas)
    tabela["poucas_operacoes"] = tabela["operacoes"] < minimo_operacoes
    return tabela


def _posicao_na_grade(busca, familia, params):
    grade = busca[familia]
    return tuple(grade[nome].index(params[nome]) for nome in grade)


def nota_robusta(tabela, busca):
    """Acrescenta 'nota_robusta' (mediana com as vizinhas) e 'vizinhas' (quantas foram usadas).

    Combinação com poucas operações não ganha nota robusta e não conta como vizinha.
    Precisa de pelo menos 2 vizinhas válidas; sem isso, fica sem nota robusta.
    """
    notas, chaves = {}, []
    for linha in tabela.itertuples(index=False):
        posicao = _posicao_na_grade(busca, linha.familia, json.loads(linha.parametros))
        chave = (linha.par, linha.timeframe, linha.familia, posicao)
        valida_aqui = not linha.poucas_operacoes and linha.nota is not None and not pd.isna(linha.nota)
        notas[chave] = float(linha.nota) if valida_aqui else None
        chaves.append(chave)

    robustas, quantas = [], []
    for chave in chaves:
        par, timeframe, familia, posicao = chave
        propria = notas[chave]
        if propria is None:
            robustas.append(np.nan)
            quantas.append(0)
            continue
        vizinhas = []
        for k in range(len(posicao)):
            for passo in (-1, 1):
                outra = list(posicao)
                outra[k] += passo
                valor = notas.get((par, timeframe, familia, tuple(outra)))
                if valor is not None:
                    vizinhas.append(valor)
        quantas.append(len(vizinhas))
        robustas.append(float(np.median([propria] + vizinhas)) if len(vizinhas) >= 2 else np.nan)

    tabela = tabela.copy()
    tabela["nota_robusta"] = robustas
    tabela["vizinhas"] = quantas
    # pico isolado: a nota sozinha é boa, mas as vizinhas puxam para baixo (sinal de sorte)
    tabela["pico_isolado"] = (tabela["nota"] > 0) & (
        tabela["nota_robusta"].isna() | (tabela["nota_robusta"] < 0.5 * tabela["nota"])
    ) & ~tabela["poucas_operacoes"]
    return tabela


def escolher_candidatas(tabela, quantas=10, por_par=3, por_estrategia=2):
    """As melhores pela nota robusta, com no máximo `por_par` de um mesmo par e
    `por_estrategia` do mesmo tipo de estratégia dentro de um par (para variar mais)."""
    elegiveis = tabela[tabela["nota_robusta"].notna() & (tabela["nota_robusta"] > 0)]
    elegiveis = elegiveis.sort_values(["nota_robusta", "nota"], ascending=False)
    escolhidas, do_par, do_tipo = [], {}, {}
    for indice, linha in elegiveis.iterrows():
        tipo = (linha["par"], linha.get("familia"))
        if do_par.get(linha["par"], 0) >= por_par or do_tipo.get(tipo, 0) >= por_estrategia:
            continue
        do_par[linha["par"]] = do_par.get(linha["par"], 0) + 1
        do_tipo[tipo] = do_tipo.get(tipo, 0) + 1
        escolhidas.append(indice)
        if len(escolhidas) >= quantas:
            break
    return tabela.loc[escolhidas]


def resumo_por_conjunto(tabela):
    """Uma linha por (par, vela): quantas combinações lucraram, quantas superaram o buy & hold..."""
    linhas = []
    for (par, timeframe), grupo in tabela.groupby(["par", "timeframe"], sort=False):
        validas = grupo[~grupo["poucas_operacoes"]]
        nota_bh = grupo["nota_bh"].iloc[0]
        linhas.append({
            "par": par,
            "timeframe": timeframe,
            "combinacoes": len(grupo),
            "poucas_operacoes": int(grupo["poucas_operacoes"].sum()),
            "lucraram": int((validas["retorno"] > 0).sum()),
            "acima_do_bh": int((validas["nota"] > nota_bh).sum()) if nota_bh is not None else 0,
            "melhor_nota": float(validas["nota"].max()) if len(validas) else None,
            "nota_bh": nota_bh,
            "retorno_bh": float(grupo["retorno_bh"].iloc[0]),
            "inicio": int(grupo["inicio"].min()),
            "fim": int(grupo["fim"].max()),
        })
    return pd.DataFrame(linhas)


def _numero(x):
    """float comum para o JSON (NaN vira null, que é JSON válido)."""
    return None if x is None or pd.isna(x) else float(x)


def salvar_candidatas(candidatas, caminho, meta):
    """Grava as candidatas num JSON que a etapa 3 vai ler."""
    itens = []
    for _, linha in candidatas.iterrows():
        itens.append({
            "par": linha["par"],
            "timeframe": linha["timeframe"],
            "familia": linha["familia"],
            "parametros": json.loads(linha["parametros"]),
            "descricao": linha["descricao"],
            "treino": {
                "retorno": _numero(linha["retorno"]),
                "retorno_bh": _numero(linha["retorno_bh"]),
                "queda_maxima": _numero(linha["queda_maxima"]),
                "operacoes": int(linha["operacoes"]),
                "nota": _numero(linha["nota"]),
                "nota_robusta": _numero(linha["nota_robusta"]),
                "nota_bh": _numero(linha["nota_bh"]),
            },
        })
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps({"meta": meta, "candidatas": itens}, ensure_ascii=False, indent=2),
                       encoding="utf-8")
    return caminho
