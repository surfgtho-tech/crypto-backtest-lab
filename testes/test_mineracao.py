"""Testes da mineração (etapa 2): grade, período de treino, nota robusta e candidatas."""

import json

import numpy as np
import pandas as pd
import pytest

from robo import backtest as bt
from robo import mineracao
from robo.estrategias import ESTRATEGIAS
from sintetico import gerar_velas

PASSO_4H = 4 * 3_600_000
INICIO_2023 = 1_672_531_200_000

GRADE_PEQUENA = {
    "cruzamento_medias": {"media_rapida": [5, 10, 20], "media_lenta": [10, 30, 50], "filtro_tendencia": [0],
                          "stop_loss": [0, 0.08]},
    "rompimento": {"maxima_de": [10, 20], "minima_de": [5, 10], "stop_loss": [0]},
    "rsi_reversao": {"periodo": [14], "compra_abaixo": [30, 60], "vende_acima": [50, 70], "stop_loss": [0]},
}


def com_data(df):
    df = df.copy()
    df["data"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
    return df


def test_grade_so_tem_combinacoes_validas():
    lista = list(mineracao.combinacoes(GRADE_PEQUENA))
    medias = [p for f, p in lista if f == "cruzamento_medias"]
    assert all(p["media_rapida"] < p["media_lenta"] for p in medias)
    assert len(medias) == (3 + 2 + 2) * 2  # (5: 10,30,50 · 10: 30,50 · 20: 30,50) x 2 stops
    rsis = [p for f, p in lista if f == "rsi_reversao"]
    assert all(p["compra_abaixo"] < p["vende_acima"] for p in rsis) and len(rsis) == 3
    assert len(lista) == 14 + 4 + 3


def test_estrategia_inexistente_explica_o_erro():
    with pytest.raises(SystemExit) as erro:
        list(mineracao.combinacoes({"bola_de_cristal": {"x": [1]}}))
    assert "bola_de_cristal" in str(erro.value)


def test_periodo_de_treino_vai_ate_o_fim_do_dia():
    velas = com_data(gerar_velas(n=4000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023))
    treino = mineracao.periodo_de_treino(velas, "2024-06-30")
    assert treino["data"].max() == pd.Timestamp("2024-06-30 20:00", tz="UTC")  # última vela de 4h do dia
    assert len(treino) < len(velas)


def test_nota():
    assert mineracao.nota(0.30, -0.30) == pytest.approx(1.0)
    assert mineracao.nota(-0.10, -0.50) == pytest.approx(-0.2)
    assert mineracao.nota(0.05, 0.0) == pytest.approx(5.0)  # sem queda: divide por 1%, não por zero
    assert mineracao.nota(None, -0.2) is None


def test_minerar_bate_com_um_backtest_feito_direto():
    velas = com_data(gerar_velas(n=2500, semente=21))
    tabela = mineracao.minerar([("BTC/USDT", "4h", velas)], GRADE_PEQUENA, 1000, 0.001, 0.0005, minimo_operacoes=5)
    assert len(tabela) == 21
    linha = tabela[tabela["familia"] == "rompimento"].iloc[0]
    params = json.loads(linha["parametros"])
    entrada, saida, _ = ESTRATEGIAS["rompimento"](velas, **{k: v for k, v in params.items() if k != "stop_loss"})
    m = bt.metricas(bt.backtest(velas, entrada, saida, 1000, 0.001, 0.0005, params["stop_loss"]))
    assert linha["retorno"] == pytest.approx(m["retorno"])
    assert linha["operacoes"] == m["operacoes"]
    assert linha["poucas_operacoes"] == (m["operacoes"] < 5)


def test_mineracao_nao_usa_o_periodo_guardado():
    """Mexer nos preços DEPOIS do fim do treino não pode mudar nada na mineração."""
    velas = com_data(gerar_velas(n=4000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=13))
    mexido = velas.copy()
    depois = mexido["data"] >= pd.Timestamp("2024-07-01", tz="UTC")
    mexido.loc[depois, ["open", "high", "low", "close"]] *= 5.0
    resultados = []
    for v in (velas, mexido):
        treino = mineracao.periodo_de_treino(v, "2024-06-30")
        resultados.append(mineracao.minerar([("BTC/USDT", "4h", treino)], GRADE_PEQUENA, 1000, 0.001, 0.0005, 5))
    pd.testing.assert_frame_equal(resultados[0], resultados[1])


def tabela_de_mentira(notas, operacoes=30):
    """Uma grade 3 x 3 de médias com as notas dadas (linhas = média rápida)."""
    grade = {"cruzamento_medias": {"media_rapida": [5, 10, 20], "media_lenta": [30, 50, 100],
                                   "filtro_tendencia": [0], "stop_loss": [0]}}
    linhas = []
    for i, rapida in enumerate(grade["cruzamento_medias"]["media_rapida"]):
        for j, lenta in enumerate(grade["cruzamento_medias"]["media_lenta"]):
            params = {"media_rapida": rapida, "media_lenta": lenta, "filtro_tendencia": 0, "stop_loss": 0}
            linhas.append({"par": "BTC/USDT", "timeframe": "4h", "familia": "cruzamento_medias",
                           "parametros": json.dumps(params, sort_keys=True), "nota": notas[i][j],
                           "operacoes": operacoes, "poucas_operacoes": operacoes < 20})
    return pd.DataFrame(linhas), grade


def test_nota_robusta_derruba_o_pico_isolado():
    tabela, grade = tabela_de_mentira([[-0.5, -0.4, -0.5], [-0.3, 3.0, -0.4], [-0.5, -0.3, -0.5]])
    resultado = mineracao.nota_robusta(tabela, grade)
    centro = resultado.iloc[4]
    assert centro["nota"] == 3.0 and centro["vizinhas"] == 4
    assert centro["nota_robusta"] < 0          # mediana de 3.0 com quatro vizinhas negativas
    assert bool(centro["pico_isolado"])


def test_nota_robusta_mantem_o_plato():
    tabela, grade = tabela_de_mentira([[0.8, 0.9, 0.7], [0.9, 1.0, 0.8], [0.7, 0.9, 0.6]])
    centro = mineracao.nota_robusta(tabela, grade).iloc[4]
    assert centro["nota_robusta"] == pytest.approx(0.9)
    assert not bool(centro["pico_isolado"])


def test_poucas_operacoes_fica_sem_nota_robusta():
    tabela, grade = tabela_de_mentira([[1.0] * 3] * 3, operacoes=5)
    resultado = mineracao.nota_robusta(tabela, grade)
    assert resultado["nota_robusta"].isna().all()
    assert mineracao.escolher_candidatas(resultado).empty


def test_candidatas_respeitam_o_limite_por_par_e_por_estrategia():
    familias = ["cruzamento_medias", "rompimento", "rsi_reversao"]
    linhas = []
    for par in ("BTC/USDT", "ETH/USDT"):
        for k in range(6):
            linhas.append({"par": par, "familia": familias[k % 3], "parametros": "{}", "nota": 1.0,
                           "nota_robusta": 1.0 + k / 10 + (0.5 if par == "BTC/USDT" else 0)})
    tabela = pd.DataFrame(linhas)
    escolhidas = mineracao.escolher_candidatas(tabela, quantas=5, por_par=3)
    assert len(escolhidas) == 5
    assert (escolhidas["par"] == "BTC/USDT").sum() == 3
    assert escolhidas["nota_robusta"].iloc[0] == tabela["nota_robusta"].max()
    so_um_tipo = tabela.assign(familia="rsi_reversao")
    escolhidas = mineracao.escolher_candidatas(so_um_tipo, quantas=10, por_par=3, por_estrategia=2)
    assert escolhidas.groupby("par").size().tolist() == [2, 2]


def test_resumo_por_conjunto_conta_certo():
    velas = com_data(gerar_velas(n=2500, semente=21))
    tabela = mineracao.minerar([("BTC/USDT", "4h", velas), ("ETH/USDT", "4h", velas)], GRADE_PEQUENA,
                               1000, 0.001, 0.0005, minimo_operacoes=5)
    resumo = mineracao.resumo_por_conjunto(mineracao.nota_robusta(tabela, GRADE_PEQUENA))
    assert list(resumo["par"]) == ["BTC/USDT", "ETH/USDT"]
    assert (resumo["combinacoes"] == 21).all()
    btc = tabela[tabela["par"] == "BTC/USDT"]
    validas = btc[~btc["poucas_operacoes"]]
    assert resumo["lucraram"].iloc[0] == int((validas["retorno"] > 0).sum())
    assert np.isclose(resumo["nota_bh"].iloc[0], btc["nota_bh"].iloc[0])
