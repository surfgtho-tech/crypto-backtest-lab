"""Teste de ponta a ponta da etapa 4: monta a carteira com sobreviventes conhecidas e confere tudo."""

import json
import re

import pytest

import etapa4
from test_etapa3 import REGRAS, configuracao_etapa3

META = {"corretora": "binance", "data_inicial": "2023-01-01", "fim_do_treino": "2024-12-31", "capital_inicial": 1000.0,
        "taxa": 0.001, "slippage": 0.0005, "combinacoes_testadas": 84, "inicio_do_guardado": "2025-01-01",
        "fim_do_guardado": "2026-08-09", "funil": REGRAS, "robos_aleatorios": 40}


def _sobrevivente(par, timeframe, familia, parametros, descricao, nota_robusta):
    return {"par": par, "timeframe": timeframe, "familia": familia, "parametros": parametros, "descricao": descricao,
            "treino": {"retorno": 0.5, "retorno_bh": 0.4, "queda_maxima": -0.2, "operacoes": 30, "nota": 1.0,
                       "nota_robusta": nota_robusta, "nota_bh": 0.8},
            "guardado": {"retorno": 0.1, "retorno_bh": -0.1, "queda_maxima": -0.1, "operacoes": 10, "nota": 0.5,
                         "nota_bh": -0.2, "acaso": 0.9}}


# duas versões da mesma ideia em BTC (só muda a média rápida) e uma ideia diferente em ETH
SOBREVIVENTES = [
    _sobrevivente("BTC/USDT", "4h", "cruzamento_medias",
                  {"media_rapida": 15, "media_lenta": 50, "filtro_tendencia": 200, "stop_loss": 0.05},
                  "Médias 15/50 + filtro 200 · stop 5%", 2.1),
    _sobrevivente("BTC/USDT", "4h", "cruzamento_medias",
                  {"media_rapida": 10, "media_lenta": 50, "filtro_tendencia": 200, "stop_loss": 0.05},
                  "Médias 10/50 + filtro 200 · stop 5%", 1.9),
    _sobrevivente("ETH/USDT", "1d", "rsi_reversao",
                  {"periodo": 14, "compra_abaixo": 30, "vende_acima": 60, "stop_loss": 0.08},
                  "RSI 14: compra < 30, vende > 60 · stop 8%", 1.2),
]


def configuracao_etapa4(**mudancas):
    base = dict(CORRELACAO_MESMA_IDEIA=0.70)
    base.update(mudancas)
    return configuracao_etapa3(**base)


def escrever_sobreviventes(pasta, sobreviventes=SOBREVIVENTES):
    caminho = pasta / "resultados" / "sobreviventes_etapa3.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps({"meta": META, "sobreviventes": sobreviventes}, ensure_ascii=False), encoding="utf-8")


def rodar(pasta, corretora, **mudancas):
    return etapa4.executar(configuracao_etapa4(**mudancas), pasta, offline=False, abrir=False,
                           criar_corretora=lambda nome: corretora)


