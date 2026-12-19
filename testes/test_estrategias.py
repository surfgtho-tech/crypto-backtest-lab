"""Testes das estratégias: cada sinal conferido em situações montadas à mão."""

import numpy as np
import pandas as pd
import pytest

from robo import estrategias as est
from sintetico import gerar_velas

HORA = 3_600_000


def velas_de(fecha, alta=None, baixa=None):
    fecha = np.asarray(fecha, dtype=float)
    alta = fecha.copy() if alta is None else np.asarray(alta, dtype=float)
    baixa = fecha.copy() if baixa is None else np.asarray(baixa, dtype=float)
    return pd.DataFrame({
        "timestamp": 1_700_000_000_000 + HORA * np.arange(len(fecha), dtype=np.int64),
        "open": fecha, "high": alta, "low": baixa, "close": fecha, "volume": 1.0,
    })


def test_rompimento_compra_acima_da_maxima_das_velas_anteriores():
    fecha = [10.0] * 30
    alta = [10.0] * 30
    fecha[25], alta[25] = 10.5, 12.0  # fechou acima da máxima ANTERIOR (10), mesmo com máxima própria 12
    entrada, saida, _ = est.rompimento(velas_de(fecha, alta), maxima_de=20, minima_de=5)
    assert entrada.tolist().index(True) == 25
    assert entrada.sum() == 1
    assert not saida.any()


def test_rompimento_vende_abaixo_da_minima_das_velas_anteriores():
    fecha = [10.0] * 30
    fecha[27] = 9.5
    entrada, saida, _ = est.rompimento(velas_de(fecha), maxima_de=20, minima_de=5)
    assert saida.tolist().index(True) == 27
    assert not entrada.any()


def rsi_na_mao(fecha, n):
    """RSI de Wilder escrito do jeito clássico, com laço, para comparar."""
    variacao = np.diff(fecha)
    ganho, perda = np.maximum(variacao, 0), np.maximum(-variacao, 0)
    resultado = [np.nan] * len(fecha)
    # mesma inicialização do ewm(alpha=1/n, adjust=False): começa no 1º valor e vai suavizando
    media_g, media_p = ganho[0], perda[0]
    for i in range(1, len(variacao)):
        media_g = media_g * (1 - 1 / n) + ganho[i] / n
        media_p = media_p * (1 - 1 / n) + perda[i] / n
        if i + 1 >= n:
            resultado[i + 1] = 100 - 100 / (1 + media_g / media_p) if media_p else 100.0
    return np.array(resultado)


def test_rsi_igual_a_conta_feita_na_mao():
    velas = gerar_velas(n=300, semente=9)
    calculado = est.rsi(velas, 14).to_numpy()
    esperado = rsi_na_mao(velas["close"].to_numpy(), 14)
    ok = ~np.isnan(esperado)
    np.testing.assert_allclose(calculado[ok], esperado[ok], rtol=1e-9)
    assert np.isnan(calculado[:14]).all()


def test_rsi_so_alta_vai_a_100_e_so_queda_vai_a_0():
    assert est.rsi(velas_de(np.arange(1, 60.0)), 14).iloc[-1] == pytest.approx(100)
    assert est.rsi(velas_de(np.arange(60, 1.0, -1)), 14).iloc[-1] == pytest.approx(0)


def test_rsi_reversao_compra_no_rsi_baixo_e_vende_no_alto():
    velas = gerar_velas(n=800, semente=4)
    entrada, saida, indicadores = est.rsi_reversao(velas, periodo=14, compra_abaixo=30, vende_acima=60)
    indice = est.rsi(velas, 14)
    assert entrada.any() and saida.any()
    assert (indice[entrada] < 30).all() and (indice[saida] > 60).all()
    assert indicadores == {}  # o RSI não é preço: não vai para o gráfico de preço


def test_filtro_de_tendencia_so_deixa_comprar_acima_da_media_longa():
    velas = gerar_velas(n=3000, semente=6)
    sem, _, _ = est.cruzamento_medias(velas, 10, 30)
    com, _, indicadores = est.cruzamento_medias(velas, 10, 30, filtro_tendencia=200)
    tendencia = est.ema(velas, 200)
    assert com.sum() < sem.sum()
    assert not (com & ~sem).any()                        # o filtro só tira compras, nunca cria
    assert (velas["close"][com] > tendencia[com]).all()  # e toda compra que sobrou está acima da média
    assert "Filtro de tendência (200)" in indicadores


@pytest.mark.parametrize("familia,params", [
    ("cruzamento_medias", {"media_rapida": 10, "media_lenta": 30, "filtro_tendencia": 200}),
    ("rompimento", {"maxima_de": 20, "minima_de": 10}),
    ("rsi_reversao", {"periodo": 14, "compra_abaixo": 30, "vende_acima": 60}),
])
def test_estrategias_nao_veem_o_futuro(familia, params):
    velas = gerar_velas(n=1500, semente=8)
    alterado = velas.copy()
    alterado.loc[1000:, ["open", "high", "low", "close"]] *= 0.3
    a = est.ESTRATEGIAS[familia](velas, **params)
    b = est.ESTRATEGIAS[familia](alterado, **params)
    for sinal_a, sinal_b in zip(a[:2], b[:2]):
        assert sinal_a.iloc[:1000].equals(sinal_b.iloc[:1000])


def test_cache_nao_muda_o_resultado():
    velas = gerar_velas(n=1000, semente=2)
    cache = {}
    for _ in range(2):  # a segunda volta usa o que ficou guardado
        com_cache = est.cruzamento_medias(velas, 15, 50, filtro_tendencia=200, cache=cache)
    sem_cache = est.cruzamento_medias(velas, 15, 50, filtro_tendencia=200)
    assert com_cache[0].equals(sem_cache[0]) and com_cache[1].equals(sem_cache[1])
    assert ("ema", 200) in cache


def test_descricoes_em_portugues():
    assert est.descrever("cruzamento_medias", {"media_rapida": 20, "media_lenta": 50, "filtro_tendencia": 200,
                                               "stop_loss": 0.08}) == "Médias 20/50 + filtro 200 · stop 8%"
    assert est.descrever("rompimento", {"maxima_de": 20, "minima_de": 10, "stop_loss": 0}) == "Rompimento 20/10 · sem stop"
    assert est.valida("cruzamento_medias", {"media_rapida": 50, "media_lenta": 20}) is False
    assert est.valida("rsi_reversao", {"compra_abaixo": 30, "vende_acima": 60}) is True
