"""
A matriz de retornos da etapa 6: cada combinação da grade da etapa 2 rodando o histórico INTEIRO,
como um robô que nunca foi desligado. Uma linha por dia (UTC), uma coluna por combinação.

Com ela dá para medir qualquer período sem rodar o backtest de novo, comparar todas as combinações
no mesmo dia e saber exatamente quantas foram testadas. As regras são as do motor de sempre
(robo/backtest.py): sinal no fechamento, ordem na abertura seguinte, taxa, slippage e stop pela mínima.

Diferença para a etapa 2: lá cada backtest termina vendendo tudo no fim do treino ("fim do teste").
Aqui o robô segue comprado se estiver, como ao vivo; por isso, até a véspera do fim do treino, a conta
de cada combinação é idêntica à da mineração.
"""

import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import backtest as bt
from .estrategias import ESTRATEGIAS, descrever
from .mineracao import combinacoes, nota

DIA = 86_400_000


@dataclass
class Matriz:
    dias: np.ndarray        # início de cada dia, em ms (UTC)
    retornos: np.ndarray    # dias × combinações: resultado de cada dia (0,01 = +1%)
    exposicao: np.ndarray   # dias × combinações: parte do dia em que estava comprado (0 a 1)
    comprado: np.ndarray    # dias × combinações: True se terminou o dia comprado
    entradas: list          # uma por combinação: os dias (linha da matriz) em que comprou
    combos: pd.DataFrame    # par, timeframe, familia, parametros (texto JSON), descricao
    mercado: dict           # par -> resultado de cada dia de quem só segura a moeda (sem custos)

    def periodo(self, inicio_ms, fim_ms):
        """As linhas [a, b) do período que começa em inicio_ms e termina antes de fim_ms."""
        return int(np.searchsorted(self.dias, inicio_ms)), int(np.searchsorted(self.dias, fim_ms))

    def coluna(self, par, timeframe, familia, parametros):
        """A coluna de uma combinação, ou None se ela não está na grade."""
        chave = parametros if isinstance(parametros, str) else json.dumps(parametros, sort_keys=True)
        c = self.combos
        achou = c.index[(c["par"] == par) & (c["timeframe"] == timeframe) & (c["familia"] == familia)
                        & (c["parametros"] == chave)]
        return int(achou[0]) if len(achou) else None


def _passo(velas):
    ts = velas["timestamp"].to_numpy(dtype=np.int64)
    return int(np.median(np.diff(ts))) if len(ts) > 1 else DIA


def ultimo_dia_completo(velas):
    """O último dia (UTC) cuja última vela já fechou."""
    ts = int(velas["timestamp"].iloc[-1])
    dia = ts // DIA * DIA
    return dia if ts + _passo(velas) >= dia + DIA else dia - DIA


