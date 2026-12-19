"""Teste de ponta a ponta da etapa 2: baixa duas velas, minera, salva candidatas e relatório."""

import json
import re

import pandas as pd
import pytest

import etapa2
from test_etapa1 import configuracao
from test_mineracao import GRADE_PEQUENA



def configuracao_etapa2(**mudancas):
    base = dict(FIM_DO_TREINO="2024-12-31", TIMEFRAMES_ETAPA2=["4h", "1d"], BUSCA=GRADE_PEQUENA,
                MINIMO_OPERACOES=5, CANDIDATAS=4, CANDIDATAS_POR_PAR=2)
    base.update(mudancas)
    return configuracao(**base)


def test_ponta_a_ponta(tmp_path, corretora_4h_1d):
    tabela, candidatas, caminho = etapa2.executar(
        configuracao_etapa2(), tmp_path, offline=False, abrir=False, criar_corretora=lambda nome: corretora_4h_1d)
    assert len(tabela) == 21 * 2 * 2  # combinações x pares x velas
    assert set(tabela["timeframe"]) == {"4h", "1d"}
    # nada do período guardado entrou na mineração
    assert pd.to_datetime(tabela["fim"].max(), unit="ms", utc=True) < pd.Timestamp("2025-01-01", tz="UTC")

    salvo = json.loads((tmp_path / "resultados" / "candidatas_etapa2.json").read_text(encoding="utf-8"))
    assert salvo["meta"]["fim_do_treino"] == "2024-12-31"
    assert len(salvo["candidatas"]) == len(candidatas) <= 4
    for c in salvo["candidatas"]:
        assert c["treino"]["nota_robusta"] > 0 and c["treino"]["operacoes"] >= 5
    por_par = pd.Series([c["par"] for c in salvo["candidatas"]]).value_counts()
    assert (por_par <= 2).all()

    html = caminho.read_text(encoding="utf-8")
    for secao in ('id="resumo"', 'id="candidatas"', 'id="ranking"', 'id="mapas"', 'id="glossario"'):
        assert secao in html
    assert "NaN" not in html and ">nan" not in html and "None" not in html
    assert len(re.findall(r'class="mapa"', html)) == 2

    csv = pd.read_csv(tmp_path / "resultados" / "mineracao_etapa2.csv")
    assert len(csv) == len(tabela)


def test_offline_da_o_mesmo_resultado(tmp_path, corretora_4h_1d):
    cfg = configuracao_etapa2()
    online, _, _ = etapa2.executar(cfg, tmp_path, offline=False, abrir=False, criar_corretora=lambda nome: corretora_4h_1d)
    offline, _, _ = etapa2.executar(cfg, tmp_path, offline=True, abrir=False)
    pd.testing.assert_frame_equal(online.reset_index(drop=True), offline.reset_index(drop=True))


def test_treino_curto_demais_explica_o_problema(tmp_path):
    with pytest.raises(SystemExit) as erro:
        etapa2.executar(configuracao_etapa2(FIM_DO_TREINO="2023-03-01"), tmp_path, offline=True, abrir=False)
    assert "FIM_DO_TREINO" in str(erro.value)
