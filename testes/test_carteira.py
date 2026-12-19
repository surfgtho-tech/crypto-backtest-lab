"""Testes da carteira (etapa 4): ideias, a regra em cada moeda e a soma das fatias."""

import numpy as np
import pandas as pd
import pytest

from robo import backtest as bt
from robo import carteira, dados, funil, mineracao
from robo.estrategias import ESTRATEGIAS
from sintetico import gerar_velas
from test_dados import INICIO_2023, PASSO_4H

INICIO_2025 = 1_735_689_600_000  # 01/01/2025 00:00 UTC
REGRAS = {"lucrar": True, "ganhar_do_buy_hold": True, "queda_maxima": 0.35, "minimo_operacoes": 3,
          "melhor_que_acaso": 0.8}
PARAMETROS = {"media_rapida": 10, "media_lenta": 50, "filtro_tendencia": 200, "stop_loss": 0.05}


def diario(valores, inicio="2025-01-01"):
    return pd.Series(valores, index=pd.date_range(inicio, periods=len(valores), freq="D", tz="UTC"))


def velas_de_mentira(semente, n=6000):
    return dados.preparar(gerar_velas(n=n, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=semente))


# ---------------------------------------------------------------- ideias

def test_retornos_diarios_usam_o_fim_de_cada_dia():
    ts = np.array([0, 6, 12, 18, 24, 30, 36, 42], dtype=np.int64) * 3_600_000 + INICIO_2025  # de 6 em 6 horas
    r = carteira.retornos_diarios(ts, [100, 101, 102, 110, 111, 112, 113, 121])
    assert len(r) == 1 and r.iloc[0] == pytest.approx(121 / 110 - 1)


def test_sobreviventes_que_andam_juntas_viram_uma_ideia():
    rng = np.random.default_rng(1)
    a = rng.normal(0, 0.02, 200)
    itens = [{"nome": "a", "diario": diario(a)},
             {"nome": "a2", "diario": diario(a * 0.8 + rng.normal(0, 0.002, 200))},
             {"nome": "b", "diario": diario(rng.normal(0, 0.02, 200))}]
    ideias = carteira.juntar_em_ideias(itens, 0.7)
    assert [i["lider"]["nome"] for i in ideias] == ["a", "b"]  # a líder é a primeira (melhor nota no treino)
    (junta, corr), = ideias[0]["juntas"]
    assert junta["nome"] == "a2" and corr > 0.95
    assert ideias[1]["juntas"] == []


def test_o_limite_de_correlacao_decide_se_junta():
    rng = np.random.default_rng(2)
    a = rng.normal(0, 0.02, 200)
    itens = [{"diario": diario(a)}, {"diario": diario(a + rng.normal(0, 0.02, 200))}]
    c = carteira.correlacao(itens[0]["diario"], itens[1]["diario"])
    assert 0.5 < c < 0.9
    assert len(carteira.juntar_em_ideias(itens, c - 0.01)) == 1
    assert len(carteira.juntar_em_ideias(itens, c + 0.01)) == 2


def test_correlacao_sem_movimento_ou_com_poucos_dias_e_none():
    mexe = diario(np.random.default_rng(3).normal(0, 0.01, 100))
    assert carteira.correlacao(mexe, diario(np.zeros(100))) is None  # uma conta que nunca se mexeu
    assert carteira.correlacao(mexe.iloc[:10], mexe.iloc[:10]) is None  # menos de 20 dias juntos
    assert carteira.correlacao(mexe, mexe) == pytest.approx(1.0)
    assert carteira.correlacao(mexe, -mexe) == pytest.approx(-1.0)


# ---------------------------------------------------------------- a regra em cada moeda

def test_o_treino_bate_com_a_mineracao_da_etapa2():
    velas = velas_de_mentira(5)
    cand = {"par": "BTC/USDT", "timeframe": "4h", "familia": "cruzamento_medias", "parametros": PARAMETROS}
    treino = carteira.testar_no_treino(velas, cand, "2024-12-31", 1000.0, 0.001, 0.0005)
    tabela = mineracao.minerar([("BTC/USDT", "4h", mineracao.periodo_de_treino(velas, "2024-12-31"))],
                               {"cruzamento_medias": {k: [v] for k, v in PARAMETROS.items()}},
                               1000.0, 0.001, 0.0005, 5)
    linha = tabela.iloc[0]
    assert treino["retorno"] == pytest.approx(linha["retorno"])
    assert treino["nota"] == pytest.approx(linha["nota"])
    assert treino["operacoes"] == linha["operacoes"]


def test_a_regra_vai_para_cada_moeda_com_os_mesmos_numeros():
    velas = {(par, "4h"): velas_de_mentira(10 + k) for k, par in enumerate(["BTC/USDT", "ETH/USDT"])}
    regra = {"par": "ETH/USDT", "timeframe": "4h", "familia": "cruzamento_medias", "parametros": PARAMETROS,
             "descricao": "Médias 10/50 + filtro 200 · stop 5%"}
    inicio = funil.inicio_do_guardado("2024-12-31")
    resultados, pulados = carteira.testar_em_cada_moeda(regra, velas, ["BTC/USDT", "ETH/USDT", "SOL/USDT"], inicio,
                                                        "2024-12-31", 1000.0, 0.001, 0.0005, REGRAS, 20)
    assert [r["par"] for r in resultados] == ["BTC/USDT", "ETH/USDT"]
    assert pulados == [("SOL/USDT", "sem dados")]
    assert [r["propria"] for r in resultados] == [False, True]
    for r in resultados:
        assert r["candidata"]["parametros"] == PARAMETROS
        assert r["velas"]["data"].min() >= inicio  # só o período guardado
        assert r["candidata"]["treino"]["operacoes"] > 0
    # na moeda em que a regra foi escolhida, o resultado é exatamente o re-teste da etapa 3
    direto = funil.retestar({**regra, "treino": {"nota": None}}, velas[("ETH/USDT", "4h")], inicio,
                            1000.0, 0.001, 0.0005, REGRAS, 20)
    assert resultados[1]["m"]["final"] == direto["m"]["final"]
    assert resultados[1]["acaso"] == direto["acaso"]