def montar(conjuntos, busca, capital, taxa, slippage, avisar=None):
    """Roda cada combinação de `busca` no histórico inteiro de cada (par, vela).

    conjuntos: lista de (par, timeframe, velas). O calendário vai do primeiro dia com dados até o último
    dia completo em TODOS os conjuntos, para que nenhum dia compare dados de um com falta de outro.
    """
    if not conjuntos:
        raise ValueError("sem dados para montar a matriz")
    lista = list(combinacoes(busca))
    inicio = min(int(v["timestamp"].iloc[0]) // DIA * DIA for _, _, v in conjuntos)
    fim = min(ultimo_dia_completo(v) for _, _, v in conjuntos)
    if fim < inicio:
        raise ValueError("os dados não têm nenhum dia completo em comum")
    dias = np.arange(inicio, fim + DIA, DIA, dtype=np.int64)
    t, n = len(dias), len(lista) * len(conjuntos)
    retornos = np.zeros((t, n))
    exposicao = np.zeros((t, n), dtype=np.float32)
    comprado = np.zeros((t, n), dtype=bool)
    entradas, linhas, mercado, passo_do_mercado = [], [], {}, {}
    j = 0
    for par, timeframe, velas in conjuntos:
        v = velas[velas["timestamp"].to_numpy(dtype=np.int64) < fim + DIA].reset_index(drop=True)
        ts = v["timestamp"].to_numpy(dtype=np.int64)
        linha_da_vela = (ts // DIA * DIA - inicio) // DIA
        ultimas = np.flatnonzero(np.r_[linha_da_vela[1:] != linha_da_vela[:-1], True])  # última vela de cada dia
        linhas_com_vela = linha_da_vela[ultimas]
        velas_no_dia = np.bincount(linha_da_vela, minlength=t)
        # para os dias sem vela (corretora parada), vale o último dia que teve; antes do primeiro, o caixa
        tem = np.zeros(t, dtype=bool)
        tem[linhas_com_vela] = True
        ultimo_com_vela = np.maximum.accumulate(np.where(tem, np.arange(t), -1))
        antes_do_comeco = ultimo_com_vela < 0
        onde = np.maximum(ultimo_com_vela, 0)
        fecha = v["close"].to_numpy(dtype=float)

        passo = _passo(v)
        if par not in mercado or passo < passo_do_mercado[par]:  # o mercado sai da vela mais fina
            preco = np.full(t, np.nan)
            preco[linhas_com_vela] = fecha[ultimas]
            preco = np.where(antes_do_comeco, np.nan, preco[onde])
            m = np.zeros(t)
            m[1:] = preco[1:] / preco[:-1] - 1
            mercado[par] = np.nan_to_num(m, nan=0.0)
            passo_do_mercado[par] = passo

        cache = {}  # indicadores calculados uma vez por (par, vela) e reaproveitados
        for familia, params in lista:
            sinais = {k: x for k, x in params.items() if k != "stop_loss"}
            entrada, saida, _ = ESTRATEGIAS[familia](v, cache=cache, **sinais)
            res = bt.backtest(v, entrada, saida, capital, taxa, slippage, params.get("stop_loss", 0) or 0)
            eq = res.patrimonio.astype(float).copy()
            ops = res.operacoes
            if ops and ops[-1].motivo == "fim do teste":  # ao vivo a posição seguiria aberta, sem vender
                eq[-1] = ops[-1].quantidade * fecha[-1]
            no_dia = np.full(t, float(capital))
            no_dia[linhas_com_vela] = eq[ultimas]
            serie = np.where(antes_do_comeco, float(capital), no_dia[onde])
            retornos[:, j] = serie / np.r_[float(capital), serie[:-1]] - 1

            pos = np.zeros(t, dtype=bool)
            pos[linhas_com_vela] = res.posicionado[ultimas]
            pos = np.where(antes_do_comeco, False, pos[onde])
            comprado[:, j] = pos
            parte = np.bincount(linha_da_vela, weights=res.posicionado.astype(float), minlength=t)
            exposicao[:, j] = np.where(velas_no_dia > 0, parte / np.maximum(velas_no_dia, 1), pos)

            entradas.append(((np.array([op.entrada_ts for op in ops], dtype=np.int64) // DIA * DIA - inicio)
                             // DIA).astype(np.int32))
            linhas.append({"par": par, "timeframe": timeframe, "familia": familia,
                           "parametros": json.dumps(params, sort_keys=True), "descricao": descrever(familia, params)})
            j += 1
            if avisar:
                avisar(j, n, par, timeframe)
    return Matriz(dias, retornos, exposicao, comprado, entradas, pd.DataFrame(linhas), mercado)


def medir(m, a, b, minimo_operacoes):
    """As mesmas colunas que a mineração usa para escolher, medidas nas linhas [a, b) da matriz.

    O valor de cada combinação começa em 1 no primeiro dia do período (como uma conta que começa ali,
    mas herdando a posição que o robô já tinha).
    """
    r = m.retornos[a:b]
    if len(r) == 0:
        raise ValueError("período sem nenhum dia")
    eq = np.cumprod(1 + r, axis=0)
    final = eq[-1]
    anos = len(r) / 365.25
    if anos >= 0.5:
        com_valor = np.where(final > 0, final, 1.0)
        retorno_ano = np.where(final > 0, com_valor ** (1 / anos) - 1, np.nan)
    else:
        retorno_ano = np.full(r.shape[1], np.nan)
    topo = np.maximum(np.maximum.accumulate(eq, axis=0), 1.0)
    queda = np.minimum((eq / topo - 1).min(axis=0), 0.0)
    operacoes = np.array([np.count_nonzero((e >= a) & (e < b)) for e in m.entradas], dtype=int)
    tabela = m.combos.copy()
    tabela["retorno"] = final - 1
    tabela["retorno_ano"] = retorno_ano
    tabela["queda_maxima"] = queda
    tabela["operacoes"] = operacoes
    tabela["nota"] = [nota(None if np.isnan(x) else float(x), float(q)) for x, q in zip(retorno_ano, queda)]
    tabela["nota"] = tabela["nota"].astype(float)
    tabela["poucas_operacoes"] = operacoes < minimo_operacoes
    return tabela


def fatores_de_custo(taxa, slippage):
    """Quanto do valor sobra ao comprar e ao vender, com as mesmas contas do motor de backtest."""
    return (1 - taxa) / (1 + slippage), (1 - slippage) * (1 - taxa)
