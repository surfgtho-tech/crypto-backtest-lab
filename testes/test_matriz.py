"""Testes da matriz de retornos da etapa 6: cada combinação no histórico inteiro, dia a dia."""

import json

import numpy as np
import pandas as pd
import pytest

from robo import backtest as bt
from robo import matriz as mtz
from robo.estrategias import ESTRATEGIAS
from robo.mineracao import combinacoes
from sintetico import gerar_velas
from test_dados import INICIO_2023, PASSO_4H
from test_mineracao import GRADE_PEQUENA

DIA = mtz.DIA
TAXA, SLIP = 0.001, 0.0005


@pytest.fixture(scope="module")
def velas_btc():
    return gerar_velas(n=3000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=3)


@pytest.fixture(scope="module")
def matriz_btc(velas_btc):
    return mtz.montar([("BTC/USDT", "4h", velas_btc)], GRADE_PEQUENA, 1000.0, TAXA, SLIP)


def _fim_de_cada_dia(ts):
    dia = ts // DIA
    return np.flatnonzero(np.r_[dia[1:] != dia[:-1], True])


def test_bate_com_a_mineracao_da_etapa2(velas_btc, matriz_btc):
    """Até a véspera do fim do treino, cada combinação vale exatamente o que valia na mineração."""
    fim_do_treino = INICIO_2023 + 300 * DIA
    treino = velas_btc[velas_btc["timestamp"] < fim_do_treino].reset_index(drop=True)
    ultimas = _fim_de_cada_dia(treino["timestamp"].to_numpy())
    for j, (familia, params) in enumerate(combinacoes(GRADE_PEQUENA)):
        sinais = {k: v for k, v in params.items() if k != "stop_loss"}
        entrada, saida, _ = ESTRATEGIAS[familia](treino, **sinais)
        res = bt.backtest(treino, entrada, saida, 1000.0, TAXA, SLIP, params.get("stop_loss", 0))
        esperado = res.patrimonio[ultimas][:-1] / 1000  # o último dia da mineração vende tudo ("fim do teste")
        obtido = np.cumprod(1 + matriz_btc.retornos[: len(ultimas) - 1, j])
        assert obtido == pytest.approx(esperado, rel=1e-12)
        ops_no_treino = [op for op in res.operacoes if op.motivo != "fim do teste" or op.entrada_ts < fim_do_treino]
        a, b = matriz_btc.periodo(INICIO_2023, fim_do_treino)
        assert mtz.medir(matriz_btc, a, b, 1).loc[j, "operacoes"] == len(ops_no_treino)


def test_no_fim_a_posicao_segue_aberta_sem_pagar_a_venda(velas_btc, matriz_btc):
    for j, (familia, params) in enumerate(combinacoes(GRADE_PEQUENA)):
        sinais = {k: v for k, v in params.items() if k != "stop_loss"}
        entrada, saida, _ = ESTRATEGIAS[familia](velas_btc, **sinais)
        res = bt.backtest(velas_btc, entrada, saida, 1000.0, TAXA, SLIP, params.get("stop_loss", 0))
        final = 1000 * np.prod(1 + matriz_btc.retornos[:, j])
        ultima = res.operacoes[-1] if res.operacoes else None
        if ultima is not None and ultima.motivo == "fim do teste":
            assert final == pytest.approx(ultima.quantidade * velas_btc["close"].iloc[-1])
            assert matriz_btc.comprado[-1, j]
        else:
            assert final == pytest.approx(res.patrimonio[-1])


