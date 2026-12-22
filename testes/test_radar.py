"""O radar: o que ele diz que a estratégia faz amanhã tem que ser o que o backtest faz amanhã."""

from datetime import datetime

import numpy as np
import pytest

from cesta_falsa import historicos_diarios
from robo import radar, rotacao

DIA = 86_400_000
FORCA = {"familia": "forca_relativa", "parametros": {"janela": 14, "quantas": 3, "tendencia": 0, "contexto": "nenhum"},
         "descricao": "Força relativa 14 dias · top 3"}
EXPLOSAO = {"familia": "explosao", "parametros": {"volume": 2, "rompimento": 20, "dias": 5, "contexto": "nenhum"},
            "descricao": "Explosão: volume 2× e máxima de 20 dias · sai em 5 dias"}


@pytest.fixture(scope="module")
def velas():
    return {par.split("/")[0]: v for par, v in historicos_diarios(dias=700, curtas=()).items()}


def ate(velas, dia_ms):
    return rotacao.montar_cesta({m: v[v["timestamp"] <= dia_ms].reset_index(drop=True) for m, v in velas.items()})


def sem_freio(cesta):
    return {"nenhum": np.zeros(len(cesta.dias), dtype=bool)}


def estado_no_fim(cesta, e):
    estado = {}
    rotacao.simular(rotacao._Preparo(cesta), e["familia"], e["parametros"], sem_freio(cesta)["nenhum"], 1000.0,
                    0.001, 0.002, estado)
    return estado


def _tem(cesta, estado):
    return {cesta.moedas[j] for j in np.flatnonzero(estado["qtd"] > 0)}


