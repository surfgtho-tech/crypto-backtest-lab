"""Do alvo às ordens: o mesmo que o radar anuncia, vendas antes de compras, tolerância, mínimos e disjuntores."""

import pytest

from cesta_falsa import historicos_diarios
from robo import execucao, radar, rotacao
from test_radar import EXPLOSAO, FORCA, ate, sem_freio

DIA = 86_400_000


@pytest.fixture(scope="module")
def velas():
    return {par.split("/")[0]: v for par, v in historicos_diarios(dias=700, curtas=()).items()}


def test_o_alvo_bate_com_o_radar(velas):
    dias = rotacao.montar_cesta(velas).dias
    conferidos = 0
    for dia in dias[300:-1:9]:
        hoje = ate(velas, int(dia))
        prep = rotacao._Preparo(hoje)
        for e in (FORCA, EXPLOSAO):
            s = radar.sinais_da_cesta(hoje, sem_freio(hoje), [e], 1000.0, 0.001, 0.002)[0]
            alvo, stops = execucao.pesos_da_estrategia(prep, e, sem_freio(hoje)["nenhum"], 1000.0, 0.001, 0.002)
            assert set(alvo) == (set(s["tem"]) - set(s["vende"])) | set(s["compra"]), (dia, e["familia"])
            if e["familia"] == "explosao":
                assert {m for m, _, _ in stops} == set(alvo) and all(w > 0 for _, _, w in stops)
                assert all(w == pytest.approx(0.2) for m, p, w in stops if p is None)  # compra nova: 1/5
            else:
                assert not stops and sum(alvo.values()) <= 1 + 1e-9
            conferidos += bool(alvo)
    assert conferidos > 20


def test_partes_iguais_e_freio_sem_dados(velas):
    hoje = ate(velas, int(rotacao.montar_cesta(velas).dias[-1]))
    so_forca, _, _ = execucao.alvo_da_conta(hoje, sem_freio(hoje), [FORCA], 1000.0, 0.001, 0.002)
    com_vix = {**EXPLOSAO, "parametros": {**EXPLOSAO["parametros"], "contexto": "vix"}}
    metade, _, fora = execucao.alvo_da_conta(hoje, sem_freio(hoje), [FORCA, com_vix], 1000.0, 0.001, 0.002)
    assert fora == [EXPLOSAO["descricao"]]
    assert metade == pytest.approx({m: w / 2 for m, w in so_forca.items()})
    alvo, stops = execucao.com_tamanho({"BTC": 0.5, "SOL": 0.5}, [("SOL", 10.0, 0.5)], {"SOL": 0.4})
    assert alvo == {"BTC": 0.5, "SOL": pytest.approx(0.2)} and stops == [("SOL", 10.0, pytest.approx(0.2))]


def conta_com(posicoes=None, caixa=1000.0, alvo=None):
    c = execucao.nova_conta(1000.0, 0)
    c.update(posicoes=dict(posicoes or {}), caixa=caixa, alvo=dict(alvo or {}))
    return c


def test_decide_uma_vez_por_fechamento_e_poe_o_stop_da_compra_nova():
    c = conta_com()
    assert execucao.decidir(c, {"SOL": 0.2}, [("SOL", None, 0.2), ("XRP", 1.5, 0.1)], 10 * DIA, {"SOL": 100.0, "XRP": 2.0})
    assert c["pendente"] and c["stops"] == [{"moeda": "SOL", "preco": pytest.approx(90.0), "peso": 0.2},
                                            {"moeda": "XRP", "preco": 1.5, "peso": 0.1}]
    c["pendente"] = False
    assert not execucao.decidir(c, {"BTC": 1.0}, [], 10 * DIA, {}) and c["alvo"] == {"SOL": 0.2}
    assert execucao.decidir(c, {"BTC": 1.0}, [], 11 * DIA, {}) and c["alvo"] == {"BTC": 1.0}


def test_stop_que_bate_tira_aquela_parte():
    c = conta_com(alvo={"SOL": 0.5})
    c["stops"] = [{"moeda": "SOL", "preco": 90.0, "peso": 0.2}]
    assert execucao.conferir_stops(c, {"SOL": 91.0}) == [] and not c["pendente"]
    assert len(execucao.conferir_stops(c, {"SOL": 89.0})) == 1
    assert c["alvo"]["SOL"] == pytest.approx(0.3) and not c["stops"] and c["pendente"]


