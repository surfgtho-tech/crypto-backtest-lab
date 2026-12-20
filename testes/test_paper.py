"""Paper trading (etapa 5): as mesmas regras do backtest, vela por vela, com o relógio andando."""

import json

import numpy as np
import pandas as pd
import pytest

from robo import backtest as bt
from robo import dados, paper
from robo.estrategias import ESTRATEGIAS
from sintetico import gerar_velas
from test_dados import INICIO_2023, PASSO_4H

MINUTO = 60_000
META = {"taxa": 0.001, "slippage": 0.0005, "corretora": "binance", "data_inicial": "2023-01-01"}
REGRA = {"par": "BTC/USDT", "timeframe": "4h", "familia": "cruzamento_medias",
         "parametros": {"media_rapida": 5, "media_lenta": 20, "stop_loss": 0.03}, "descricao": "Médias 5/20 · stop 3%"}


def velas_e_sinais(n=1500, semente=11, regra=REGRA):
    velas = dados.preparar(gerar_velas(n=n, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=semente))
    params = {k: v for k, v in regra["parametros"].items() if k != "stop_loss"}
    entrada, saida, _ = ESTRATEGIAS[regra["familia"]](velas, **params)
    return velas, np.asarray(entrada, dtype=bool), np.asarray(saida, dtype=bool)


def fatia_nova(capital=1000.0, regra=REGRA):
    return paper.nova_conta(META, [regra], None, capital, 0)["fatias"][0]


def rodar_ticks(f, velas, entrada, saida, inicio, fim, cada=1, fator=1.0, atraso=5 * MINUTO):
    """Uma rodada logo depois da abertura de cada vela (ou a cada `cada` velas, como um robô que desliga)."""
    ts = velas["timestamp"].to_numpy()
    abre = velas["open"].to_numpy()
    for k in range(inicio, fim, cada):
        agora = int(ts[k]) + atraso
        vistas = velas.iloc[:k]  # só as velas que já fecharam
        paper.avancar(f, vistas, entrada[:k], saida[:k], META["taxa"], META["slippage"], agora,
                      lambda vela, k=k: (float(abre[k]) * fator, float(abre[k])))


def decisoes(ops):
    return [(o["entrada_ts"], o["saida_ts"], o["motivo"]) for o in ops]


# ---------------------------------------------------------------- igual ao backtest

def test_com_o_preco_da_abertura_o_paper_e_identico_ao_backtest():
    velas, entrada, saida = velas_e_sinais()
    f = fatia_nova()
    inicio, fim = 1000, 1400
    rodar_ticks(f, velas, entrada, saida, inicio, fim)
    s = int(np.searchsorted(velas["timestamp"].to_numpy(), f["inicio_ts"]))
    assert s == inicio - 1  # a conta começou na última vela fechada da primeira rodada
    sub = velas.iloc[s:fim - 1].reset_index(drop=True)
    res = bt.backtest(sub, entrada[s:fim - 1], saida[s:fim - 1], 1000.0, META["taxa"], META["slippage"], 0.03)
    fechadas = [op for op in res.operacoes if op.motivo != "fim do teste"]
    ultimo_fechado = int(sub["timestamp"].iloc[-1])
    do_paper = [o for o in f["operacoes"] if o["saida_ts"] <= ultimo_fechado]  # sem a vela que ainda está aberta
    assert len(fechadas) >= 5
    assert decisoes(do_paper) == [(op.entrada_ts, op.saida_ts, op.motivo) for op in fechadas]
    for o, op in zip(do_paper, fechadas):
        assert o["preco_entrada"] == pytest.approx(op.preco_entrada, rel=1e-12)
        assert o["preco_saida"] == pytest.approx(op.preco_saida, rel=1e-12)
        assert o["recebido"] == pytest.approx(op.recebido, rel=1e-12)
    # uma posição que o backtest ainda tem aberta no fim é a mesma do paper
    aberta_bt = res.operacoes[-1] if res.operacoes and res.operacoes[-1].motivo == "fim do teste" else None
    if aberta_bt is not None:
        aberta = f["aberta"] or next(o for o in f["operacoes"] if o["entrada_ts"] == aberta_bt.entrada_ts)
        entrada_ts = aberta["ts"] if "ts" in aberta else aberta["entrada_ts"]
        preco = aberta["preco"] if "preco" in aberta else aberta["preco_entrada"]
        assert entrada_ts == aberta_bt.entrada_ts and preco == pytest.approx(aberta_bt.preco_entrada, rel=1e-12)


