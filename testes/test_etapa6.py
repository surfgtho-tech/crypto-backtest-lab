"""Teste de ponta a ponta da etapa 6: roda as etapas que faltam, a matriz, os testes de sorte, o walk-forward,
o Monte Carlo, e confere o relatório e os números salvos para os próximos blocos."""

import json
import re

import pytest

import etapa6
from test_etapa4 import configuracao_etapa4

RAPIDO = dict(WF_SORTEIOS=60, BOOTSTRAP_AMOSTRAS=200, MONTE_CARLO_CAMINHOS=1000)


def configuracao(**mudancas):
    return configuracao_etapa4(**{**RAPIDO, **mudancas})


def rodar(pasta, corretora, **kw):
    return etapa6.executar(configuracao(), pasta, abrir=False, criar_corretora=lambda nome: corretora, **kw)


def _dados_do_html(html):
    bruto = re.search(r'id="dados-graficos">(.*?)</script>', html, re.S).group(1)
    return json.loads(bruto, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))


def test_ponta_a_ponta_a_partir_do_zero(tmp_path, corretora_4h_1d, capsys):
    info, caminho = rodar(tmp_path, corretora_4h_1d)
    saida = capsys.readouterr().out
    assert "Vou rodar a etapa 2 primeiro" in saida and "Vou rodar a etapa 3 primeiro" in saida
    assert "Confiança estatística:" in saida and "dia a dia..." in saida
    assert ". dia a dia" not in saida and " de o " not in saida  # milhar com ponto sem estragar as frases

    sv, wf, mc = info["sv"], info["wf"], info["mc"]
    assert sv["testadas"] == 21 * 2 * 2 and 2 <= sv["validas"] <= sv["testadas"]
    assert 1 <= sv["independentes"] <= sv["validas"]
    assert sv["candidatas"] and all(c["dsr"] is None or c["dsr"] <= c["psr"] + 1e-12 for c in sv["candidatas"])
    assert 0 <= sv["spa"]["p"] <= 1 and 0 <= sv["spa"]["p_white"] <= 1
    assert len(wf["janelas"]) >= 8 and 0 <= wf["melhor_que_sorteio"] <= 1
    assert mc["caminhos"] == 1000 and mc["queda"]["p5"] <= mc["queda"]["p50"] <= 0
    assert len(info["checklist"]) == 5 and all(s in ("ok", "problema") for _, s, _ in info["checklist"])

    salvo = json.loads((tmp_path / "resultados" / "estatistica_etapa6.json").read_text(encoding="utf-8"))
    assert salvo["confianca"] == sum(1 for _, s, _ in info["checklist"] if s == "ok")
    assert salvo["limites_para_disjuntores"]["queda_1_em_20_anos"] == pytest.approx(mc["queda"]["p5"])
    assert salvo["limites_para_disjuntores"]["limite_do_config"] == pytest.approx(-0.35)
    assert len(salvo["walk_forward"]["janelas"]) == len(wf["janelas"]) and "curva" not in salvo["walk_forward"]

    html = caminho.read_text(encoding="utf-8")
    for secao in ['id="resumo"', 'id="sorte"', 'id="dados-novos"', 'id="risco"', 'id="glossario"']:
        assert secao in html
    assert "NaN" not in html and ">nan" not in html and "None" not in html and "inf%" not in html
    dados = _dados_do_html(html)
    assert [s["n"] for s in dados["WF"]["wf"]["s"]] == ["Buy & hold das moedas", "Escolher pela nota (o método)"]
    assert html.count('class="faixa"') == 4


def test_rodar_de_novo_offline_da_o_mesmo_resultado(tmp_path, corretora_4h_1d):
    online, _ = rodar(tmp_path, corretora_4h_1d)
    offline, _ = etapa6.executar(configuracao(), tmp_path, offline=True, abrir=False)
    for chave in ("p", "p_white", "estatistica"):
        assert online["sv"]["spa"][chave] == offline["sv"]["spa"][chave]
    assert online["wf"]["metodo"] == offline["wf"]["metodo"]
    assert online["wf"]["melhor_que_sorteio"] == offline["wf"]["melhor_que_sorteio"]
    assert online["mc"] == offline["mc"]


def test_sem_sobreviventes_o_monte_carlo_usa_o_walk_forward(tmp_path, corretora_4h_1d):
    rodar(tmp_path, corretora_4h_1d)
    caminho = tmp_path / "resultados" / "sobreviventes_etapa3.json"
    salvo = json.loads(caminho.read_text(encoding="utf-8"))
    caminho.write_text(json.dumps({**salvo, "sobreviventes": []}), encoding="utf-8")
    (tmp_path / "resultados" / "carteira_etapa4.json").unlink(missing_ok=True)
    info, _ = etapa6.executar(configuracao(), tmp_path, offline=True, abrir=False)
    assert info["fonte_mc"].startswith("do método do walk-forward")
    assert not any(c["sobrevivente"] for c in info["sv"]["candidatas"])


@pytest.mark.parametrize("mudanca, texto", [
    ({"WF_TREINO_MESES": 1}, "WF_TREINO_MESES"),
    ({"WF_TESTE_MESES": 0}, "WF_TESTE_MESES"),
    ({"WF_SORTEIOS": 10}, "WF_SORTEIOS"),
    ({"WF_MELHOR_QUE_SORTEIO": 1.2}, "WF_MELHOR_QUE_SORTEIO"),
    ({"BOOTSTRAP_AMOSTRAS": 50}, "BOOTSTRAP_AMOSTRAS"),
    ({"BOOTSTRAP_BLOCO_DIAS": 0}, "BOOTSTRAP_BLOCO_DIAS"),
    ({"MONTE_CARLO_CAMINHOS": 10}, "MONTE_CARLO_CAMINHOS"),
    ({"CONFIANCA_MINIMA": 1.0}, "CONFIANCA_MINIMA"),
])
def test_config_invalida(tmp_path, mudanca, texto):
    with pytest.raises(SystemExit) as erro:
        etapa6.executar(configuracao(**mudanca), tmp_path, offline=True, abrir=False)
    assert texto in str(erro.value)


def test_offline_sem_nada_explica(tmp_path):
    with pytest.raises(SystemExit) as erro:
        etapa6.executar(configuracao(), tmp_path, offline=True, abrir=False)
    assert "dados" in str(erro.value)
