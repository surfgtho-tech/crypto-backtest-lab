"""
Walk-forward: repete o processo inteiro (minerar, escolher, operar) várias vezes, sempre só com o passado.

Em cada janela, o robô olha os 12 meses anteriores, escolhe as combinações com as MESMAS regras da
etapa 2 (nota, nota robusta com as vizinhas, no máximo 3 por par e 2 do mesmo tipo) e opera os 3
meses seguintes, que ele nunca viu. Depois anda 3 meses e repete.

A curva final junta só esses trechos de dados novos: é o resultado honesto do MÉTODO de escolher, e
não de uma regra escolhida olhando o resultado. É exatamente o que o robô que aprende sozinho
(bloco 4) vai fazer ao vivo.

Para saber se escolher pela nota ajuda de verdade, o mesmo processo roda centenas de vezes escolhendo
no sorteio, entre as mesmas combinações que tinham operações suficientes. A cada troca de janela, a
conta vende o que tinha e compra as novas escolhidas, pagando os custos (um pouco mais caro que o
necessário, de propósito).
"""

import numpy as np
import pandas as pd

from . import mineracao
from .estatistica import sharpe_probabilistico
from .matriz import DIA, fatores_de_custo, medir


def _ms(ts):
    return int(ts.value // 1_000_000)


def janelas(m, treino_meses, teste_meses, minimo_dias=14):
    """Lista de janelas {"treino": (início, fim), "teste": (início, fim)}, em ms; o fim não entra."""
    comeco = pd.Timestamp(int(m.dias[0]), unit="ms", tz="UTC")
    final = pd.Timestamp(int(m.dias[-1]) + DIA, unit="ms", tz="UTC")
    lista = []
    teste = comeco + pd.DateOffset(months=treino_meses)
    while teste < final:
        depois = min(teste + pd.DateOffset(months=teste_meses), final)
        if (depois - teste).days >= minimo_dias:
            lista.append({"treino": (_ms(teste - pd.DateOffset(months=treino_meses)), _ms(teste)),
                          "teste": (_ms(teste), _ms(depois))})
        teste = teste + pd.DateOffset(months=teste_meses)
    return lista


def escolher(m, janela, busca, quantas, por_par, minimo_operacoes, por_estrategia=2):
    """As combinações que a etapa 2 escolheria olhando só o treino desta janela."""
    a, b = m.periodo(*janela["treino"])
    tabela = mineracao.nota_robusta(medir(m, a, b, minimo_operacoes), busca)
    escolhidas = mineracao.escolher_candidatas(tabela, quantas, por_par, por_estrategia)
    return [int(i) for i in escolhidas.index], tabela


def valores_no_teste(m, colunas, janela, taxa, slippage):
    """Quanto 1 vale em cada dia do teste, por coluna (dias × colunas), já com os custos da troca:
    quem estava comprado na virada precisa comprar agora; quem termina comprado vende no fim."""
    entrar, sair = fatores_de_custo(taxa, slippage)
    a, b = m.periodo(*janela["teste"])
    colunas = np.asarray(colunas, dtype=int)
    eq = np.cumprod(1 + m.retornos[a:b][:, colunas], axis=0)
    if a > 0:
        eq = eq * np.where(m.comprado[a - 1, colunas], entrar, 1.0)
    eq[-1] = eq[-1] * np.where(m.comprado[b - 1, colunas], sair, 1.0)
    return eq


def _sortear(pares, tipos, quantas, por_par, por_estrategia, rng):
    """Escolhe no sorteio com os mesmos limites da etapa 2 (por par e por tipo de estratégia)."""
    do_par, do_tipo, escolhidas = {}, {}, []
    for i in rng.permutation(len(pares)):
        p, t = pares[i], tipos[i]
        if do_par.get(p, 0) >= por_par or do_tipo.get(t, 0) >= por_estrategia:
            continue
        do_par[p] = do_par.get(p, 0) + 1
        do_tipo[t] = do_tipo.get(t, 0) + 1
        escolhidas.append(i)
        if len(escolhidas) >= quantas:
            break
    return np.array(escolhidas, dtype=int)


def _metricas(dias, valores):
    """Resultado, resultado ao ano, queda máxima e nota de uma curva que começa em 1."""
    valores = np.asarray(valores, dtype=float)
    anos = len(valores) / 365.25
    final = float(valores[-1])
    retorno_ano = final ** (1 / anos) - 1 if anos >= 0.5 and final > 0 else None
    queda = float(min((valores / np.maximum(np.maximum.accumulate(valores), 1.0) - 1).min(), 0.0))
    return {"retorno": final - 1, "retorno_ano": retorno_ano, "queda_maxima": queda,
            "nota": mineracao.nota(retorno_ano, queda), "inicio": int(dias[0]), "fim": int(dias[-1])}


def rodar(m, busca, treino_meses, teste_meses, minimo_operacoes, quantas, por_par, taxa, slippage,
          sorteios=500, semente=0, avisar=None):
    """O walk-forward completo: o método, o buy & hold das moedas e o método no sorteio."""
    lista = janelas(m, treino_meses, teste_meses)
    if not lista:
        raise ValueError(f"o histórico é curto demais para {treino_meses} meses de treino e {teste_meses} de teste")
    rng = np.random.default_rng(semente)
    entrar, _ = fatores_de_custo(taxa, slippage)
    pares = list(m.mercado)
    codigo_par = {p: k for k, p in enumerate(sorted(m.combos["par"].unique()))}
    par_da_coluna = m.combos["par"].map(codigo_par).to_numpy()
    tipo_da_coluna = pd.factorize(m.combos["par"] + "|" + m.combos["familia"])[0]

    dias, curva, resumo = [], [], []
    valor, sorteados = 1.0, np.ones(sorteios)
    a0, _ = m.periodo(*lista[0]["teste"])
    _, b_fim = m.periodo(*lista[-1]["teste"])
    bh = np.cumprod(1 + np.column_stack([m.mercado[p][a0:b_fim] for p in pares]), axis=0).mean(axis=1) * entrar

    for k, jan in enumerate(lista):
        colunas, tabela = escolher(m, jan, busca, quantas, por_par, minimo_operacoes)
        a, b = m.periodo(*jan["teste"])
        if colunas:
            eq = valores_no_teste(m, colunas, jan, taxa, slippage)
            parte = eq.mean(axis=1)
        else:
            parte = np.ones(b - a)  # nenhuma combinação passou: o dinheiro fica parado nessa janela
        mercado_janela = float(np.mean([np.prod(1 + m.mercado[p][a:b]) - 1 for p in pares]))
        melhor = tabela.loc[colunas[0]] if colunas else None
        resumo.append({
            "treino": jan["treino"], "teste": jan["teste"], "escolhidas": len(colunas),
            "melhor": None if melhor is None else (melhor["descricao"] if melhor["par"] == "CESTA"
                                                   else f"{melhor['par']} {melhor['timeframe']} · {melhor['descricao']}"),
            "retorno": float(parte[-1] - 1), "retorno_bh": mercado_janela,
            "ganhou": bool(parte[-1] - 1 > mercado_janela),
        })
        dias.extend(m.dias[a:b].tolist())
        curva.extend((valor * parte).tolist())
        valor *= float(parte[-1])

        # o mesmo processo, escolhendo no sorteio entre as que tinham operações suficientes
        elegiveis = np.flatnonzero(~tabela["poucas_operacoes"].to_numpy() & tabela["nota"].notna().to_numpy())
        if len(elegiveis) and sorteios:
            fim_de_cada = valores_no_teste(m, elegiveis, jan, taxa, slippage)[-1]
            p_el, t_el = par_da_coluna[elegiveis], tipo_da_coluna[elegiveis]
            for s in range(sorteios):
                escolha = _sortear(p_el, t_el, quantas, por_par, 2, rng)
                if len(escolha):
                    sorteados[s] *= float(fim_de_cada[escolha].mean())
        if avisar:
            avisar(k + 1, len(lista))

    dias = np.array(dias, dtype=np.int64)
    curva = np.array(curva)
    retornos_dia = np.r_[curva[0] - 1, curva[1:] / curva[:-1] - 1]
    metodo, segurar = _metricas(dias, curva), _metricas(dias, bh)
    finais_sorteio = sorteados - 1
    return {
        "janelas": resumo,
        "dias": dias,
        "curva": curva,
        "curva_bh": bh,
        "retornos": retornos_dia,
        "metodo": metodo,
        "buy_hold": segurar,
        "sorteio": {"quantos": int(sorteios),
                    **{f"p{q}": float(np.percentile(finais_sorteio, q)) for q in (5, 25, 50, 75, 95)}},
        "melhor_que_sorteio": float(np.mean(finais_sorteio < metodo["retorno"])
                                    + 0.5 * np.mean(finais_sorteio == metodo["retorno"])) if sorteios else None,
        "janelas_que_ganharam": int(sum(j["ganhou"] for j in resumo)),
        "psr": sharpe_probabilistico(retornos_dia, 0.0),
    }
