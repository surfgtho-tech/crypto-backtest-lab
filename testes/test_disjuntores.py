"""Disjuntores: datas de semana e mês, a decisão no fechamento, a parada, o tamanho e a simulação no histórico."""

from datetime import datetime, timezone

import numpy as np
import pytest

from robo import disjuntores as dj
from robo.matriz import DIA
from test_aprendizado import A, B, matriz

LIMITES = {"dia": 0.03, "semana": 0.06, "mes": 0.10, "queda": 0.30}


def ms(ano, mes, dia, hora=0):
    return int(datetime(ano, mes, dia, hora, tzinfo=timezone.utc).timestamp() * 1000)


def test_inicio_da_semana_e_do_mes():
    assert dj.inicio_da_semana(ms(2026, 12, 23, 15)) == ms(2026, 12, 21)  # quarta → segunda
    assert dj.inicio_da_semana(ms(2026, 12, 21)) == ms(2026, 12, 21)
    assert dj.inicio_da_semana(ms(2026, 12, 27, 23)) == ms(2026, 12, 21)  # domingo ainda é da mesma semana
    assert dj.inicio_do_mes(ms(2026, 12, 22, 9)) == ms(2026, 12, 1)
    assert dj.inicio_do_mes(ms(2026, 12, 22), 1) == ms(2027, 1, 1)
    assert dj.inicio_do_mes(ms(2026, 1, 31), -1) == ms(2025, 12, 1)


def test_fechamentos_usam_a_ultima_rodada_do_dia_e_deixam_o_dia_aberto_de_fora():
    rodadas = [{"ts": ms(2026, 12, 20, 5), "total": 1000}, {"ts": ms(2026, 12, 20, 23), "total": 990},
               {"ts": ms(2026, 12, 21, 12), "total": 1010}, {"ts": ms(2026, 12, 22, 1), "total": 900}]
    dias, valores = dj.fechamentos(rodadas, antes_de_ms=ms(2026, 12, 22, 9))
    assert list(dias) == [ms(2026, 12, 20), ms(2026, 12, 21)] and list(valores) == [990, 1010]


def _serie(pares):
    return np.array([ms(*d) for d, _ in pares], dtype=np.int64), np.array([v for _, v in pares], dtype=float)


def test_medidas_feitas_a_mao():
    dias, valores = _serie([((2026, 11, 30), 1000), ((2026, 12, 6), 1100), ((2026, 12, 7), 1080),
                            ((2026, 12, 9), 1050), ((2026, 12, 10), 1020)])
    m = dj.medidas(dias, valores, 1000)
    assert m["dia"] == pytest.approx(1020 / 1050 - 1)
    assert m["semana"] == pytest.approx(1020 / 1100 - 1)  # a semana começou na segunda 07/12; a referência é o domingo 06
    assert m["mes"] == pytest.approx(1020 / 1000 - 1)  # o mês começa em 01/12; a referência é 30/11
    assert m["queda"] == pytest.approx(1020 / 1100 - 1)


def test_pausas_e_ate_quando():
    quarta = ms(2026, 12, 23)
    assert dj.pausas({"fechamento": quarta, "dia": -0.04, "semana": -0.01, "mes": 0.0}, LIMITES) == \
        [("dia", quarta + 2 * DIA, -0.04)]
    semana = dj.pausas({"fechamento": quarta, "dia": -0.01, "semana": -0.07, "mes": 0.0}, LIMITES)
    assert semana == [("semana", ms(2026, 12, 28), -0.07)]  # até a segunda seguinte
    domingo = ms(2026, 12, 27)
    assert dj.pausas({"fechamento": domingo, "dia": 0, "semana": -0.07, "mes": 0}, LIMITES)[0][1] == domingo + 2 * DIA
    fim_do_mes = ms(2026, 12, 31)
    assert dj.pausas({"fechamento": fim_do_mes, "dia": 0, "semana": 0, "mes": -0.2}, LIMITES)[0][1] == fim_do_mes + 2 * DIA
    tres = dj.pausas({"fechamento": quarta, "dia": -0.05, "semana": -0.08, "mes": -0.12}, LIMITES)
    assert [x[0] for x in tres] == ["dia", "semana", "mes"]  # a mais longa por último


