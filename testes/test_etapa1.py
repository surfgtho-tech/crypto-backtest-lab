"""Teste de ponta a ponta: baixa (de uma corretora de mentira), testa, gera o relatório."""

import json
import re
from types import SimpleNamespace

import pandas as pd
import pytest

import etapa1
from robo.formato import pct
from sintetico import gerar_velas
from test_dados import INICIO_2023, PASSO_4H, CorretoraFalsa, agora_na_vela


def configuracao(**mudancas):
    base = dict(
        CORRETORAS=["binance"], PARES=["BTC/USDT", "ETH/USDT"], TIMEFRAME="4h", DATA_INICIAL="2023-01-01",
        CAPITAL_INICIAL=1000.0, TAXA=0.001, SLIPPAGE=0.0005,
        ESTRATEGIA={"nome": "cruzamento_medias", "media_rapida": 20, "media_lenta": 50, "stop_loss": 0.08},
    )
    base.update(mudancas)
    return SimpleNamespace(**base)


@pytest.fixture
def corretora():
    historicos = {
        "BTC/USDT": gerar_velas(n=4000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, preco_inicial=16500, semente=11),
        "ETH/USDT": gerar_velas(n=4000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, preco_inicial=1200, semente=12),
    }
    return CorretoraFalsa(historicos, agora=agora_na_vela(historicos["BTC/USDT"], 3900))


def dados_do_relatorio(html):
    bruto = re.search(r'<script type="application/json" id="dados-graficos">(.*?)</script>', html, re.S).group(1)

    def proibido(valor):
        raise ValueError(f"valor inválido no JSON: {valor}")

    return json.loads(bruto, parse_constant=proibido)


def test_ponta_a_ponta(tmp_path, corretora):
    resultados, total, caminho = etapa1.executar(
        configuracao(), tmp_path, offline=False, abrir=False, criar_corretora=lambda nome: corretora)
    html = caminho.read_text(encoding="utf-8")
    assert len(resultados) == 2
    assert 'id="BTCUSDT"' in html and 'id="ETHUSDT"' in html and 'id="resumo"' in html
    assert pct(total["retorno"]) in html  # o número grande do resumo
    assert "NaN" not in html and ">nan" not in html and "None" not in html
    dados = dados_do_relatorio(html)
    assert set(dados) == {"_meta", "BTCUSDT", "ETHUSDT", "TOTAL"}
    for par in ("BTCUSDT", "ETHUSDT"):
        d = dados[par]
        assert len(d["pat"]["m"]) == len(d["pat"]["e"]) == len(d["pat"]["b"]) <= 1602
        assert d["pat"]["m"] == sorted(d["pat"]["m"]) and d["pat"]["m"][0] == 0
        assert len(d["preco"]["m"]) == 200
        assert all(0 <= mk["i"] < 200 for mk in d["preco"]["marcas"])
    ops = pd.read_csv(tmp_path / "resultados" / "operacoes_BTCUSDT.csv")
    assert len(ops) == resultados[0]["m"]["operacoes"] > 0
    assert ops["lucro_usdt"].sum() == pytest.approx(resultados[0]["m"]["lucro"], abs=0.01)


def test_offline_da_o_mesmo_resultado(tmp_path, corretora, capsys):
    cfg = configuracao()
    online, _, _ = etapa1.executar(cfg, tmp_path, offline=False, abrir=False, criar_corretora=lambda nome: corretora)
    offline, _, _ = etapa1.executar(cfg, tmp_path, offline=True, abrir=False)
    assert [r["m"]["final"] for r in online] == [r["m"]["final"] for r in offline]
    assert "Todos juntos" in capsys.readouterr().out


def test_configuracao_errada_explica_o_problema(tmp_path):
    with pytest.raises(SystemExit) as erro:
        etapa1.executar(configuracao(TAXA=0.1, DATA_INICIAL="01/01/2023"), tmp_path, offline=True, abrir=False)
    assert "TAXA" in str(erro.value) and "DATA_INICIAL" in str(erro.value)


def test_media_rapida_maior_que_a_lenta(tmp_path, corretora):
    cfg = configuracao(ESTRATEGIA={"nome": "cruzamento_medias", "media_rapida": 60, "media_lenta": 50, "stop_loss": 0})
    with pytest.raises(SystemExit) as erro:
        etapa1.executar(cfg, tmp_path, offline=False, abrir=False, criar_corretora=lambda nome: corretora)
    assert "media_rapida" in str(erro.value)