def test_robo_desligado_recupera_as_velas_e_decide_igual():
    velas, entrada, saida = velas_e_sinais(semente=12)
    sempre_ligado, as_vezes = fatia_nova(), fatia_nova()
    rodar_ticks(sempre_ligado, velas, entrada, saida, 1000, 1400, fator=1.002)
    rodar_ticks(as_vezes, velas, entrada, saida, 1000, 1400, cada=7, fator=1.002)
    assert decisoes(as_vezes["operacoes"])[:3] != [] and any(x["como"] == "recuperada" for x in as_vezes["execucoes"])
    conferencia = paper.conferir(as_vezes, velas.iloc[:1393], entrada[:1393], saida[:1393], META["taxa"], META["slippage"])
    assert conferencia["ok"] is True and conferencia["eventos"] > 5


def test_preco_ao_vivo_muda_o_preco_mas_nao_as_decisoes():
    velas, entrada, saida = velas_e_sinais(semente=13)
    f = fatia_nova()
    rodar_ticks(f, velas, entrada, saida, 1000, 1300, fator=1.004)
    vistas = velas.iloc[:1299]
    conferencia = paper.conferir(f, vistas, entrada[:1299], saida[:1299], META["taxa"], META["slippage"])
    assert conferencia["ok"] is True
    ao_vivo = paper.precos_ao_vivo(f, vistas)
    compras = [x for x in ao_vivo if x["tipo"] == "compra"]
    vendas = [x for x in ao_vivo if x["tipo"] == "venda"]
    assert compras and all(x["custo_extra"] == pytest.approx(0.004) for x in compras)  # comprou 0,4% mais caro
    assert vendas and all(x["custo_extra"] == pytest.approx(-0.004) for x in vendas)  # vendeu 0,4% mais caro: ganhou


# ---------------------------------------------------------------- casos de rodada

def test_rodar_de_novo_sem_vela_nova_nao_muda_nada():
    velas, entrada, saida = velas_e_sinais(semente=14)
    f = fatia_nova()
    rodar_ticks(f, velas, entrada, saida, 1000, 1200)
    antes = json.dumps(f, sort_keys=True)
    agora = int(velas["timestamp"].iloc[1199]) + 40 * MINUTO  # mesma vela aberta, 35 minutos depois
    eventos = paper.avancar(f, velas.iloc[:1199], entrada[:1199], saida[:1199], META["taxa"], META["slippage"], agora,
                            lambda v: 1.0)
    assert eventos == [] and json.dumps(f, sort_keys=True) == antes


def test_sem_preco_de_agora_a_ordem_sai_na_abertura_seguinte():
    ts = INICIO_2023 + PASSO_4H * np.arange(30)
    velas = dados.preparar(pd.DataFrame({"timestamp": ts, "open": 100.0, "high": 101.0, "low": 99.0,
                                         "close": 100.0, "volume": 1.0}))
    entrada = np.zeros(30, dtype=bool)
    saida = np.zeros(30, dtype=bool)
    entrada[10] = True
    f = fatia_nova(regra={**REGRA, "parametros": {"media_rapida": 5, "media_lenta": 20, "stop_loss": 0}})
    paper.avancar(f, velas.iloc[:10], entrada[:10], saida[:10], 0.001, 0.0005, int(ts[10]) + MINUTO, lambda v: 100.0)
    # a vela 10 fecha com sinal de compra; na rodada seguinte, a corretora não responde
    paper.avancar(f, velas.iloc[:11], entrada[:11], saida[:11], 0.001, 0.0005, int(ts[11]) + MINUTO, lambda v: None)
    assert f["aberta"] is None and f["pendente"] == "comprar"
    # a vela 11 já fechou quando o robô volta: compra pela abertura dela, como o backtest
    eventos = paper.avancar(f, velas.iloc[:12], entrada[:12], saida[:12], 0.001, 0.0005, int(ts[12]) + MINUTO,
                            lambda v: 123.0)
    assert f["aberta"]["ts"] == int(ts[11]) and f["aberta"]["como"] == "recuperada"
    assert eventos and "recuperada" in eventos[0]