def test_pausa_vale_ate_o_fim_mesmo_com_a_conta_recuperando():
    dias, valores = _serie([((2026, 12, 21), 1000), ((2026, 12, 22), 960)])  # −4% no dia 22
    estado, eventos = dj.avaliar(dias, valores, 1000, LIMITES, None, False, ms(2026, 12, 23, 1))
    assert estado["situacao"] == "pausado" and estado["pausa_ate"] == ms(2026, 12, 24)
    assert "perda do dia de −4,0%" in estado["motivo"] and eventos[0]["tipo"] == "disjuntor-pausado"
    dias2, valores2 = _serie([((2026, 12, 21), 1000), ((2026, 12, 22), 960), ((2026, 12, 23), 1000)])
    mesmo, eventos = dj.avaliar(dias2, valores2, 1000, LIMITES, estado, False, ms(2026, 12, 23, 20))
    assert mesmo["situacao"] == "pausado" and not eventos  # ainda dia 23: a pausa continua
    depois, eventos = dj.avaliar(dias2, valores2, 1000, LIMITES, mesmo, False, ms(2026, 12, 24, 1))
    assert depois["situacao"] == "normal" and eventos[0]["texto"] == "Disjuntores: normal."
    assert [h["situacao"] for h in depois["historico"]] == ["pausado", "normal"]


def test_queda_para_e_so_volta_religando():
    dias, valores = _serie([((2026, 12, 1), 1000), ((2026, 12, 5), 1200), ((2026, 12, 20), 820)])
    estado, eventos = dj.avaliar(dias, valores, 1000, LIMITES, None, False, ms(2026, 12, 21, 1))
    assert estado["situacao"] == "parado" and "caiu −31,7% desde o topo" in estado["motivo"]
    assert estado["parado_em"] == ms(2026, 12, 21, 1) and "PARADO" in eventos[0]["texto"]
    recuperou = _serie([((2026, 12, 1), 1000), ((2026, 12, 5), 1200), ((2026, 12, 20), 820), ((2026, 12, 21), 1300)])
    ainda, _ = dj.avaliar(*recuperou, 1000, LIMITES, estado, False, ms(2026, 12, 22, 1))
    assert ainda["situacao"] == "parado" and ainda["parado_em"] == estado["parado_em"]
    religado, eventos = dj.religar(ainda, ms(2026, 12, 22, 2))
    assert religado["situacao"] == "normal" and eventos[0]["tipo"] == "disjuntor-religado"
    normal, _ = dj.avaliar(*recuperou, 1000, LIMITES, religado, False, ms(2026, 12, 22, 3))
    assert normal["situacao"] == "normal"


def test_arquivo_parar_vence_tudo():
    dias, valores = _serie([((2026, 12, 21), 1000), ((2026, 12, 22), 1010)])
    estado, _ = dj.avaliar(dias, valores, 1000, LIMITES, None, True, ms(2026, 12, 23))
    assert estado["situacao"] == "parado" and "PARAR.txt" in estado["motivo"]
    sem_dados, _ = dj.avaliar(np.array([], dtype=np.int64), np.array([]), 1000, LIMITES, None, False, 0)
    assert sem_dados["situacao"] == "normal" and sem_dados["medidas"] is None


def test_a_pausa_mais_longa_vence():
    dias, valores = _serie([((2026, 12, 20), 1000), ((2026, 12, 22), 990), ((2026, 12, 23), 930)])
    estado, _ = dj.avaliar(dias, valores, 1000, LIMITES, None, False, ms(2026, 12, 24, 1))
    assert estado["pausa_ate"] == ms(2026, 12, 28) and "perda da semana" in estado["motivo"]


def test_volatilidade_e_multiplicador():
    rng = np.random.default_rng(1)
    calmo, agitado = rng.normal(0, 0.01, 40), rng.normal(0, 0.08, 40)
    assert dj.volatilidade(calmo) == pytest.approx(np.std(calmo[-30:], ddof=1) * np.sqrt(365))
    assert dj.multiplicador(calmo, 0.6, 0.25) == 1.0
    vol = dj.volatilidade(agitado)
    assert dj.multiplicador(agitado, 0.6, 0.25) == pytest.approx(max(0.25, 0.6 / vol))
    assert dj.multiplicador(agitado * 3, 0.6, 0.25) == 0.25
    assert dj.multiplicador(calmo[:5], 0.6, 0.25) == 1.0 and dj.volatilidade(calmo[:5]) is None