def test_calendario_so_com_dias_completos_e_moeda_que_comeca_depois():
    cheia = gerar_velas(n=6 * 40 + 2, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=4)  # 40 dias e 2 velas
    nova = gerar_velas(n=6 * 20, passo_ms=PASSO_4H, inicio_ms=INICIO_2023 + 15 * DIA, semente=5)  # lista no dia 15
    grade = {"cruzamento_medias": {"media_rapida": [3], "media_lenta": [8], "filtro_tendencia": [0], "stop_loss": [0]}}
    m = mtz.montar([("BTC/USDT", "4h", cheia), ("NOVA/USDT", "4h", nova)], grade, 1000.0, TAXA, SLIP)
    assert m.dias[0] == INICIO_2023 and m.dias[-1] == INICIO_2023 + 34 * DIA  # a NOVA tem 20 dias completos
    j = m.coluna("NOVA/USDT", "4h", "cruzamento_medias",
                 {"media_rapida": 3, "media_lenta": 8, "filtro_tendencia": 0, "stop_loss": 0})
    assert j == 1 and (m.retornos[:15, j] == 0).all() and (m.exposicao[:15, j] == 0).all()
    assert (m.mercado["NOVA/USDT"][:16] == 0).all() and m.mercado["NOVA/USDT"][16] != 0
    assert m.coluna("NOVA/USDT", "4h", "cruzamento_medias", {"media_rapida": 4}) is None


def test_ultimo_dia_incompleto_fica_de_fora():
    v = gerar_velas(n=6 * 30 + 3, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=6)  # o dia 31 só tem 3 velas
    assert mtz.ultimo_dia_completo(v) == INICIO_2023 + 29 * DIA
    assert mtz.ultimo_dia_completo(v.iloc[:180]) == INICIO_2023 + 29 * DIA
    diarias = gerar_velas(n=10, passo_ms=DIA, inicio_ms=INICIO_2023, semente=7)
    assert mtz.ultimo_dia_completo(diarias) == INICIO_2023 + 9 * DIA


def test_exposicao_e_comprado(matriz_btc):
    e, c = matriz_btc.exposicao, matriz_btc.comprado
    assert e.min() >= 0 and e.max() <= 1
    assert c[e == 1].all() and not c[e == 0].any()


def test_mercado_e_o_fechamento_de_cada_dia(velas_btc, matriz_btc):
    ts = velas_btc["timestamp"].to_numpy()
    fecha = velas_btc["close"].to_numpy()[_fim_de_cada_dia(ts)]
    assert matriz_btc.mercado["BTC/USDT"][1:len(fecha)] == pytest.approx(fecha[1:] / fecha[:-1] - 1)


def test_medir_com_contas_feitas_a_mao():
    r = np.zeros((6, 2))
    r[:, 0] = [0.10, -0.20, 0.10, 0.0, 0.0, 0.0]  # 1,10 → 0,88 → 0,968: caiu 20% do topo
    r[:, 1] = [-0.10, 0.0, 0.0, 0.0, 0.0, 0.0]    # cai 10% logo no começo
    combos = pd.DataFrame([{"par": "BTC/USDT", "timeframe": "1d", "familia": "cruzamento_medias",
                            "parametros": json.dumps({"x": k}), "descricao": f"c{k}"} for k in range(2)])
    m = mtz.Matriz(INICIO_2023 + DIA * np.arange(6), r, np.zeros((6, 2), np.float32), np.zeros((6, 2), bool),
                   [np.array([0, 2, 4]), np.array([5])], combos, {"BTC/USDT": np.zeros(6)})
    t = mtz.medir(m, 0, 6, minimo_operacoes=2)
    assert t.loc[0, "retorno"] == pytest.approx(1.1 * 0.8 * 1.1 - 1)
    assert t.loc[0, "queda_maxima"] == pytest.approx(-0.2)
    assert t.loc[1, "queda_maxima"] == pytest.approx(-0.1)  # a queda conta a partir do começo
    assert list(t["operacoes"]) == [3, 1] and list(t["poucas_operacoes"]) == [False, True]
    assert t["retorno_ano"].isna().all() and t["nota"].isna().all()  # menos de meio ano: sem nota ao ano
    assert mtz.medir(m, 2, 5, 1).loc[0, "operacoes"] == 2
    with pytest.raises(ValueError):
        mtz.medir(m, 3, 3, 1)


def test_fatores_de_custo_iguais_ao_motor():
    entrar, sair = mtz.fatores_de_custo(TAXA, SLIP)
    assert entrar == pytest.approx((1 - TAXA) / (1 + SLIP)) and sair == pytest.approx((1 - SLIP) * (1 - TAXA))
