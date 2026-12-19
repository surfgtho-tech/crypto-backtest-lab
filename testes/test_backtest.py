"""Testes do motor de backtest: cada regra conferida com contas feitas à mão."""

import numpy as np
import pandas as pd
import pytest

from robo import backtest as bt
from robo.estrategias import cruzamento_medias
from robo.formato import num, pct
from sintetico import gerar_velas

HORA = 3_600_000


def velas_de(abre, fecha=None, minima=None):
    abre = np.asarray(abre, dtype=float)
    fecha = abre.copy() if fecha is None else np.asarray(fecha, dtype=float)
    minima = np.minimum(abre, fecha) if minima is None else np.asarray(minima, dtype=float)
    return pd.DataFrame({
        "timestamp": 1_700_000_000_000 + HORA * np.arange(len(abre), dtype=np.int64),
        "open": abre, "high": np.maximum(abre, fecha), "low": minima, "close": fecha, "volume": 1.0,
    })


def sinais(n, em):
    s = np.zeros(n, dtype=bool)
    s[list(em)] = True
    return s


def test_ordem_entra_na_abertura_seguinte_e_paga_taxa():
    velas = velas_de([100, 100, 110, 120, 130, 140])
    res = bt.backtest(velas, sinais(6, [1]), sinais(6, [3]), capital_inicial=1000, taxa=0.01, slippage=0)
    op, = res.operacoes
    assert op.preco_entrada == 110            # sinal no fechamento da vela 1 -> compra na abertura da vela 2
    assert op.preco_saida == 130              # sinal no fechamento da vela 3 -> venda na abertura da vela 4
    assert op.quantidade == pytest.approx(9.0)  # (1000 - 1% de taxa) / 110
    assert op.recebido == pytest.approx(1158.3)  # 9 * 130 = 1170, menos 1% de taxa
    assert op.taxas == pytest.approx(21.7)
    assert op.motivo == "sinal"
    assert res.patrimonio[2] == pytest.approx(990.0)   # 9 moedas * 110
    assert res.patrimonio[3] == pytest.approx(1080.0)  # 9 moedas * 120
    assert res.patrimonio[-1] == pytest.approx(1158.3)
    assert res.taxas_total == pytest.approx(21.7)


def test_slippage_piora_compra_e_venda():
    velas = velas_de([100, 100, 100, 100])
    res = bt.backtest(velas, sinais(4, [0]), sinais(4, [1]), capital_inicial=1000, taxa=0, slippage=0.01)
    op, = res.operacoes
    assert op.preco_entrada == pytest.approx(101.0)
    assert op.preco_saida == pytest.approx(99.0)
    assert res.patrimonio[-1] == pytest.approx(1000 / 101 * 99)


def test_stop_dentro_da_vela_vende_no_preco_do_stop():
    velas = velas_de([100] * 5, minima=[99, 99, 99, 90, 99])
    res = bt.backtest(velas, sinais(5, [0]), sinais(5, []), capital_inicial=1000, taxa=0, slippage=0, stop_loss=0.05)
    op, = res.operacoes
    assert op.motivo == "stop"
    assert op.preco_saida == pytest.approx(95.0)
    assert res.patrimonio[-1] == pytest.approx(950.0)


def test_stop_com_abertura_abaixo_vende_na_abertura():
    velas = velas_de([100, 100, 100, 92, 92], fecha=[100, 100, 100, 92, 92], minima=[99, 99, 99, 90, 91])
    res = bt.backtest(velas, sinais(5, [0]), sinais(5, []), capital_inicial=1000, taxa=0, slippage=0, stop_loss=0.05)
    op, = res.operacoes
    assert op.motivo == "stop"
    assert op.preco_saida == pytest.approx(92.0)  # abriu já abaixo do stop (95): pega o pior preço


def test_sinal_na_ultima_vela_nao_executa():
    velas = velas_de([100, 101, 102])
    res = bt.backtest(velas, sinais(3, [2]), sinais(3, []), capital_inicial=1000)
    assert res.operacoes == []
    assert res.patrimonio[-1] == 1000


def test_posicao_aberta_no_fim_e_encerrada():
    velas = velas_de([100, 100, 110, 120], fecha=[100, 105, 115, 125])
    res = bt.backtest(velas, sinais(4, [0]), sinais(4, []), capital_inicial=1000, taxa=0, slippage=0)
    op, = res.operacoes
    assert op.motivo == "fim do teste"
    assert op.preco_saida == 125
    assert res.patrimonio[-1] == pytest.approx(1250.0)


