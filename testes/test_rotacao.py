"""Testes das estratégias de cesta da etapa 7: força relativa, explosão, custos, freios e nada de olhar o futuro."""

import json

import numpy as np
import pandas as pd
import pytest

from robo import matriz as mtz
from robo import rotacao as rt
from sintetico import gerar_velas

DIA = rt.DIA
INICIO = int(pd.Timestamp("2021-01-04", tz="UTC").value // 1_000_000)  # uma segunda-feira
TAXA, SLIP = 0.001, 0.002
SEM_FREIO = None


def velas(precos, volumes=None, inicio=INICIO, minimas=None, aberturas=None):
    precos = np.asarray(precos, dtype=float)
    n = len(precos)
    return pd.DataFrame({
        "timestamp": inicio + DIA * np.arange(n, dtype=np.int64),
        "open": precos if aberturas is None else np.asarray(aberturas, float),
        "high": precos,
        "low": precos if minimas is None else np.asarray(minimas, float),
        "close": precos,
        "volume": np.full(n, 100.0) if volumes is None else np.asarray(volumes, float),
    })


def rodar(cesta, familia, p, freio=SEM_FREIO, capital=1000.0):
    prep = rt._Preparo(cesta)
    freio = np.zeros(len(cesta.dias), dtype=bool) if freio is None else freio
    return rt.simular(prep, familia, {"contexto": "nenhum", **p}, freio, capital, TAXA, SLIP)


def test_montar_cesta_alinha_as_datas():
    a = velas(np.arange(1, 41))
    b = velas(np.arange(1, 31), inicio=INICIO + 5 * DIA)
    c = rt.montar_cesta({"A": a, "B": b})
    assert c.moedas == ["A", "B"] and c.dias[0] == INICIO and len(c.dias) == 35  # B acaba no dia 34
    assert np.isnan(c.fecha[:5, 1]).all() and c.fecha[5, 1] == 1 and c.fecha[34, 0] == 35
    with pytest.raises(ValueError):
        rt.montar_cesta({})


def test_mercado_da_cesta_em_partes_iguais():
    c = rt.montar_cesta({"A": velas([10, 11, 12.1]), "B": velas([20, 18, 18])})
    assert c.mercado() == pytest.approx([0.0, (0.10 - 0.10) / 2, (0.10 + 0.0) / 2])


def test_forca_relativa_compra_a_que_mais_subiu_na_segunda():
    n = 120
    c = rt.montar_cesta({"SOBE": velas(100 * 1.01 ** np.arange(n)), "PARADA": velas(np.full(n, 100.0)),
                         "CAI": velas(100 * 0.99 ** np.arange(n))})
    valores, investido, comprado, compras, _ = rodar(c, "forca_relativa", {"janela": 7, "quantas": 1, "tendencia": 0})
    primeira = int(compras[0])
    assert primeira >= 51 and ((c.dias[primeira] // DIA + 3) % 7) == 0  # numa segunda, depois de ter histórico
    assert (investido[primeira:] > 0.99).all() and comprado[primeira:].all() and not comprado[:primeira].any()
    assert valores[-1] > 1000 * 1.01 ** (n - primeira - 2)  # ficou na que subiu


def test_custos_de_entrada_feitos_a_mao():
    c = rt.montar_cesta({"A": velas(np.full(80, 100.0))})
    valores, _, _, compras, _ = rodar(c, "forca_relativa", {"janela": 7, "quantas": 1, "tendencia": 0})
    k = int(compras[0])
    assert valores[k] == pytest.approx(1000 * (1 - TAXA) / (1 + SLIP))
    assert (valores[:k] == 1000).all() and len(compras) == 1  # depois, sem ajuste: abaixo da tolerância


def test_nada_de_olhar_o_futuro():
    moedas = {f"M{k}": gerar_velas(n=400, passo_ms=DIA, inicio_ms=INICIO, semente=k) for k in range(5)}
    for familia, p in (("forca_relativa", {"janela": 14, "quantas": 2, "tendencia": 1}),
                       ("explosao", {"volume": 1.5, "rompimento": 20, "dias": 5})):
        antes = rodar(rt.montar_cesta(moedas), familia, p)[0]
        mexido = {m: v.copy() for m, v in moedas.items()}
        for v in mexido.values():
            depois_do_dia = v.index >= 250
            v.loc[depois_do_dia, ["open", "high", "low", "close"]] *= 3.0  # um futuro maluco
            v.loc[depois_do_dia, "volume"] *= 10
        depois = rodar(rt.montar_cesta(mexido), familia, p)[0]
        assert depois[:250] == pytest.approx(antes[:250])  # o fechamento do dia 249 não depende do dia 250


def test_freio_manda_a_forca_relativa_para_o_caixa():
    n = 120
    c = rt.montar_cesta({"SOBE": velas(100 * 1.01 ** np.arange(n)), "PARADA": velas(np.full(n, 100.0))})
    freio = np.zeros(n, dtype=bool)
    sem = rodar(c, "forca_relativa", {"janela": 7, "quantas": 1, "tendencia": 0}, freio)
    freio[80:] = True  # a partir do dia 80, o contexto manda sair
    com = rodar(c, "forca_relativa", {"janela": 7, "quantas": 1, "tendencia": 0}, freio)
    saiu = next(t for t in range(81, n) if not com[2][t])
    assert ((c.dias[saiu] // DIA + 3) % 7) == 0 and saiu <= 88  # vende na segunda seguinte
    assert com[1][saiu:].max() == 0 and com[0][-1] < sem[0][-1]
    tudo = rodar(c, "forca_relativa", {"janela": 7, "quantas": 1, "tendencia": 0}, np.ones(n, dtype=bool))
    assert (tudo[0] == 1000).all() and not tudo[2].any()


def test_tendencia_so_fica_com_quem_esta_acima_da_media():
    n = 140
    cai = np.r_[np.full(70, 100.0), 100 * 0.99 ** np.arange(1, n - 69)]
    c = rt.montar_cesta({"CAI": velas(cai)})
    sem_tendencia = rodar(c, "forca_relativa", {"janela": 7, "quantas": 1, "tendencia": 0})
    com_tendencia = rodar(c, "forca_relativa", {"janela": 7, "quantas": 1, "tendencia": 1})
    assert sem_tendencia[2][-1] and not com_tendencia[2][-10:].any()  # abaixo da média de 50: fica em caixa


def _disparo(n=120, dia=90, alta=1.3, volume=5.0, minimas=None):
    precos = np.full(n, 100.0)
    precos[dia:] = 100 * alta
    vol = np.full(n, 100.0)
    vol[dia] = 100 * volume
    return velas(precos, vol, minimas=minimas)


def test_explosao_compra_no_dia_seguinte_e_sai_pelo_tempo():
    c = rt.montar_cesta({"A": _disparo(), "CALMA": velas(np.full(120, 50.0))})
    valores, investido, comprado, compras, operacoes = rodar(c, "explosao", {"volume": 3, "rompimento": 20, "dias": 5})
    assert list(compras) == [91]  # disparou no fechamento do dia 90, comprou na abertura do 91
    assert comprado[91:96].all() and not comprado[96:].any()  # vende na abertura do dia 96
    gasto = 1000 / rt.POSICOES_EXPLOSAO
    qtd = gasto * (1 - TAXA) / (130 * (1 + SLIP))
    esperado = 1000 - gasto + qtd * 130 * (1 - SLIP) * (1 - TAXA)
    assert valores[-1] == pytest.approx(esperado) and operacoes == 1


def test_explosao_sem_volume_nao_compra():
    c = rt.montar_cesta({"A": _disparo(volume=1.5)})
    assert len(rodar(c, "explosao", {"volume": 3, "rompimento": 20, "dias": 5})[3]) == 0


def test_explosao_stop_pela_minima():
    minimas = np.full(120, 100.0)
    minimas[90:] = 130
    minimas[93] = 100  # três dias depois da compra, a mínima passa do stop de 10%
    c = rt.montar_cesta({"A": _disparo(minimas=minimas)})
    valores, _, comprado, compras, _ = rodar(c, "explosao", {"volume": 3, "rompimento": 20, "dias": 10})
    assert list(compras) == [91] and comprado[92] and not comprado[93]
    gasto = 1000 / rt.POSICOES_EXPLOSAO
    entrada = 130 * (1 + SLIP)
    qtd = gasto * (1 - TAXA) / entrada
    stop = entrada * (1 - rt.STOP_EXPLOSAO)
    assert valores[-1] == pytest.approx(1000 - gasto + qtd * stop * (1 - SLIP) * (1 - TAXA))


def test_freios_so_com_o_que_ja_foi_publicado():
    c = rt.montar_cesta({"A": velas(np.full(60, 100.0))})
    dias = pd.to_datetime(c.dias, unit="ms", utc=True)
    vix = pd.DataFrame({"data": dias, "valor": np.where(np.arange(60) == 20, 40.0, 15.0)})
    dolar = pd.DataFrame({"data": dias, "valor": np.r_[np.full(30, 100.0), np.full(30, 105.0)]})
    funding = pd.DataFrame({"data": dias, "valor": np.where(np.arange(60) == 40, 0.001, 0.0001)})
    f = rt.freios(c, {"vix": vix, "dolar": dolar, "funding": funding}, 30, 0.02, 0.0005, atraso_dolar=10)
    assert list(np.flatnonzero(f["vix"])) == [21]  # o VIX do dia 20 só vale no dia 21
    assert f["dolar"][39] == False and f["dolar"][40]  # noqa: E712 — subiu no dia 30, conta 10 dias depois
    assert list(np.flatnonzero(f["funding"])) == [40]  # o funding vale no próprio dia
    assert not f["nenhum"].any()
    assert set(rt.freios(c, {"vix": None, "dolar": None, "funding": None}, 30, 0.02, 0.0005)) == {"nenhum"}


def test_matriz_da_cesta_deixa_de_fora_freio_sem_dados():
    moedas = {f"M{k}": gerar_velas(n=300, passo_ms=DIA, inicio_ms=INICIO, semente=20 + k) for k in range(4)}
    c = rt.montar_cesta(moedas)
    busca = {"forca_relativa": {"janela": [7, 14], "quantas": [2], "tendencia": [0], "contexto": ["nenhum", "vix"]},
             "explosao": {"volume": [2], "rompimento": [20], "dias": [5], "contexto": ["nenhum", "vix"]}}
    m, faltando = rt.matriz_da_cesta(c, busca, {"nenhum": np.zeros(len(c.dias), dtype=bool)}, 1000.0, TAXA, SLIP)
    assert faltando == ["vix"] and len(m.combos) == 3 and m.retornos.shape == (len(c.dias), 3)
    assert set(m.combos["par"]) == {"CESTA"} and list(m.mercado) == ["CESTA"]
    tabela = mtz.medir(m, 0, len(c.dias), 1)
    assert tabela["operacoes"].min() >= 1 and json.loads(m.combos.loc[0, "parametros"])["janela"] == 7
    assert np.cumprod(1 + m.retornos[:, 0])[-1] == pytest.approx(
        rodar(c, "forca_relativa", {"janela": 7, "quantas": 2, "tendencia": 0})[0][-1] / 1000)


def test_combinacoes_e_nomes():
    assert len(list(rt.combinacoes({"forca_relativa": {"janela": [7, 14], "quantas": [3], "tendencia": [0, 1],
                                                         "contexto": ["nenhum"]}}))) == 4
    with pytest.raises(SystemExit, match="não existe"):
        list(rt.combinacoes({"martingale": {"x": [1]}}))
    with pytest.raises(SystemExit, match="freio"):
        list(rt.combinacoes({"explosao": {"volume": [2], "rompimento": [20], "dias": [5], "contexto": ["lua"]}}))
    assert rt.descrever("forca_relativa", {"janela": 28, "quantas": 3, "tendencia": 1, "contexto": "vix"}) == \
        "Força relativa 28 dias · top 3 + tendência · freio VIX"
    assert rt.descrever("explosao", {"volume": 2, "rompimento": 55, "dias": 10, "contexto": "nenhum"}) == \
        "Explosão: volume 2× e máxima de 55 dias · sai em 10 dias"