def test_ordens_vendas_antes_tolerancia_e_minimos():
    precos = {"BTC": 100.0, "SOL": 10.0, "XRP": 1.0, "ADA": 1.0}
    c = conta_com({"BTC": 4.0, "XRP": 3.0}, caixa=597.0, alvo={"BTC": 0.2, "SOL": 0.3, "ADA": 0.005})
    vendas, compras = execucao.ordens(c, precos, "normal", 0.02, {"SOL": (5.0, 0.0)})
    assert [(v["moeda"], round(v["valor"], 6)) for v in vendas] == [("BTC", 200.0), ("XRP", 3.0)]  # XRP sai inteira
    assert [x["moeda"] for x in compras] == ["SOL"]  # ADA (0,5% da conta) fica abaixo da tolerância
    assert compras[0]["valor"] == pytest.approx(300.0)
    pobre = conta_com({"BTC": 1.0}, caixa=50.0, alvo={"BTC": 0.1, "SOL": 0.6})
    _, compras = execucao.ordens(pobre, precos, "normal", 0.02, {})
    assert compras[0]["valor"] == pytest.approx(50.0 * execucao.MARGEM)  # o caixa não dá: compra o que dá
    _, nada = execucao.ordens(conta_com(caixa=3.0, alvo={"SOL": 1.0}), precos, "normal", 0.0, {"SOL": (5.0, 0.0)})
    assert nada == []  # abaixo do mínimo da corretora


def test_pausa_so_troca_com_o_mesmo_dinheiro_e_parado_so_vende():
    precos = {"BTC": 100.0, "SOL": 10.0}
    c = conta_com({"BTC": 3.0}, caixa=700.0, alvo={"SOL": 0.5})
    vendas, compras = execucao.ordens(c, precos, "pausado", 0.02, {})
    assert [v["moeda"] for v in vendas] == ["BTC"] and compras == []  # antes das vendas, não há dinheiro "trocado"
    _, compras = execucao.ordens(c, precos, "pausado", 0.02, {}, vendido=300.0)
    assert compras[0]["valor"] == pytest.approx(300.0 * execucao.MARGEM)  # o caixa de 700 não entra
    vendas, compras = execucao.ordens(c, precos, "parado", 0.02, {}, vendido=300.0)
    assert [v["moeda"] for v in vendas] == ["BTC"] and vendas[0]["quantidade"] == 3.0 and compras == []


def test_registrar_com_a_taxa_em_cada_moeda():
    c = conta_com(caixa=1000.0)
    compra = {"moeda": "SOL", "lado": "compra", "valor": 100.0, "quantidade": 10.0}
    r = execucao.registrar(c, compra, {"quantidade": 9.9, "preco": 10.1, "valor": 100.0, "taxa": 0.0099,
                                       "moeda_da_taxa": "SOL", "id": "1"}, 5, 10.0)
    assert c["posicoes"]["SOL"] == pytest.approx(9.9 - 0.0099) and c["caixa"] == pytest.approx(900.0)
    assert r["slippage"] == pytest.approx(0.01) and r["situacao"] == "executada"
    venda = {"moeda": "SOL", "lado": "venda", "valor": 99.0, "quantidade": c["posicoes"]["SOL"]}
    r = execucao.registrar(c, venda, {"quantidade": c["posicoes"]["SOL"], "preco": 9.9, "valor": 97.92, "taxa": 0.098,
                                      "moeda_da_taxa": "USDC", "id": "2"}, 6, 10.0)
    assert "SOL" not in c["posicoes"] and c["caixa"] == pytest.approx(900 + 97.92 - 0.098)
    assert r["slippage"] == pytest.approx(10 / 9.9 - 1)
    execucao.recusada(c, venda, "51008", 7)
    assert [o["situacao"] for o in c["ordens"]] == ["executada", "executada", "recusada"]


def test_conferir_saldos_acredita_na_corretora():
    c = conta_com({"SOL": 2.0, "BTC": 1.0}, caixa=500.0)
    avisos = execucao.conferir_saldos(c, {"SOL": 1.5, "USDC": 400.0}, 9)
    assert len(avisos) == 3 and c["posicoes"] == {"SOL": 1.5} and c["caixa"] == 400.0
    assert execucao.conferir_saldos(c, {"SOL": 1.5, "USDC": 400.0, "BTC": 9.0}, 10) == []
    assert execucao.valor_da_conta(c, {"SOL": 10.0}) == pytest.approx(415.0)


def test_poeira_depois_de_vender_tudo():
    c = conta_com({"ADA": 7e-07, "SOL": 3.0})
    assert execucao.limpar_poeira(c, "ADA", 0.3, (5.0, 1e-6)) == 7e-07
    assert c["posicoes"] == {"SOL": 3.0} and c["poeira"] == {"ADA": 7e-07}
    assert execucao.limpar_poeira(c, "SOL", 10.0, (5.0, 1e-6)) == 0.0 and c["posicoes"] == {"SOL": 3.0}
    vendas, _ = execucao.ordens(conta_com({"SOL": 3.0}), {"SOL": 10.0}, "parado", 0.02, {})
    assert vendas[0]["tudo"] is True
