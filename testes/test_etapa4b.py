"""Teste de ponta a ponta da etapa 4b: filtros de sentimento e macro na carteira da etapa 4."""

import json
import re

import pytest

import etapa4b
from contexto_falso import baixar_falso
from test_etapa4 import configuracao_etapa4, escrever_sobreviventes


def configuracao(**mudancas):
    return configuracao_etapa4(FILTROS_DE_MENTIRA=40, **mudancas)


def rodar(pasta, corretora, baixar=baixar_falso, **mudancas):
    return etapa4b.executar(configuracao(**mudancas), pasta, offline=False, abrir=False,
                            criar_corretora=lambda nome: corretora, baixar=baixar)


def test_ponta_a_ponta(tmp_path, corretora_4h_1d, capsys):
    escrever_sobreviventes(tmp_path)
    r = rodar(tmp_path, corretora_4h_1d)
    assert "Vou rodar a etapa 4 primeiro" in capsys.readouterr().out  # a carteira ainda não existia
    assert [t["filtro"]["id"] for t in r["testados"]] == ["ganancia", "medo", "btc", "nasdaq"]

    # a carteira sem filtro é exatamente a da etapa 4
    salvo4 = json.loads((tmp_path / "resultados" / "carteira_etapa4.json").read_text(encoding="utf-8"))
    assert r["base"]["guardado"]["resumo"]["retorno"] == pytest.approx(salvo4["carteira"]["retorno"])
    for t in r["testados"]:
        assert set(t["checks"]) == {"ajuda_no_treino", "ajuda_no_guardado", "melhor_que_acaso"}
        assert t["passou"] == all(t["checks"].values())
        assert 0 <= t["dias_bloqueados"] <= 1 and len(t["mentiras"]) == 40

    salvo = json.loads((tmp_path / "resultados" / "filtros_etapa4b.json").read_text(encoding="utf-8"))
    assert [f["id"] for f in salvo["filtros"]] == ["ganancia", "medo", "btc", "nasdaq"]
    assert salvo["escolhido"] == (r["escolhido"]["filtro"]["id"] if r["escolhido"] else None)
    assert len(salvo["fatias"]) == len(salvo4["fatias"])

    html = r["caminho"].read_text(encoding="utf-8")
    for secao in ['id="resumo"', 'id="F1"', 'id="F4"', 'id="glossario"']:
        assert secao in html
    assert "NaN" not in html and ">nan" not in html and "None" not in html
    bruto = re.search(r'id="dados-graficos">(.*?)</script>', html, re.S).group(1)
    dados = json.loads(bruto, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    assert {"CARTEIRA", "F1", "F2", "F3", "F4"} <= set(dados)
    assert dados["F1"]["contexto"]["faixa"] == [0, 100]  # o índice vai de 0 a 100
    assert [s["n"] for s in dados["CARTEIRA"]["guardado"]["s"]][0] == "Sem filtro"


def test_offline_da_o_mesmo_resultado(tmp_path, corretora_4h_1d):
    escrever_sobreviventes(tmp_path)
    online = rodar(tmp_path, corretora_4h_1d)
    offline = etapa4b.executar(configuracao(), tmp_path, offline=True, abrir=False)
    for a, b in zip(online["testados"], offline["testados"]):
        assert a["guardado"]["patrimonio"].tolist() == b["guardado"]["patrimonio"].tolist()
        assert a["acaso"] == b["acaso"]


def test_sem_o_sentimento_os_filtros_dele_ficam_de_fora(tmp_path, corretora_4h_1d, capsys):
    escrever_sobreviventes(tmp_path)

    def so_o_fred(url):
        if "alternative.me" in url:
            raise ConnectionError("fora do ar")
        return baixar_falso(url)

    r = rodar(tmp_path, corretora_4h_1d, baixar=so_o_fred)
    assert [t["filtro"]["id"] for t in r["testados"]] == ["btc", "nasdaq"]
    saida = capsys.readouterr().out
    assert "Medo e Ganância: não consegui baixar" in saida and "fica de fora" in saida


@pytest.mark.parametrize("mudanca, texto", [
    ({"GANANCIA_EXTREMA": 120}, "GANANCIA_EXTREMA"),
    ({"MEDO_EXTREMO": 80}, "MEDO_EXTREMO"),
    ({"MEDIA_DA_TENDENCIA": 5}, "MEDIA_DA_TENDENCIA"),
    ({"FILTROS_DE_MENTIRA": 3}, "FILTROS_DE_MENTIRA"),
    ({"FILTRO_MELHOR_QUE_ACASO": 1.5}, "FILTRO_MELHOR_QUE_ACASO"),
])
def test_config_invalida(tmp_path, mudanca, texto):
    with pytest.raises(SystemExit) as erro:
        etapa4b.executar(configuracao_etapa4(**mudanca), tmp_path, offline=True, abrir=False)
    assert texto in str(erro.value)