def test_stop_dentro_da_vela_vende_no_stop_ou_na_abertura_se_abriu_abaixo():
    ts = INICIO_2023 + PASSO_4H * np.arange(8)
    abre = [100, 100, 100, 100, 100, 100, 90, 90]
    minima = [99, 99, 99, 99, 99, 96, 89, 89]
    velas = dados.preparar(pd.DataFrame({"timestamp": ts, "open": abre, "high": 101.0, "low": minima,
                                         "close": 100.0, "volume": 1.0}))
    entrada = np.zeros(8, dtype=bool)
    entrada[2] = True
    saida = np.zeros(8, dtype=bool)
    f = fatia_nova()  # stop de 3%: compra a 100,05 -> stop em 97,05
    for k in range(3, 8):
        paper.avancar(f, velas.iloc[:k], entrada[:k], saida[:k], 0.001, 0.0005, int(ts[k]) + MINUTO,
                      lambda v, k=k: float(abre[k]))
    (op,) = f["operacoes"]
    assert op["motivo"] == "stop" and op["saida_ts"] == int(ts[5])
    assert op["preco_saida"] == pytest.approx(100 * 1.0005 * 0.97 * (1 - 0.0005))
    res = bt.backtest(velas.iloc[2:7].reset_index(drop=True), entrada[2:7], saida[2:7], 1000.0, 0.001, 0.0005, 0.03)
    assert res.operacoes[0].preco_saida == pytest.approx(op["preco_saida"])


def test_conferir_acha_quando_o_paper_fez_diferente():
    velas, entrada, saida = velas_e_sinais(semente=15)
    f = fatia_nova()
    rodar_ticks(f, velas, entrada, saida, 1000, 1300)
    vistas = velas.iloc[:1299]
    assert paper.conferir(f, vistas, entrada[:1299], saida[:1299], 0.001, 0.0005)["ok"] is True
    f["operacoes"][0]["entrada_ts"] += PASSO_4H  # uma compra registrada na vela errada
    c = paper.conferir(f, vistas, entrada[:1299], saida[:1299], 0.001, 0.0005)
    assert c["ok"] is False
    assert {d[0] for d in c["diferencas"]} == {"só no backtest", "só no paper"}


# ---------------------------------------------------------------- conta e critérios

def test_conta_salva_e_le_igual(tmp_path):
    conta = paper.nova_conta(META, [REGRA, {**REGRA, "par": "ETH/USDT"}], None, 1000.0, 123)
    assert [f["capital"] for f in conta["fatias"]] == [500.0, 500.0]
    caminho = str(tmp_path / "paper" / "conta.json")
    paper.salvar(conta, caminho)
    assert paper.carregar(caminho) == conta
    copia = paper.guardar_copia(caminho, 1_767_225_600_000)
    assert copia and not (tmp_path / "paper" / "conta.json").exists() and "_ate_" in copia


def test_checklist_comeca_faltando_e_aponta_problema():
    class Cfg:
        PAPER_DIAS_MINIMOS, PAPER_OPERACOES_MINIMAS, PAPER_AO_VIVO_MINIMO = 90, 10, 0.9

    conta = paper.nova_conta(META, [REGRA], None, 1000.0, 0)
    itens = paper.checklist(conta, [{"pronto": False}], [], 10 * 86_400_000, Cfg)
    assert [s for _, s, _ in itens] == ["falta"] * 5
    conta["fatias"][0]["execucoes"] = [{"como": "recuperada"}, {"como": "ao vivo"}]
    errado = {"pronto": True, "ok": False, "diferencas": [("só no paper", "compra", 1, "sinal")], "eventos": 1}
    itens = dict((r, s) for r, s, _ in paper.checklist(conta, [errado], [{"custo_extra": 0.002}], 100 * 86_400_000, Cfg))
    assert itens["Tempo rodando"] == "ok"
    assert itens["Ao vivo igual ao backtest"] == "problema"
    assert itens["Robô ligado na hora das ordens"] == "problema"  # só 50% ao vivo
    assert itens["Custo real dentro do previsto"] == "problema"  # 0,2% contra 0,05% previstos