# ---------------------------------------------------------------- a carteira

def resultado(horas, patrimonio, buy_hold, posicionado, capital=1000.0):
    ts = np.asarray(horas, dtype=np.int64) * 3_600_000 + INICIO_2025
    return bt.Resultado(ts, np.asarray(patrimonio, dtype=float), np.asarray(buy_hold, dtype=float),
                        np.asarray(posicionado, dtype=bool), [], capital, 0.0)


def fatia(res):
    return {"res": res, "m": {"final": float(res.patrimonio[-1]), "operacoes": 0, "taxas": 0.0}}


def test_a_carteira_soma_as_fatias_com_o_dinheiro_dividido():
    a = resultado([0, 4, 8, 12], [1000, 1100, 1200, 1300], [1000, 900, 800, 700], [False, True, True, False])
    b = resultado([4, 8, 12], [1000, 1000, 500], [1000, 1100, 1200], [False, True, False])  # começa uma vela depois
    c = carteira.montar_carteira([fatia(a), fatia(b)], 1000.0)
    assert c["peso"] == 0.5 and c["capital_por_fatia"] == 500
    # antes de b começar, a parte dele está parada no caixa
    assert c["patrimonio"].tolist() == pytest.approx([1000, 1050, 1100, 900])
    assert c["buy_hold"].tolist() == pytest.approx([1000, 950, 950, 950])
    assert c["investido"].tolist() == pytest.approx([0, 550, 1100, 0])
    assert c["contribuicoes"] == pytest.approx([150, -250])
    assert c["resumo"]["retorno"] == pytest.approx(-0.1)
    assert c["resumo"]["queda_maxima"] == pytest.approx(900 / 1100 - 1)
    assert sum(c["contribuicoes"]) == pytest.approx(c["resumo"]["lucro"])


def test_carteira_de_uma_fatia_e_a_propria_fatia():
    velas = velas_de_mentira(7, n=2000)
    entrada, saida, _ = ESTRATEGIAS["cruzamento_medias"](velas, media_rapida=10, media_lenta=30)
    res = bt.backtest(velas, entrada, saida, 1000.0, 0.001, 0.0005, 0.08)
    m = bt.metricas(res)
    c = carteira.montar_carteira([{"res": res, "m": m}], 1000.0)
    assert c["patrimonio"].tolist() == pytest.approx(res.patrimonio.tolist())
    assert c["resumo"]["retorno"] == pytest.approx(m["retorno"])
    assert c["resumo"]["queda_maxima"] == pytest.approx(m["queda_maxima"])
    assert c["resumo"]["investido_medio"] == pytest.approx(res.posicionado.mean(), abs=0.01)
    assert c["resumo_bh"]["retorno"] == pytest.approx(m["retorno_bh"])


def test_matriz_de_correlacao_e_simetrica():
    fatias = [fatia(resultado(np.arange(0, 24 * 60, 24), 1000 * np.cumprod(1 + r), np.full(60, 1000.0), np.ones(60)))
              for r in np.random.default_rng(4).normal(0, 0.02, (3, 60))]
    matriz, media = carteira.matriz_de_correlacao(fatias)
    assert all(matriz[i][i] == 1.0 for i in range(3))
    assert all(matriz[i][j] == matriz[j][i] for i in range(3) for j in range(3))
    assert media == pytest.approx(np.mean([matriz[0][1], matriz[0][2], matriz[1][2]]))
    _, media_bh = carteira.matriz_de_correlacao(fatias, "buy_hold")
    assert media_bh is None  # buy & hold parado: não dá para medir


# ---------------------------------------------------------------- frases

def _r(par, retorno, retorno_bh, propria=False):
    return {"par": par, "propria": propria, "m": {"retorno": retorno, "retorno_bh": retorno_bh}}


def _resumo(retorno, queda):
    return {"retorno": retorno, "queda_maxima": queda}


def test_observacoes_no_singular_e_no_plural():
    ideias = [{"lider": {"sobrevivente": {"par": "SOL/USDT"}}, "juntas": []}]
    cart = {"resumo": _resumo(0.1, -0.1), "resumo_bh": _resumo(-0.5, -0.6), "fatias": 2}
    uma = carteira.observacoes(cart, _resumo(0.6, -0.2),
                               [[_r("SOL/USDT", 0.6, -0.6, True), _r("BTC/USDT", -0.1, -0.5)]], ideias, 0.2)
    textos = " ".join(t for _, t in uma)
    assert "não lucrou na outra moeda (BTC/USDT)" in textos and "outras 1" not in textos
    assert "otimista" in textos  # rendeu menos que a melhor sozinha, que foi escolhida neste período
    assert "A queda máxima da carteira foi menor" in textos
    varias = carteira.observacoes(cart, _resumo(0.6, -0.2), [[_r("SOL/USDT", 0.6, -0.6, True),
                                                               _r("BTC/USDT", 0.1, -0.5), _r("ETH/USDT", 0.2, -0.5)]],
                                  ideias, 0.7)
    assert any("lucrou também nas outras 2 moedas" in t for _, t in varias)
    assert any(tipo == "atencao" and "andam muito juntas" in t for tipo, t in varias)
