"""Teste de ponta a ponta da etapa 7: universo, dados, contexto, as ideias da cesta e a auditoria da etapa 6."""

import json
import re
from types import SimpleNamespace

import pytest

import config
import etapa7
from cesta_falsa import corretoras
from contexto_falso import FundingFalso, baixar_falso

BUSCA_PEQUENA = {
    "forca_relativa": {"janela": [14, 28], "quantas": [2, 3], "tendencia": [0, 1], "contexto": ["nenhum", "vix", "funding"]},
    "explosao": {"volume": [2, 3], "rompimento": [20], "dias": [5], "contexto": ["nenhum", "vix", "funding"]},
}


def configuracao(**mudancas):
    base = {k: getattr(config, k) for k in dir(config) if k.isupper()}
    base.update(CORRETORAS=["binance"], TAMANHO_DO_UNIVERSO=6, BUSCA_ETAPA7=BUSCA_PEQUENA, WF_SORTEIOS=60,
                BOOTSTRAP_AMOSTRAS=200, MONTE_CARLO_CAMINHOS=1000)
    base.update(mudancas)
    return SimpleNamespace(**base)


def rodar(pasta, cfg=None, funding_falha=False, **kw):
    criar, pesquisa = kw.pop("corretoras", None) or corretoras()
    derivativos = (lambda nome: FundingFalso(pesquisa.agora, falhar=funding_falha))
    return etapa7.executar(cfg or configuracao(), pasta, abrir=False, criar_corretora=criar, baixar=baixar_falso,
                           criar_derivativos=derivativos, **kw)


def test_ponta_a_ponta(tmp_path, capsys):
    info, caminho = rodar(tmp_path)
    saida = capsys.readouterr().out
    assert "6 moedas, volume pela myokx (USDC), histórico pela binance: BTC, ETH, SOL, XRP, DOGE, ADA" in saida
    assert "SEMVELA" not in saida.split("6 moedas")[1].split("\n")[0]
    assert "CESTA 1d" not in saida and "o próximo bloco" not in saida
    sv, wf = info["sv"], info["wf"]
    assert sv["testadas"] == 2 * 2 * 2 * 3 + 2 * 3 and len(wf["janelas"]) >= 15
    assert info["meta"]["moedas"] == ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA"]
    assert all("guardado" in c for c in sv["candidatas"])
    salvo = json.loads((tmp_path / "resultados" / "estrategias_etapa7.json").read_text(encoding="utf-8"))
    assert [m["moeda"] for m in salvo["universo"]] == info["meta"]["moedas"]
    assert salvo["universo"][0]["par_operacao"] == "BTC/USDC" and salvo["universo"][0]["par_pesquisa"] == "BTC/USDT"
    assert salvo["escolhidas_agora"] and all("descricao" in x for x in salvo["escolhidas_agora"])
    assert salvo["limites_para_disjuntores"]["queda_1_em_20_anos"] <= 0
    html = caminho.read_text(encoding="utf-8")
    for secao in ['id="resumo"', 'id="universo"', 'id="sorte"', 'id="dados-novos"', 'id="risco"']:
        assert secao in html
    assert "NaN" not in html and "None" not in html and "Etapa 7" in html and "CESTA 1d" not in html
    dados = json.loads(re.search(r'id="dados-graficos">(.*?)</script>', html, re.S).group(1))
    assert [s["n"] for s in dados["WF"]["wf"]["s"]][0] == "Cesta das moedas em partes iguais"


def test_offline_repete_o_resultado(tmp_path):
    online, _ = rodar(tmp_path)
    offline, _ = etapa7.executar(configuracao(), tmp_path, offline=True, abrir=False)
    assert online["meta"]["moedas"] == offline["meta"]["moedas"]
    assert online["sv"]["spa"]["p"] == offline["sv"]["spa"]["p"]
    assert online["wf"]["metodo"] == offline["wf"]["metodo"] and online["mc"] == offline["mc"]


def test_moeda_com_pouco_historico_fica_de_fora(tmp_path, capsys):
    cfg = configuracao(TAMANHO_DO_UNIVERSO=8, MINIMO_DIAS_DE_HISTORICO=1300)
    info, _ = rodar(tmp_path, cfg)
    assert "AVAX" not in info["meta"]["moedas"] and "AVAX: só" in capsys.readouterr().out


def test_sem_funding_as_combinacoes_com_esse_freio_ficam_de_fora(tmp_path, capsys):
    info, caminho = rodar(tmp_path, funding_falha=True)
    assert info["meta"]["freios_sem_dados"] == ["funding"]
    assert info["sv"]["testadas"] == 2 * 2 * 2 * 2 + 2 * 2  # só "nenhum" e "vix"
    assert "freio funding: sem dados" in capsys.readouterr().out
    assert "Ficaram de fora os freios sem dados: funding" in caminho.read_text(encoding="utf-8")


def test_universo_pelo_plano_b(tmp_path, capsys):
    info, _ = rodar(tmp_path, corretoras=corretoras(falhar_operacao=True))
    assert len(info["meta"]["moedas"]) == 6 and "Usei o volume da binance" in capsys.readouterr().out


@pytest.mark.parametrize("mudanca, texto", [
    ({"TAMANHO_DO_UNIVERSO": 1}, "TAMANHO_DO_UNIVERSO"),
    ({"MINIMO_DIAS_DE_HISTORICO": 5}, "MINIMO_DIAS_DE_HISTORICO"),
    ({"SLIPPAGE_ETAPA7": 0.5}, "SLIPPAGE_ETAPA7"),
    ({"DATA_INICIAL_ETAPA7": "ontem"}, "DATA_INICIAL_ETAPA7"),
    ({"BUSCA_ETAPA7": {"forca_relativa": {"janela": [], "quantas": [3], "tendencia": [0], "contexto": ["nenhum"]}}},
     "BUSCA_ETAPA7"),
    ({"WF_SORTEIOS": 1}, "WF_SORTEIOS"),
])
def test_config_invalida(tmp_path, mudanca, texto):
    with pytest.raises(SystemExit) as erro:
        etapa7.executar(configuracao(**mudanca), tmp_path, offline=True, abrir=False)
    assert texto in str(erro.value)


def test_offline_sem_universo_explica(tmp_path):
    with pytest.raises(SystemExit, match="Rode uma vez sem --offline"):
        etapa7.executar(configuracao(), tmp_path, offline=True, abrir=False)