def test_forca_relativa_amanha_e_o_que_o_backtest_faz(velas):
    dias = rotacao.montar_cesta(velas).dias
    domingos = [int(d) for d in dias[300:-1] if (d // DIA + 3) % 7 == 6]
    conferidos = 0
    for domingo in domingos:
        hoje = ate(velas, domingo)
        s = radar.sinais_da_cesta(hoje, sem_freio(hoje), [FORCA], 1000.0, 0.001, 0.002)[0]
        amanha = ate(velas, domingo + DIA)
        depois = _tem(amanha, estado_no_fim(amanha, FORCA))
        assert set(s["compra"]) == depois - set(s["tem"]), domingo
        assert set(s["vende"]) == set(s["tem"]) - depois, domingo
        assert s["revisao"] == domingo + 7 * DIA and s["executa"] == domingo + DIA
        conferidos += bool(s["compra"] or s["vende"])
    assert conferidos >= 5  # a conferência valeu para semanas com troca de moedas


def test_forca_relativa_fora_do_domingo_espera_a_revisao(velas):
    dias = rotacao.montar_cesta(velas).dias
    quarta = next(int(d) for d in dias[400:] if (d // DIA + 3) % 7 == 2)
    hoje = ate(velas, quarta)
    s = radar.sinais_da_cesta(hoje, sem_freio(hoje), [FORCA], 1000.0, 0.001, 0.002)[0]
    assert not s["compra"] and not s["vende"] and s["tem"]
    assert s["revisao"] == quarta + 4 * DIA  # o domingo seguinte
    assert "próxima revisão no fechamento de domingo" in radar.descrever(s)


def test_explosao_amanha_e_o_que_o_backtest_faz(velas):
    dias = rotacao.montar_cesta(velas).dias
    compras = vendas = 0
    for dia in dias[200:-1]:
        hoje = ate(velas, int(dia))
        s = radar.sinais_da_cesta(hoje, sem_freio(hoje), [EXPLOSAO], 1000.0, 0.001, 0.002)[0]
        if not (s["compra"] or s["vende"]):
            continue
        amanha = ate(velas, int(dia) + DIA)
        e = estado_no_fim(amanha, EXPLOSAO)
        entraram_amanha = {amanha.moedas[j] for j, (d, _) in e["posicoes"].items() if d == len(amanha.dias) - 1}
        assert set(s["vende"]).isdisjoint(_tem(amanha, e))  # saíram pelo tempo
        # compraram (podem ter saído no stop no mesmo dia, mas aí não ficam na conta nem como posição)
        stop_no_dia = {m for m in s["compra"] if m not in entraram_amanha}
        assert stop_no_dia.isdisjoint(_tem(amanha, e))
        assert entraram_amanha <= set(s["compra"])
        compras += len(s["compra"])
        vendas += len(s["vende"])
        if compras >= 6 and vendas >= 4:
            break
    assert compras >= 6 and vendas >= 4


def test_stops_da_explosao_sao_os_da_conta(velas):
    dias = rotacao.montar_cesta(velas).dias
    for dia in dias[300:]:
        hoje = ate(velas, int(dia))
        s = radar.sinais_da_cesta(hoje, sem_freio(hoje), [EXPLOSAO], 1000.0, 0.001, 0.002)[0]
        if s["stops"]:
            assert set(s["stops"]) <= set(s["tem"])
            assert all(v > 0 for v in s["stops"].values())
            return
    pytest.fail("nenhuma posição aberta da explosão no período")


def test_estrategia_com_freio_sem_dados_fica_de_fora(velas):
    hoje = ate(velas, int(rotacao.montar_cesta(velas).dias[-1]))
    com_vix = {**FORCA, "parametros": {**FORCA["parametros"], "contexto": "vix"}}
    assert radar.sinais_da_cesta(hoje, sem_freio(hoje), [com_vix, FORCA], 1000.0, 0.001, 0.002)[0]["estrategia"] == \
        FORCA["descricao"]


def test_freio_ligado_aparece_na_frase(velas):
    hoje = ate(velas, int(rotacao.montar_cesta(velas).dias[-1]))
    freios = {"nenhum": np.zeros(len(hoje.dias), dtype=bool), "vix": np.ones(len(hoje.dias), dtype=bool)}
    com_vix = {**EXPLOSAO, "parametros": {**EXPLOSAO["parametros"], "contexto": "vix"}}
    s = radar.sinais_da_cesta(hoje, freios, [com_vix], 1000.0, 0.001, 0.002)[0]
    assert s["freio"] == "VIX" and not s["compra"] and "freio VIX ligado" in radar.descrever(s)


def _sinal(**kw):
    base = {"origem": "cesta", "estrategia": "Força relativa 14 dias · top 3", "familia": "forca_relativa",
            "chave": "CESTA|1d|x", "chance": None, "tem": {}, "compra": [], "vende": [], "stops": {},
            "revisao": None, "fechou": 0, "executa": DIA * 20000, "freio": None}
    base.update(kw)
    return base


def test_descrever_cobre_os_casos():
    data = "04/10/2024"
    assert radar.descrever(_sinal()) == "em caixa"
    assert radar.descrever(_sinal(tem={"BTC": 0.5, "SOL": 0.5})) == "comprado em BTC, SOL"
    assert radar.descrever(_sinal(tem={"BTC": 0.5, "SOL": 0.5}, compra=["ETH"], vende=["SOL"])) == \
        f"compra ETH e vende SOL na abertura de {data}; segue com BTC"
    assert radar.descrever(_sinal(tem={"SOL": 1.0}, vende=["SOL"])) == f"vende SOL na abertura de {data}"
    paper = _sinal(origem="carteira", tem={"SOL/USDT": 1.0}, stops={"SOL/USDT": 173.28}, desde=DIA * 20000,
                   preco=182.4)
    frase = radar.descrever(paper)
    assert frase.startswith("comprado desde ") and "a 182,40" in frase and frase.endswith("stop 173,28")
    assert radar.descrever(_sinal(origem="carteira", compra=["DOGE/USDT"])) == "compra DOGE/USDT na abertura da próxima vela"


def test_proximo_domingo():
    domingo = int(datetime(2026, 12, 20).timestamp() // 86400) * DIA  # 20/12/2026 foi um domingo
    assert (domingo // DIA + 3) % 7 == 6
    assert radar._proximo_domingo(domingo) == domingo + 7 * DIA
    assert radar._proximo_domingo(domingo + 3 * DIA) == domingo + 7 * DIA
    assert radar._proximo_domingo(domingo - DIA) == domingo


def test_chances_e_confiancas():
    e6 = {"confianca": 2, "checklist": [1, 2, 3, 4, 5], "sorte_ou_vantagem": {"candidatas": [
        {"par": "SOL/USDT", "timeframe": "4h", "descricao": "Médias 15/50", "dsr": 0.54},
        {"par": "BTC/USDT", "timeframe": "1d", "descricao": "RSI 7", "dsr": None}]}}
    e7 = {"confianca": 1, "checklist": [1, 2, 3, 4, 5], "sorte_ou_vantagem": {"candidatas": [
        {"par": "CESTA", "timeframe": "1d", "descricao": "Força relativa 14 dias · top 3", "dsr": 0.12}]}}
    chance = radar.chances(e6, e7, None)
    assert chance == {"SOL/USDT|4h|Médias 15/50": 0.54, "CESTA|1d|Força relativa 14 dias · top 3": 0.12}
    assert radar.confiancas(**{"6": e6, "7": e7, "8": None}) == {"6": (2, 5), "7": (1, 5)}
    assert not radar.passou_em_tudo({"6": (2, 5)}) and radar.passou_em_tudo({"6": (5, 5), "7": (5, 5)})
    assert not radar.passou_em_tudo({})


def test_mensagem_escapa_e_marca_em_observacao():
    s = _sinal(estrategia="A & B <teste>", tem={"BTC": 1.0}, chance=0.54)
    texto = radar.mensagem([s], {"6": (2, 5), "7": (1, 5)}, DIA * 20000, DIA * 19999)
    assert "A &amp; B &lt;teste&gt;" in texto and "<teste>" not in texto
    assert "etapa 6: 2 de 5 · etapa 7: 1 de 5 (em observação)" in texto
    assert "Chance de ser real: 54%" in texto and "Estatística, não recomendação de investimento." in texto
    simples = radar.texto_simples(texto)
    assert "<b>" not in simples and "A & B <teste>" in simples
    tudo_ok = radar.mensagem([s], {"6": (5, 5), "7": (5, 5)}, DIA * 20000)
    assert "(passou em tudo)" in tudo_ok
    assert "Nenhuma estratégia em observação ainda." in radar.mensagem([], {}, DIA * 20000)


def _ms(ano, mes, dia, hora):
    return int(datetime(ano, mes, dia, hora).timestamp() * 1000)


def test_avisa_quando_muda_e_uma_vez_por_dia():
    sinais = [_sinal(tem={"BTC": 1.0})]
    estado = {}
    assert radar.precisa_avisar(estado, sinais, _ms(2026, 12, 22, 3), 8) == (True, "primeira rodada")
    radar.registrar(estado, sinais, _ms(2026, 12, 22, 3), 8, "primeira rodada", True, True, "mensagem enviada")
    assert "resumo_em" not in estado  # antes das 8h não conta como resumo do dia
    assert radar.precisa_avisar(estado, sinais, _ms(2026, 12, 22, 7), 8) == (False, "nada mudou")
    assert radar.precisa_avisar(estado, sinais, _ms(2026, 12, 22, 9), 8) == (True, "resumo do dia")
    radar.registrar(estado, sinais, _ms(2026, 12, 22, 9), 8, "resumo do dia", True, True, "mensagem enviada")
    assert radar.precisa_avisar(estado, sinais, _ms(2026, 12, 22, 15), 8) == (False, "nada mudou")
    mudou = [_sinal(tem={"BTC": 1.0}, vende=["BTC"])]
    assert radar.precisa_avisar(estado, mudou, _ms(2026, 12, 22, 16), 8) == (True, "algo mudou")
    assert radar.precisa_avisar(estado, sinais, _ms(2026, 12, 23, 8), 8) == (True, "resumo do dia")


def test_falha_no_telegram_tenta_de_novo_na_proxima():
    sinais = [_sinal(tem={"BTC": 1.0})]
    estado = {}
    radar.registrar(estado, sinais, _ms(2026, 12, 22, 9), 8, "primeira rodada", False, True, "sem internet")
    assert radar.precisa_avisar(estado, sinais, _ms(2026, 12, 22, 10), 8) == (True, "primeira rodada")
    radar.registrar(estado, sinais, _ms(2026, 12, 22, 10), 8, "primeira rodada", False, False, "não configurado")
    assert radar.precisa_avisar(estado, sinais, _ms(2026, 12, 22, 11), 8) == (False, "nada mudou")
    assert [h["enviou"] for h in estado["historico"]] == [False, False]
    for k in range(40):
        radar.registrar(estado, sinais, _ms(2026, 12, 22, 11), 8, "x", True, True, "ok")
    assert len(estado["historico"]) == 30


def test_sinais_da_carteira():
    conta = {"fatias": [
        {"par": "SOL/USDT", "timeframe": "4h", "familia": "medias", "descricao": "Médias 15/50", "pendente": None,
         "aberta": {"ts": DIA * 20000, "preco": 182.4}, "stop": 173.28},
        {"par": "DOGE/USDT", "timeframe": "4h", "familia": "medias", "descricao": "Médias 10/20", "pendente": "comprar",
         "aberta": None, "stop": None},
    ]}
    a, b = radar.sinais_da_carteira(conta, {"SOL/USDT|4h|Médias 15/50": 0.54})
    assert a["tem"] == {"SOL/USDT": 1.0} and a["stops"] == {"SOL/USDT": 173.28} and a["chance"] == 0.54
    assert b["compra"] == ["DOGE/USDT"] and not b["tem"] and b["chance"] is None
    assert radar.assinatura([a, b]) == radar.assinatura([b, a])
