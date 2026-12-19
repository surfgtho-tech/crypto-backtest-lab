"""Testes do funil (etapa 3): período guardado, robôs aleatórios e critérios."""

import numpy as np
import pandas as pd
import pytest

from robo import backtest as bt
from robo import funil
from robo.estrategias import ESTRATEGIAS
from sintetico import gerar_velas

PASSO_4H = 4 * 3_600_000
INICIO_2023 = 1_672_531_200_000
CANDIDATA = {
    "par": "BTC/USDT", "timeframe": "4h", "familia": "cruzamento_medias", "descricao": "Médias 10/50 + filtro 200",
    "parametros": {"media_rapida": 10, "media_lenta": 50, "filtro_tendencia": 200, "stop_loss": 0.08},
    "treino": {"nota": 1.5, "retorno": 0.8, "retorno_bh": 1.2},
}
REGRAS = {"lucrar": True, "ganhar_do_buy_hold": True, "queda_maxima": 0.35, "minimo_operacoes": 8,
          "melhor_que_acaso": 0.8}


def velas_com_data(n=6000, semente=3):
    v = gerar_velas(n=n, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=semente)
    v["data"] = pd.to_datetime(v["timestamp"], unit="ms", utc=True)
    return v


def test_guardado_comeca_zerado_e_so_opera_nele():
    velas = velas_com_data()
    inicio = funil.inicio_do_guardado("2024-12-31")
    guardado, _, _, res, m = funil.testar_no_guardado(velas, CANDIDATA, inicio, 1000, 0.001, 0.0005)
    assert guardado["data"].iloc[0] == pd.Timestamp("2025-01-01", tz="UTC")
    assert res.patrimonio[0] == pytest.approx(1000)
    assert all(op.entrada_ts > int(guardado["timestamp"].iloc[0]) for op in res.operacoes)
    assert m["operacoes"] == len(res.operacoes) > 0


def test_sinais_usam_o_historico_inteiro_para_esquentar():
    """Os indicadores enxergam o passado (como um robô ao vivo); o teste só opera no guardado."""
    velas = velas_com_data()
    inicio = funil.inicio_do_guardado("2024-12-31")
    _, entrada, saida, _, _ = funil.testar_no_guardado(velas, CANDIDATA, inicio, 1000, 0.001, 0.0005)
    sinais = {k: v for k, v in CANDIDATA["parametros"].items() if k != "stop_loss"}
    entrada_toda, saida_toda, _ = ESTRATEGIAS["cruzamento_medias"](velas, **sinais)
    dentro = (velas["data"] >= inicio).to_numpy()
    np.testing.assert_array_equal(entrada, entrada_toda.to_numpy()[dentro])
    np.testing.assert_array_equal(saida, saida_toda.to_numpy()[dentro])


def test_buy_hold_compra_na_primeira_vela_do_guardado():
    velas = velas_com_data()
    guardado, _, _, res, _ = funil.testar_no_guardado(velas, CANDIDATA, funil.inicio_do_guardado("2024-12-31"),
                                                       1000, 0.001, 0.0005)
    qtd = 1000 * (1 - 0.001) / (guardado["open"].iloc[0] * (1 + 0.0005))
    assert res.buy_hold[0] == pytest.approx(qtd * guardado["close"].iloc[0])


@pytest.mark.parametrize("semente", range(5))
def test_robos_aleatorios_nunca_se_sobrepoem(semente):
    rng = np.random.default_rng(semente)
    entrada, saida = funil.sinais_aleatorios(500, 12, 20, rng)
    inicios, fins = np.flatnonzero(entrada), np.flatnonzero(saida)
    assert len(inicios) == len(fins) == 12
    np.testing.assert_array_equal(fins, inicios + 20)
    assert (np.diff(inicios) >= 21).all()
    v = gerar_velas(n=500, semente=semente)
    res = bt.backtest(v, entrada, saida, 1000, 0.001, 0.0005, stop_loss=0)
    assert len(res.operacoes) == 12
    assert all((op.saida_ts - op.entrada_ts) // 3_600_000 // 4 == 20 for op in res.operacoes)


def test_robos_aleatorios_que_nao_cabem():
    assert funil.sinais_aleatorios(100, 10, 10, np.random.default_rng(0)) is None
    assert funil.sinais_aleatorios(100, 0, 10, np.random.default_rng(0)) is None


def test_mesma_semente_sorteia_os_mesmos_robos():
    velas = velas_com_data()
    guardado, _, _, res, _ = funil.testar_no_guardado(velas, CANDIDATA, funil.inicio_do_guardado("2024-12-31"),
                                                       1000, 0.001, 0.0005)
    a = funil.robos_aleatorios(guardado, res, 0.08, 1000, 0.001, 0.0005, 50, funil.semente_de(CANDIDATA))
    b = funil.robos_aleatorios(guardado, res, 0.08, 1000, 0.001, 0.0005, 50, funil.semente_de(CANDIDATA))
    assert len(a) == 50
    np.testing.assert_array_equal(a, b)


def test_percentil():
    assert funil.percentil(5, np.array([1, 2, 3])) == 1.0
    assert funil.percentil(0, np.array([1, 2, 3])) == 0.0
    assert funil.percentil(2, np.array([1, 2, 3])) == pytest.approx(1.5 / 3)
    assert funil.percentil(1, np.array([])) is None


def test_criterios_do_funil():
    m = {"retorno": 0.10, "queda_maxima": -0.20, "operacoes": 12}
    tudo_certo = funil.avaliar(m, 0.9, 0.5, 0.85, REGRAS)
    assert tudo_certo == {k: True for k in REGRAS}
    ruim = funil.avaliar({"retorno": -0.05, "queda_maxima": -0.50, "operacoes": 3}, -0.1, 0.5, 0.40, REGRAS)
    assert not any(ruim.values())
    so_dois = funil.avaliar(m, 0.9, 0.5, 0.85, {"lucrar": True, "queda_maxima": 0.35, "minimo_operacoes": 0})
    assert set(so_dois) == {"lucrar", "queda_maxima"}  # critério desligado nem aparece


def test_contagem_do_funil_vai_em_ordem():
    def r(**checks):
        return {"checks": {k: checks.get(k, True) for k in REGRAS}}
    resultados = [r(), r(lucrar=False), r(queda_maxima=False), r(melhor_que_acaso=False, lucrar=False)]
    etapas = funil.contagem_do_funil(resultados)
    assert [n for _, n in etapas] == [4, 2, 2, 1, 1, 1]
    assert etapas[1][0] == "Lucrou no período guardado"