def test_simulacao_sem_disparo_e_igual_a_estrategia():
    r = np.column_stack([np.full(60, 0.001), np.full(60, 0.002)])
    m = matriz(r)
    sim = dj.simular(m, [0, 1], LIMITES, 10.0, 0.25, 30, 0.001, 0.002)
    assert sim["com"] == pytest.approx(sim["sem"]) and not sim["eventos"] and sim["dias_pausados"] == 0
    assert sim["dias_menores"] == 0 and sim["tamanho_medio"] == 1.0 and sim["tempo_comprado"] == 0.0
    assert sim["sem"][-1] == pytest.approx((1.001 ** 60 + 1.002 ** 60) / 2)


def test_pausa_bloqueia_so_quem_ia_entrar():
    r = np.zeros((20, 2))
    comprado = np.zeros((20, 2), dtype=bool)
    r[5, 0] = -0.10  # a coluna A cai 10% no dia 5 (a carteira perde 5%)
    comprado[:8, 0] = True
    comprado[6:9, 1] = True  # a coluna B entra no dia 6 e sai no dia 9
    r[6:9, 1] = 0.02
    m = matriz(r, comprado)
    m.entradas = [np.array([0], dtype=np.int32), np.array([6], dtype=np.int32)]
    sim = dj.simular(m, [0, 1], LIMITES, 10.0, 0.25, 30, 0.001, 0.002)
    assert sim["eventos"][0] == {"dia": int(m.dias[6]), "tipo": "dia", "texto": "Pausa: perda do dia de −5,0%"}
    assert sim["dias_pausados"] == 1
    assert sim["sem"][-1] == pytest.approx((0.9 + 1.02 ** 3) / 2)
    assert sim["com"][-1] == pytest.approx(0.9 / 2 + 0.5)  # B ficou em caixa: a entrada caiu no dia da pausa


def test_queda_grande_para_a_conta_e_nada_mais_muda():
    r = np.zeros((40, 1))
    r[10:15, 0] = -0.08  # cinco dias de −8%: passa dos 30% de queda
    r[20:, 0] = 0.05
    comprado = np.ones((40, 1), dtype=bool)
    m = matriz(r, comprado)
    sim = dj.simular(m, [0], LIMITES, 10.0, 0.25, 30, 0.001, 0.002)
    k = int(np.searchsorted(m.dias, sim["parado_em"]))
    assert sim["eventos"][-1]["tipo"] == "parado" and np.all(sim["com"][k:] == sim["com"][k])
    assert sim["sem"][-1] > sim["com"][-1]  # parada é seguro, não é de graça: a volta ficou de fora
    assert sim["com"][k] == pytest.approx(sim["com"][k - 1] * (1 - (1 - (1 - 0.002) * (1 - 0.001))))


def test_tamanho_pela_volatilidade_deixa_a_conta_mais_calma():
    rng = np.random.default_rng(3)
    r = rng.normal(0.0005, 0.06, (400, 1))
    m = matriz(r, np.ones((400, 1), dtype=bool))
    sim = dj.simular(m, [0], {**LIMITES, "dia": 0.99, "semana": 0.99, "mes": 0.99, "queda": 0.99}, 0.6, 0.25, 30,
                     0.001, 0.002)
    vol = lambda v: np.std(np.diff(np.log(v)))  # noqa: E731
    assert vol(sim["com"]) < 0.8 * vol(sim["sem"])
    assert sim["dias_menores"] > 300 and 0.25 <= sim["tamanho_medio"] < 0.8 and sim["tempo_comprado"] == 1.0


def test_simulacao_nao_olha_o_futuro():
    rng = np.random.default_rng(4)
    r = rng.normal(0, 0.03, (120, 2))
    louco = r.copy()
    louco[60:] = rng.normal(0, 0.3, (60, 2))
    a = dj.simular(matriz(r), [0, 1], LIMITES, 0.6, 0.25, 30, 0.001, 0.002)
    b = dj.simular(matriz(louco), [0, 1], LIMITES, 0.6, 0.25, 30, 0.001, 0.002)
    assert a["com"][:60] == pytest.approx(b["com"][:60]) and a["sem"][:60] == pytest.approx(b["sem"][:60])


def test_simulacao_sem_estrategias():
    m = matriz(np.zeros((10, 2)))
    sim = dj.simular(m, [], LIMITES, 0.6, 0.25, 30, 0.001, 0.002)
    assert list(sim["com"]) == [1.0] * 10 and list(sim["sem"]) == [1.0] * 10
    assert A and B  # as estratégias de exemplo do outro teste continuam disponíveis