def test_ponta_a_ponta(tmp_path, corretora_4h_1d):
    escrever_sobreviventes(tmp_path)
    r = rodar(tmp_path, corretora_4h_1d)
    ideias, por_ideia, cart = r["ideias"], r["por_ideia"], r["carteira"]

    # cada sobrevivente está em exatamente uma ideia; as duas versões de BTC viraram uma só
    nomes = ([i["lider"]["sobrevivente"]["descricao"] for i in ideias]
             + [j["sobrevivente"]["descricao"] for i in ideias for j, _ in i["juntas"]])
    assert sorted(nomes) == sorted(s["descricao"] for s in SOBREVIVENTES)
    assert len(ideias) == 2 and ideias[0]["lider"]["sobrevivente"]["descricao"].startswith("Médias 15/50")

    # cada ideia foi testada em todas as moedas, com os mesmos números
    for ideia, resultados in zip(ideias, por_ideia):
        assert [x["par"] for x in resultados] == ["BTC/USDT", "ETH/USDT"]
        assert all(x["candidata"]["parametros"] == ideia["lider"]["sobrevivente"]["parametros"] for x in resultados)
        assert sum(x["propria"] for x in resultados) == 1
        assert all(x["velas"]["data"].min().strftime("%Y-%m-%d") == "2025-01-01" for x in resultados)

    # o dinheiro é dividido igual, e a carteira começa com o capital
    n = sum(len(rs) for rs in por_ideia)
    assert cart["fatias"] == n == 4 and cart["capital_por_fatia"] == pytest.approx(250)
    assert cart["patrimonio"][0] == pytest.approx(1000)
    assert sum(cart["contribuicoes"]) == pytest.approx(cart["resumo"]["lucro"])

    # na moeda própria, a ideia dá o mesmo resultado que a etapa 3 daria
    lider = ideias[0]["lider"]
    propria = next(x for x in por_ideia[0] if x["propria"])
    assert propria["m"]["final"] == pytest.approx(lider["m"]["final"])
    assert r["so_a_melhor"]["retorno"] == pytest.approx(lider["m"]["retorno"])

    salvo = json.loads((tmp_path / "resultados" / "carteira_etapa4.json").read_text(encoding="utf-8"))
    assert len(salvo["fatias"]) == n and sum(f["peso"] for f in salvo["fatias"]) == pytest.approx(1)
    assert salvo["carteira"]["retorno"] == pytest.approx(cart["resumo"]["retorno"])
    assert salvo["ideias"][0]["juntas"][0]["descricao"].startswith("Médias 10/50")

    html = r["caminho"].read_text(encoding="utf-8")
    for secao in ['id="resumo"', 'id="ideias"', 'id="moedas"', 'id="meses"', 'id="correlacao"', 'id="M4"',
                  'id="glossario"']:
        assert secao in html
    assert "NaN" not in html and ">nan" not in html and "None" not in html
    bruto = re.search(r'id="dados-graficos">(.*?)</script>', html, re.S).group(1)
    dados = json.loads(bruto, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    assert {"CARTEIRA", "M1", "M2", "M3", "M4"} <= set(dados)
    assert [s["n"] for s in dados["CARTEIRA"]["pat"]["s"]][-1] == "Carteira"  # a carteira é desenhada por cima


def test_offline_da_o_mesmo_resultado(tmp_path, corretora_4h_1d):
    escrever_sobreviventes(tmp_path)
    online = rodar(tmp_path, corretora_4h_1d)
    offline = etapa4.executar(configuracao_etapa4(), tmp_path, offline=True, abrir=False)
    assert online["carteira"]["patrimonio"].tolist() == offline["carteira"]["patrimonio"].tolist()
    assert [x["acaso"] for rs in online["por_ideia"] for x in rs] == [x["acaso"] for rs in offline["por_ideia"] for x in rs]


def test_o_limite_de_correlacao_decide_quantas_ideias(tmp_path, corretora_4h_1d):
    escrever_sobreviventes(tmp_path)
    rodar(tmp_path, corretora_4h_1d)  # baixa os dados
    separadas = etapa4.executar(configuracao_etapa4(CORRELACAO_MESMA_IDEIA=1.0), tmp_path, offline=True, abrir=False)
    assert len(separadas["ideias"]) == 3 and separadas["carteira"]["fatias"] == 6


def test_pares_da_carteira(tmp_path, corretora_4h_1d):
    escrever_sobreviventes(tmp_path)
    r = rodar(tmp_path, corretora_4h_1d, PARES_DA_CARTEIRA=["ETH/USDT"])
    assert [x["par"] for rs in r["por_ideia"] for x in rs] == ["ETH/USDT", "ETH/USDT"]
    # a comparação continua sendo com a melhor sobrevivente na moeda dela (BTC), mesmo fora da carteira
    assert r["so_a_melhor"]["retorno"] == pytest.approx(r["ideias"][0]["lider"]["m"]["retorno"])


def test_sem_arquivo_roda_a_etapa3_antes(tmp_path, corretora_4h_1d, capsys):
    # com estes preços de mentira, nenhuma candidata sobrevive ao funil: a etapa 4 explica e para
    with pytest.raises(SystemExit) as erro:
        rodar(tmp_path, corretora_4h_1d)
    saida = capsys.readouterr().out
    assert "Vou rodar a etapa 3 primeiro" in saida and "Vou rodar a etapa 2 primeiro" in saida
    assert (tmp_path / "resultados" / "sobreviventes_etapa3.json").exists()
    assert "nenhuma sobrevivente" in str(erro.value)


def test_lista_vazia_de_sobreviventes_explica(tmp_path):
    escrever_sobreviventes(tmp_path, [])
    with pytest.raises(SystemExit) as erro:
        etapa4.executar(configuracao_etapa4(), tmp_path, offline=True, abrir=False)
    assert "nenhuma sobrevivente" in str(erro.value)


@pytest.mark.parametrize("mudanca, texto", [
    ({"CORRELACAO_MESMA_IDEIA": 1.5}, "CORRELACAO_MESMA_IDEIA"),
    ({"PARES_DA_CARTEIRA": ["BTCUSDT"]}, "PARES_DA_CARTEIRA"),
])
def test_config_invalida(tmp_path, mudanca, texto):
    with pytest.raises(SystemExit) as erro:
        etapa4.executar(configuracao_etapa4(**mudanca), tmp_path, offline=True, abrir=False)
    assert texto in str(erro.value)
