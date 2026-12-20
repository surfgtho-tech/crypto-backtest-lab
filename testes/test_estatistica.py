"""Testes das contas que descontam a sorte: Sharpe, Sharpe deflacionado, teste de Hansen e Monte Carlo."""

import math

import numpy as np
import pytest

from robo import estatistica as es


def test_sharpe_e_sharpe_ao_ano():
    r = np.array([0.01, 0.03, -0.01, 0.01])
    assert es.sharpe(r) == pytest.approx(0.01 / np.std(r, ddof=1))
    assert es.ao_ano(0.1) == pytest.approx(0.1 * math.sqrt(365))
    assert es.sharpe([0.01, 0.01, 0.01]) is None  # sem variação, não dá para dividir
    assert es.sharpe([0.01]) is None and es.ao_ano(None) is None


def test_assimetria_e_curtose_feitas_a_mao():
    # média 4; desvios -3, -2, -1, 0, 6; m2 = 10, m3 = 36, m4 = 278,8
    g3, g4 = es.assimetria_e_curtose([1, 2, 3, 4, 10])
    assert g3 == pytest.approx(36 / 10 ** 1.5)
    assert g4 == pytest.approx(278.8 / 100)


def test_sharpe_probabilistico_segue_a_formula():
    rng = np.random.default_rng(1)
    r = rng.normal(0.003, 0.02, 800)
    sr = es.sharpe(r)
    assert sr > 0
    g3, g4 = es.assimetria_e_curtose(r)
    esperado = es._NORMAL.cdf(sr * math.sqrt(len(r) - 1) / math.sqrt(1 - g3 * sr + (g4 - 1) / 4 * sr ** 2))
    assert es.sharpe_probabilistico(r) == pytest.approx(esperado)
    assert es.sharpe_probabilistico(r, referencia=sr) == pytest.approx(0.5)  # exatamente na referência: 50%
    # mais dias com o mesmo Sharpe positivo = mais certeza de que ele passa de zero
    assert es.sharpe_probabilistico(np.tile(r, 4)) > es.sharpe_probabilistico(r)


def test_maximo_esperado_bate_com_simulacao():
    rng = np.random.default_rng(2)
    for n, repeticoes in ((100, 20_000), (1000, 4_000)):
        simulado = rng.standard_normal((repeticoes, n)).max(axis=1).mean()
        assert es.maximo_esperado(n, 1.0) == pytest.approx(simulado, rel=0.02)
    assert es.maximo_esperado(n=50, variancia_dos_sharpes=4.0) == pytest.approx(2 * es.maximo_esperado(50, 1.0))
    assert es.maximo_esperado(1, 1.0) == 0.0  # um teste só não tem "melhor de vários"


def test_testes_independentes():
    assert es.testes_independentes(1000, 0.0) == 1000
    assert es.testes_independentes(1000, 1.0) == 1
    assert es.testes_independentes(101, 0.5) == pytest.approx(51)
    assert es.testes_independentes(10, -0.3) == 10  # correlação negativa conta como zero


def test_correlacao_media():
    a = np.random.default_rng(3).normal(size=200)
    m = np.column_stack([a, a, -a, np.zeros(200)])  # a coluna parada fica de fora
    assert es.correlacao_media(m) == pytest.approx(-1 / 3)


def test_sharpe_deflacionado_cobra_pelos_testes():
    r = np.random.default_rng(4).normal(0.002, 0.02, 900)
    dsr_1, sr0_1 = es.sharpe_deflacionado(r, 1, 0.001)
    assert sr0_1 == 0 and dsr_1 == pytest.approx(es.sharpe_probabilistico(r, 0.0))
    chances = [es.sharpe_deflacionado(r, n, 0.001)[0] for n in (1, 10, 100, 1000, 10000)]
    assert chances == sorted(chances, reverse=True) and chances[-1] < chances[0]


def test_bootstrap_estacionario():
    rng = np.random.default_rng(5)
    idx = es.indices_bootstrap(100, 5000, 30, bloco_medio=10, rng=rng)
    assert idx.shape == (30, 5000) and idx.min() >= 0 and idx.max() < 100
    seguidos = (idx[:, 1:] == (idx[:, :-1] + 1) % 100).mean()
    assert seguidos == pytest.approx(0.9 + 0.1 / 100, abs=0.01)  # pula com chance 1/10 (e às vezes cai no seguinte)
    igual = es.indices_bootstrap(100, 50, 3, 10, np.random.default_rng(7))
    assert (igual == es.indices_bootstrap(100, 50, 3, 10, np.random.default_rng(7))).all()
    with pytest.raises(ValueError):
        es.indices_bootstrap(0, 10, 1, 10, rng)


