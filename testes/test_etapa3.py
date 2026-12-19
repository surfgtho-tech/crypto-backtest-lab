"""Teste de ponta a ponta da etapa 3: mina (etapa 2) e depois re-testa no período guardado."""

import json
import re

import pytest

import etapa2
import etapa3
from test_etapa2 import configuracao_etapa2

REGRAS = {"lucrar": True, "ganhar_do_buy_hold": True, "queda_maxima": 0.35, "minimo_operacoes": 3,
          "melhor_que_acaso": 0.8}


def configuracao_etapa3(**mudancas):
    base = dict(FUNIL=REGRAS, ROBOS_ALEATORIOS=40)
    base.update(mudancas)
    return configuracao_etapa2(**base)


def minerar_antes(tmp_path, corretora_4h_1d):
    etapa2.executar(configuracao_etapa3(), tmp_path, offline=False, abrir=False, criar_corretora=lambda n: corretora_4h_1d)


def test_ponta_a_ponta(tmp_path, corretora_4h_1d):
    minerar_antes(tmp_path, corretora_4h_1d)
    resultados, etapas, caminho = etapa3.executar(configuracao_etapa3(), tmp_path, offline=False, abrir=False,
                                                  criar_corretora=lambda n: corretora_4h_1d)
    candidatas = json.loads((tmp_path / "resultados" / "candidatas_etapa2.json").read_text(encoding="utf-8"))
    assert len(resultados) == len(candidatas["candidatas"]) > 0
    contagens = [n for _, n in etapas]
    assert contagens[0] == len(resultados) and contagens == sorted(contagens, reverse=True)

    for r in resultados:  # nada antes do período guardado entrou no teste
        assert r["velas"]["data"].min().strftime("%Y-%m-%d") == "2025-01-01"
        assert r["sobreviveu"] == all(r["checks"].values())

    salvo = json.loads((tmp_path / "resultados" / "sobreviventes_etapa3.json").read_text(encoding="utf-8"))
    assert salvo["meta"]["inicio_do_guardado"] == "2025-01-01"
    assert len(salvo["sobreviventes"]) == sum(r["sobreviveu"] for r in resultados) == contagens[-1]

    html = caminho.read_text(encoding="utf-8")
    for secao in ['id="funil"', 'id="comparacao"', 'id="C1"', 'id="glossario"']:
        assert secao in html
    assert "NaN" not in html and ">nan" not in html and "None" not in html
    bruto = re.search(r'id="dados-graficos">(.*?)</script>', html, re.S).group(1)
    dados = json.loads(bruto, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    assert {f"C{k}" for k in range(1, len(resultados) + 1)} <= set(dados)


def test_offline_da_o_mesmo_resultado(tmp_path, corretora_4h_1d):
    minerar_antes(tmp_path, corretora_4h_1d)
    online, _, _ = etapa3.executar(configuracao_etapa3(), tmp_path, offline=False, abrir=False,
                                   criar_corretora=lambda n: corretora_4h_1d)
    offline, _, _ = etapa3.executar(configuracao_etapa3(), tmp_path, offline=True, abrir=False)
    assert [r["m"]["final"] for r in online] == [r["m"]["final"] for r in offline]
    assert [r["acaso"] for r in online] == [r["acaso"] for r in offline]


def test_sem_candidatas_roda_a_etapa2_antes(tmp_path, corretora_4h_1d, capsys):
    resultados, _, _ = etapa3.executar(configuracao_etapa3(), tmp_path, offline=False, abrir=False,
                                       criar_corretora=lambda n: corretora_4h_1d)
    assert "Vou rodar a etapa 2 primeiro" in capsys.readouterr().out
    assert (tmp_path / "resultados" / "candidatas_etapa2.json").exists()
    assert (tmp_path / "resultados" / "relatorio_etapa2.html").exists()
    assert len(resultados) > 0


def test_sem_candidatas_e_sem_dados_explica_o_problema(tmp_path):
    with pytest.raises(SystemExit) as erro:
        etapa3.executar(configuracao_etapa3(), tmp_path, offline=True, abrir=False)
    assert "dados" in str(erro.value)


def test_usa_o_fim_do_treino_da_etapa2_mesmo_se_o_config_mudar(tmp_path, corretora_4h_1d, capsys):
    minerar_antes(tmp_path, corretora_4h_1d)
    resultados, _, _ = etapa3.executar(configuracao_etapa3(FIM_DO_TREINO="2025-06-30"), tmp_path, offline=True,
                                       abrir=False)
    assert "Vou usar 2024-12-31" in capsys.readouterr().out
    assert resultados[0]["velas"]["data"].min().strftime("%Y-%m-%d") == "2025-01-01"


def test_criterio_inexistente_no_config(tmp_path):
    with pytest.raises(SystemExit) as erro:
        etapa3.executar(configuracao_etapa3(FUNIL={"bola_de_cristal": True}), tmp_path, offline=True, abrir=False)
    assert "bola_de_cristal" in str(erro.value)
