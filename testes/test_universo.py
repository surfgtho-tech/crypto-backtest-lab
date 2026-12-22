"""Testes do universo da etapa 7 e do funding do bitcoin."""

from types import SimpleNamespace

import pandas as pd
import pytest

from cesta_falsa import OperacaoFalsa, PesquisaFalsa, historicos_diarios, INICIO_2021, DIA
from contexto_falso import FundingFalso
from robo import contexto, universo


def cfg(**kw):
    base = dict(CORRETORA_DE_OPERACAO="myokx", MOEDA_DE_COTACAO="USDC", FORA_DO_UNIVERSO=universo.FORA_PADRAO,
                CORRETORAS=["binance"])
    base.update(kw)
    return SimpleNamespace(**base)


def test_ranking_deixa_de_fora_stablecoin_contrato_mercado_desligado_e_outra_cotacao():
    ex = OperacaoFalsa({"BTC": 5e9, "ETH": 3e9, "SOL": 3e9, "DOGE": 1e8})
    lista = universo.ranking(ex, "USDC", universo.FORA_PADRAO)
    assert [m for m, _ in lista] == ["BTC", "ETH", "SOL", "DOGE"]  # empate em volume: ordem alfabética
    assert lista[0] == ("BTC", 5e9)


def test_plano_b_quando_a_corretora_de_operacao_nao_responde(capsys):
    historicos = historicos_diarios(moedas=["BTC", "ETH"], dias=100, curtas=())
    pesquisa = PesquisaFalsa(historicos, INICIO_2021 + 101 * DIA, {"BTC": 2.0, "ETH": 3.0})
    operacao = OperacaoFalsa({"BTC": 1.0}, falhar=True)
    lista, fonte = universo.escolher(cfg(), lambda nome: operacao if nome == "myokx" else pesquisa)
    assert [m for m, _ in lista] == ["ETH", "BTC"] and fonte == "binance (USDT)"
    assert "não respondeu" in capsys.readouterr().out


def test_nenhuma_corretora_responde():
    def criar(nome):
        raise ConnectionError("sem internet")
    with pytest.raises(SystemExit, match="Nenhuma corretora"):
        universo.escolher(cfg(), criar)


def test_salvar_e_carregar(tmp_path):
    caminho = tmp_path / "resultados" / "universo.json"
    universo.salvar(caminho, [{"moeda": "BTC"}], "myokx (USDC)")
    salvo = universo.carregar(caminho)
    assert salvo["moedas"] == [{"moeda": "BTC"}] and salvo["fonte"] == "myokx (USDC)" and salvo["escolhido_em"]
    assert universo.carregar(tmp_path / "nada.json") is None


def test_funding_por_dia_faz_a_media_dos_tres_do_dia():
    eventos = [{"timestamp": INICIO_2021 + h * 3_600_000, "fundingRate": r}
               for h, r in ((0, 0.0001), (8, 0.0002), (16, 0.0003), (24, 0.001))]
    df = contexto.funding_por_dia(eventos + [{"timestamp": None, "fundingRate": 1.0}])
    assert list(df["valor"]) == pytest.approx([0.0002, 0.001])
    assert df["data"].iloc[0] == pd.Timestamp("2021-01-01", tz="UTC")
    with pytest.raises(ValueError):
        contexto.funding_por_dia([])


def test_baixar_funding_em_lotes():
    agora = INICIO_2021 + 400 * DIA
    ex = FundingFalso(agora, limite=200)
    eventos = contexto.baixar_funding(ex, INICIO_2021, limite=200)
    stamps = [e["timestamp"] for e in eventos]
    assert stamps[0] == INICIO_2021 and stamps == sorted(set(stamps)) and ex.pedidos >= 6
    assert stamps[-1] >= agora - 8 * 3_600_000


def test_obter_funding_tenta_a_proxima_e_guarda(tmp_path):
    agora = INICIO_2021 + 100 * DIA
    tentadas = []

    def criar(nome):
        tentadas.append(nome)
        return FundingFalso(agora, falhar=(nome == "binanceusdm"))

    df, como = contexto.obter_funding(str(tmp_path), criar=criar, desde="2021-01-01")
    assert tentadas[:2] == ["binanceusdm", "bybit"] and "bybit" in como and len(df) >= 99
    offline, como_off = contexto.obter_funding(str(tmp_path), offline=True)
    pd.testing.assert_frame_equal(df, offline)
    assert como_off == "dados salvos"
    vazio, frase = contexto.obter_funding(str(tmp_path / "outra"), criar=lambda n: FundingFalso(agora, falhar=True))
    assert vazio is None and "não consegui baixar" in frase


def test_vix_e_dolar_do_fred(tmp_path):
    from contexto_falso import baixar_falso
    vix, _ = contexto.obter("vix", str(tmp_path), baixar=baixar_falso)
    dolar, _ = contexto.obter("dolar", str(tmp_path), baixar=baixar_falso)
    assert 0 < vix["valor"].min() and vix["valor"].max() > 30  # o VIX de mentira passa de 30 às vezes
    assert 100 < dolar["valor"].mean() < 140