def test_hansen_quase_nao_acusa_sorte_como_vantagem():
    """Sem vantagem nenhuma, o teste só pode dizer "vantagem" (p ≤ 0,05) em cerca de 5% das vezes."""
    rejeitou = 0
    for semente in range(40):
        x = np.random.default_rng(100 + semente).normal(0, 0.02, (300, 30))
        rejeitou += es.teste_spa(x, amostras=300, semente=semente)["p"] <= 0.05
    assert rejeitou <= 6  # 15% de folga sobre os 5% esperados


def test_hansen_acha_vantagem_de_verdade():
    rng = np.random.default_rng(6)
    x = rng.normal(0, 0.02, (500, 40))
    x[:, 17] += 0.004  # uma combinação ganha 0,4% por dia de verdade
    r = es.teste_spa(x, amostras=500, semente=1)
    assert r["p"] < 0.01 and r["melhor"] == 17 and r["combinacoes"] == 40


def _coluna_com_t(t_alvo, dias, rng):
    z = rng.standard_normal(dias)
    z = (z - z.mean()) / z.std()
    return 0.02 * z + t_alvo * 0.02 / math.sqrt(dias)


def test_hansen_cobra_mais_de_quem_testou_mais():
    """A mesma combinação boa: sozinha passa; escondida entre 500 combinações sem vantagem, não."""
    rng = np.random.default_rng(8)
    boa = _coluna_com_t(2.8, 400, rng)
    sozinha = es.teste_spa(boa[:, None], amostras=1000, semente=2)
    muitas = es.teste_spa(np.column_stack([boa, rng.normal(0, 0.02, (400, 500))]), amostras=1000, semente=2)
    assert sozinha["p"] < 0.05 < muitas["p"]


def test_white_e_mais_conservador_que_hansen_com_combinacoes_ruins():
    rng = np.random.default_rng(9)
    boa = _coluna_com_t(2.6, 400, rng)
    ruins = rng.normal(-0.01, 0.02, (400, 300))  # perdem 1% por dia: não deveriam atrapalhar o teste
    r = es.teste_spa(np.column_stack([boa, ruins]), amostras=1000, semente=3)
    assert r["p"] <= r["p_white"]
    assert r["p"] < 0.05


def test_hansen_sem_nenhuma_combinacao_que_varia():
    r = es.teste_spa(np.zeros((50, 5)), amostras=200)
    assert r["p"] == 1.0 and r["melhor"] is None and r["combinacoes"] == 0
    with pytest.raises(ValueError):
        es.teste_spa(np.zeros((5, 3)))


def test_hansen_igual_em_pedacos_ou_de_uma_vez():
    x = np.random.default_rng(10).normal(0, 0.02, (200, 37))
    junto = es.teste_spa(x, amostras=300, semente=4, colunas_por_vez=1000)
    pedacos = es.teste_spa(x, amostras=300, semente=4, colunas_por_vez=7)
    assert junto["p"] == pedacos["p"] and junto["melhor"] == pedacos["melhor"]
    assert junto["estatistica"] == pytest.approx(pedacos["estatistica"])


def test_monte_carlo_com_contas_que_se_conferem_a_mao():
    sobe = es.monte_carlo(np.full(100, 0.001), dias=365, caminhos=200, semente=1)
    assert sobe["retorno"]["p50"] == pytest.approx(1.001 ** 365 - 1)
    assert sobe["queda"]["p1"] == pytest.approx(0.0) and sobe["chance_de_perder"] == 0
    desce = es.monte_carlo(np.full(100, -0.001), dias=365, caminhos=200, semente=1)
    assert desce["queda"]["p50"] == pytest.approx(0.999 ** 365 - 1)  # a queda conta a partir do começo
    assert desce["chance_de_perder"] == 1 and desce["chance_de_cair_20"] == 1


def test_monte_carlo_ordem_e_repeticao():
    r = np.random.default_rng(11).normal(0.0005, 0.03, 400)
    a = es.monte_carlo(r, caminhos=3000, semente=5)
    b = es.monte_carlo(r, caminhos=3000, semente=5)
    assert a == b
    for nome in ("retorno", "queda"):
        valores = [a[nome][f"p{q}"] for q in (1, 5, 25, 50, 75, 95, 99)]
        assert valores == sorted(valores)
    assert a["queda"]["p99"] <= 0 and 0 <= a["chance_de_cair_35"] <= a["chance_de_cair_20"] <= 1
    with pytest.raises(ValueError):
        es.monte_carlo(r[:10])
