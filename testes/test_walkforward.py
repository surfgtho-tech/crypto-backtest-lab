"""Testes do walk-forward: janelas, nada de olhar o futuro, custos da troca e o método contra o sorteio."""

import json

import numpy as np
import pandas as pd
import pytest

from robo import matriz as mtz
from robo import walkforward as wf
from robo.mineracao import combinacoes
from test_dados import INICIO_2023

DIA = mtz.DIA
GRADE = {"cruzamento_medias": {"media_rapida": [5, 10, 15], "media_lenta": [20, 30, 50], "filtro_tendencia": [0],
                               "stop_loss": [0]}}
TAXA, SLIP = 0.001, 0.0005


def matriz_de_mentira(dias=1461, semente=1, vantagem=0.003, deriva_a=0.0, deriva_b=-0.002):
    """Duas moedas de mentira. Em A, as médias com rápida 10 e 15 ganham de verdade (um platô, como a nota
    robusta da etapa 2 procura); as de rápida 5 são puro acaso. B só perde dinheiro."""
    rng = np.random.default_rng(semente)
    linhas = [{"par": par, "timeframe": "1d", "familia": familia, "parametros": json.dumps(p, sort_keys=True),
               "descricao": f"{p['media_rapida']}/{p['media_lenta']}"}
              for par in ("A/USDT", "B/USDT") for familia, p in combinacoes(GRADE)]
    combos = pd.DataFrame(linhas)
    n = len(combos)
    r = rng.normal(0, 0.02, (dias, n))
    boas = np.flatnonzero((combos["par"] == "A/USDT") & ~combos["descricao"].str.startswith("5/"))
    r[:, (combos["par"] == "A/USDT").to_numpy()] += deriva_a
    r[:, boas] += vantagem
    r[:, (combos["par"] == "B/USDT").to_numpy()] += deriva_b
    entradas = [np.arange(0, dias, 7, dtype=np.int32) for _ in range(n)]  # uma compra por semana
    m = mtz.Matriz(INICIO_2023 + DIA * np.arange(dias, dtype=np.int64), r, np.full((dias, n), 0.5, np.float32),
                   np.zeros((dias, n), bool), entradas, combos, {"A/USDT": np.zeros(dias), "B/USDT": np.zeros(dias)})
    return m, set(int(b) for b in boas)


def test_janelas_seguidas_sem_sobrepor():
    m, _ = matriz_de_mentira(dias=1300)
    lista = wf.janelas(m, treino_meses=12, teste_meses=3)
    assert lista[0]["treino"][0] == INICIO_2023 and lista[0]["teste"][0] == INICIO_2023 + 365 * DIA
    for janela in lista:
        assert janela["treino"][1] == janela["teste"][0]  # o teste começa onde o treino acaba
    for antes, depois in zip(lista, lista[1:]):
        assert antes["teste"][1] == depois["teste"][0]  # os testes andam colados, sem buraco nem repetição
    assert lista[-1]["teste"][1] == int(m.dias[-1]) + DIA
    assert (lista[-1]["teste"][1] - lista[-1]["teste"][0]) / DIA >= 14
    assert wf.janelas(m, treino_meses=48, teste_meses=3) == []


def test_escolher_nao_olha_o_futuro():
    m, _ = matriz_de_mentira()
    janela = wf.janelas(m, 12, 3)[3]
    antes, tabela_antes = wf.escolher(m, janela, GRADE, quantas=4, por_par=2, minimo_operacoes=10)
    a, _ = m.periodo(*janela["teste"])
    m.retornos[a:] = np.random.default_rng(99).normal(0.5, 0.5, m.retornos[a:].shape)  # um futuro maluco
    depois, tabela_depois = wf.escolher(m, janela, GRADE, quantas=4, por_par=2, minimo_operacoes=10)
    assert antes == depois
    pd.testing.assert_frame_equal(tabela_antes, tabela_depois)


def test_o_metodo_acha_a_vantagem_de_verdade_e_ganha_do_sorteio():
    m, boas = matriz_de_mentira()
    r = wf.rodar(m, GRADE, 12, 3, minimo_operacoes=10, quantas=4, por_par=2, taxa=TAXA, slippage=SLIP, sorteios=300)
    for janela in wf.janelas(m, 12, 3):
        escolhidas, _ = wf.escolher(m, janela, GRADE, 4, 2, 10)
        assert escolhidas and set(escolhidas) <= boas  # só as que ganham de verdade, e nenhuma de B
    assert r["melhor_que_sorteio"] >= 0.95
    assert r["metodo"]["retorno"] > r["sorteio"]["p95"]
    assert r["janelas_que_ganharam"] == len(r["janelas"]) and r["psr"] > 0.99
    assert len(r["dias"]) == len(r["curva"]) == len(r["curva_bh"]) == len(r["retornos"])
    assert np.cumprod(1 + r["retornos"])[-1] == pytest.approx(r["curva"][-1])


def test_sem_nenhuma_boa_o_dinheiro_fica_parado():
    m, _ = matriz_de_mentira(vantagem=0.0, deriva_a=-0.004, deriva_b=-0.004)  # tudo perde: nenhuma nota positiva
    r = wf.rodar(m, GRADE, 12, 3, 10, 4, 2, TAXA, SLIP, sorteios=50)
    assert all(j["escolhidas"] == 0 and j["melhor"] is None for j in r["janelas"])
    assert r["metodo"]["retorno"] == pytest.approx(0.0) and r["metodo"]["queda_maxima"] == pytest.approx(0.0)
    assert r["melhor_que_sorteio"] == 1.0  # ficar parado ganha de comprar o que só perde


def test_custos_de_trocar_a_carteira():
    m, _ = matriz_de_mentira(dias=800)
    m.retornos[:] = 0.0
    janela = wf.janelas(m, 12, 3)[0]
    a, b = m.periodo(*janela["teste"])
    m.comprado[a - 1, 0] = True  # já estava comprada na virada: precisa comprar agora
    m.comprado[b - 1, 0] = True  # termina comprada: vende no fim
    m.comprado[b - 1, 1] = True  # esta só vende no fim
    eq = wf.valores_no_teste(m, [0, 1, 2], janela, TAXA, SLIP)
    entrar, sair = mtz.fatores_de_custo(TAXA, SLIP)
    assert eq[0] == pytest.approx([entrar, 1.0, 1.0])
    assert eq[-1] == pytest.approx([entrar * sair, sair, 1.0])


def test_sorteio_respeita_os_limites_da_etapa2():
    rng = np.random.default_rng(3)
    pares = np.array([0] * 10 + [1] * 10 + [2] * 2)
    tipos = np.array([0] * 5 + [1] * 5 + [2] * 5 + [3] * 5 + [4] * 2)
    for _ in range(200):
        escolha = wf._sortear(pares, tipos, quantas=5, por_par=2, por_estrategia=1, rng=rng)
        assert len(escolha) == 5 and len(set(escolha)) == 5
        assert max(np.bincount(pares[escolha])) <= 2 and max(np.bincount(tipos[escolha])) <= 1


def test_historico_curto_explica():
    m, _ = matriz_de_mentira(dias=200)
    with pytest.raises(ValueError, match="curto"):
        wf.rodar(m, GRADE, 12, 3, 10, 4, 2, TAXA, SLIP)