def test_buy_and_hold_com_os_mesmos_custos():
    velas = velas_de([100, 110, 120], fecha=[105, 115, 200])
    res = bt.backtest(velas, sinais(3, []), sinais(3, []), capital_inicial=1000, taxa=0.01, slippage=0.01)
    qtd = 1000 * 0.99 / 101
    assert res.buy_hold[1] == pytest.approx(qtd * 115)
    assert res.buy_hold[-1] == pytest.approx(qtd * 200 * 0.99 * 0.99)


def conferencia_independente(velas, entrada, saida, capital, taxa, slippage):
    """Outra forma de fazer a mesma conta (sem stop), escrita separada, para comparar."""
    o, c = velas["open"].to_numpy(), velas["close"].to_numpy()
    dinheiro, qtd, comprado, n_ops = capital, 0.0, False, 0
    for i in range(len(o) - 1):
        if not comprado and entrada[i]:
            qtd = dinheiro * (1 - taxa) / (o[i + 1] * (1 + slippage))
            comprado = True
        elif comprado and saida[i]:
            dinheiro = qtd * o[i + 1] * (1 - slippage) * (1 - taxa)
            comprado, n_ops = False, n_ops + 1
    if comprado:
        dinheiro = qtd * c[-1] * (1 - slippage) * (1 - taxa)
        n_ops += 1
    return dinheiro, n_ops


@pytest.mark.parametrize("semente", [1, 2, 3, 4])
def test_bate_com_conferencia_independente(semente):
    velas = gerar_velas(n=2500, semente=semente)
    entrada, saida, _ = cruzamento_medias(velas, 20, 50)
    res = bt.backtest(velas, entrada, saida, capital_inicial=1000, taxa=0.001, slippage=0.0005)
    esperado, n_ops = conferencia_independente(velas, entrada.to_numpy(), saida.to_numpy(), 1000, 0.001, 0.0005)
    assert len(res.operacoes) == n_ops > 10
    assert res.patrimonio[-1] == pytest.approx(esperado, rel=1e-9)


def test_nao_ve_o_futuro():
    """Mudar os preços DEPOIS da vela k não pode mudar nada ANTES dela."""
    velas = gerar_velas(n=1500, semente=7)
    k = 1000
    alterado = velas.copy()
    alterado.loc[k:, ["open", "high", "low", "close"]] *= 3.0
    resultados = []
    for v in (velas, alterado):
        entrada, saida, _ = cruzamento_medias(v, 20, 50)
        resultados.append(bt.backtest(v, entrada, saida, stop_loss=0.08))
    np.testing.assert_allclose(resultados[0].patrimonio[:k], resultados[1].patrimonio[:k])


def test_queda_do_topo():
    np.testing.assert_allclose(bt.queda_do_topo([100, 120, 90, 130, 65]), [0, 0, -0.25, 0, -0.5])


def test_metricas_de_operacoes_conhecidas():
    velas = velas_de([100, 100, 110, 110, 100, 100, 120, 120])
    entrada, saida = sinais(8, [0, 3]), sinais(8, [1, 5])
    res = bt.backtest(velas, entrada, saida, capital_inicial=1000, taxa=0, slippage=0)
    m = bt.metricas(res)
    # op 1: compra 100, vende 110 (+10%); op 2: compra 100 (vela 4), vende 120 (vela 6): +20%
    assert m["operacoes"] == 2
    assert m["acerto"] == 1.0
    assert m["fator_lucro"] is None  # sem perdas, não dá para dividir
    assert m["retorno"] == pytest.approx(1.1 * 1.2 - 1)


def test_retornos_mensais_multiplicados_dao_o_total():
    velas = gerar_velas(n=3000, semente=5)
    entrada, saida, _ = cruzamento_medias(velas, 20, 50)
    res = bt.backtest(velas, entrada, saida, stop_loss=0.08)
    mensal = bt.retornos_por_periodo(res.timestamps, res.patrimonio, res.capital_inicial)
    total = np.prod([1 + r for r in mensal.values()]) - 1
    assert total == pytest.approx(res.patrimonio[-1] / res.capital_inicial - 1)


def test_formato_brasileiro():
    assert num(1234.5) == "1.234,50"
    assert pct(0.123) == "+12,3%"
    assert pct(-0.05) == "\u22125,0%"
    assert pct(-0.0001) == "0,0%"
    assert pct(0.42, 0, sinal=False) == "42%"
    assert num(None) == "—"
