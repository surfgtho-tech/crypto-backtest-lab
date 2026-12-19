"""Filtros de contexto (etapa 4b): sem olhar o futuro, só cancelam compras, e filtros de mentira justos."""

import numpy as np
import pandas as pd
import pytest

from robo import carteira, dados, filtros, funil
from robo.contexto import em_ms
from sintetico import gerar_velas
from test_dados import INICIO_2023, PASSO_4H

INICIO_2025 = 1_735_689_600_000  # 01/01/2025 00:00 UTC
HORA = 3_600_000
PARAMETROS = {"media_rapida": 10, "media_lenta": 50, "filtro_tendencia": 200, "stop_loss": 0.05}
CAND = {"par": "BTC/USDT", "timeframe": "4h", "familia": "cruzamento_medias", "parametros": PARAMETROS,
        "descricao": "Médias 10/50 + filtro 200 · stop 5%"}
CUSTOS = (1000.0, 0.001, 0.0005)


def serie_diaria(valores, inicio="2025-01-01"):
    return pd.DataFrame({"data": pd.date_range(inicio, periods=len(valores), freq="D", tz="UTC"),
                         "valor": np.asarray(valores, dtype=float)})


def fatia(semente=3):
    velas = dados.preparar(gerar_velas(n=6000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=semente))
    inicio = funil.inicio_do_guardado("2024-12-31")
    return velas, inicio, filtros.preparar_fatia(velas, CAND, inicio, "2024-12-31")


# ---------------------------------------------------------------- do dado à permissão

def test_limites_do_medo_e_ganancia():
    s = serie_diaria([10, 25, 50, 75, 76, 100])
    ganancia = filtros.permissao_diaria({"acima_de": 75}, s)
    medo = filtros.permissao_diaria({"abaixo_de": 25}, s)
    assert ganancia["permite"].tolist() == [True, True, True, True, False, False]
    assert medo["permite"].tolist() == [False, True, True, True, True, True]
    # o valor de um dia só vale a partir da meia-noite seguinte
    assert (ganancia["disponivel"] - ganancia["data"]).eq(pd.Timedelta(days=1)).all()


def test_a_media_so_bloqueia_depois_de_ter_dias_suficientes():
    p = filtros.permissao_diaria({"media": 3}, serie_diaria([10, 9, 8, 7, 12, 13]))
    # médias de 3 dias: -, -, 9, 8, 9, 10,67
    assert p["ativo"].tolist() == [False, False, True, True, True, True]
    assert p["permite"].tolist() == [True, True, False, False, True, True]


def test_a_decisao_usa_so_o_que_ja_existia():
    # 01/01 bloqueia (80), 02/01 libera (50); cada valor só vale a partir da meia-noite do dia seguinte
    p = filtros.permissao_diaria({"acima_de": 75}, serie_diaria([80, 50]))
    abre = np.array([16, 20, 24, 44, 48]) * HORA + INICIO_2025  # velas de 4h; a decisão é no fechamento
    permite = filtros.permite_nas_velas(abre, 4 * HORA, em_ms(p["disponivel"]), p["permite"].to_numpy())
    # 01/01 20:00: nada publicado ainda | 02/01 00:00 e 04:00: vale o 01/01 | 03/01: vale o 02/01
    assert permite.tolist() == [True, False, False, True, True]


# ---------------------------------------------------------------- os backtests com filtro

def test_liberar_sempre_nao_muda_nada_e_bloquear_sempre_zera_as_compras():
    velas, _, f = fatia()
    sem = filtros.rodar(f, "guardado", *CUSTOS)
    libera = filtros.rodar(f, "guardado", *CUSTOS, permite=np.ones(len(velas), dtype=bool))
    bloqueia = filtros.rodar(f, "guardado", *CUSTOS, permite=np.zeros(len(velas), dtype=bool))
    assert sem["res"].patrimonio.tolist() == libera["res"].patrimonio.tolist()
    assert sem["m"]["operacoes"] > 0 and bloqueia["m"]["operacoes"] == 0
    assert bloqueia["res"].patrimonio[-1] == pytest.approx(1000.0)


def test_o_filtro_so_cancela_compras_nunca_cria():
    velas, _, f = fatia(4)
    permite = np.random.default_rng(1).random(len(velas)) > 0.5
    com = filtros.rodar(f, "guardado", *CUSTOS, permite=permite)
    sem = filtros.rodar(f, "guardado", *CUSTOS)
    assert com["m"]["operacoes"] <= sem["m"]["operacoes"]
    # toda compra com filtro nasceu de um sinal da regra numa vela liberada (e acontece na abertura seguinte)
    guardado = f["guardado"]["timestamp"].to_numpy()
    sinais = f["entrada"][f["dentro"]] & permite[f["dentro"]]
    aberturas = set((guardado[sinais] + f["passo"]).tolist())
    assert com["res"].operacoes and all(op.entrada_ts in aberturas for op in com["res"].operacoes)


def test_sem_filtro_bate_com_as_etapas_2_e_3():
    velas, inicio, f = fatia(5)
    guardado = filtros.rodar(f, "guardado", *CUSTOS)
    _, _, _, _, m = funil.testar_no_guardado(velas, CAND, inicio, *CUSTOS)
    assert guardado["m"]["final"] == m["final"]
    treino = filtros.rodar(f, "treino", *CUSTOS)
    assert treino["m"]["retorno"] == pytest.approx(carteira.testar_no_treino(velas, CAND, "2024-12-31", *CUSTOS)["retorno"])


def test_nota_rapida_bate_com_a_carteira():
    _, _, f = fatia(6)
    _, _, g = fatia(7)
    resultados = [filtros.rodar(x, "guardado", *CUSTOS) for x in (f, g)]
    assert filtros.nota_rapida(resultados, 1000.0) == pytest.approx(carteira.montar_carteira(resultados, 1000.0)["resumo"]["nota"])


# ---------------------------------------------------------------- filtros de mentira e veredito

def test_filtros_de_mentira_bloqueiam_a_mesma_quantidade_de_dias():
    dias = 400
    disp = em_ms(pd.Series(pd.date_range("2025-01-01", periods=dias, freq="D", tz="UTC")))
    permite = (np.arange(dias) // 50) % 2 == 0  # blocos de 50 dias liberados e bloqueados
    inicio, fim = int(disp[100]), int(disp[-1])
    mentiras = filtros.deslocados(disp, permite, inicio, fim, 30, semente=7)
    assert len(mentiras) == 30
    for p in mentiras:
        assert p[:100].tolist() == permite[:100].tolist()  # antes do período guardado, nada muda
        assert p[100:].sum() == permite[100:].sum()  # a mesma quantidade de dias liberados
    assert any(p.tolist() != permite.tolist() for p in mentiras)
    de_novo = filtros.deslocados(disp, permite, inicio, fim, 30, semente=7)
    assert all(a.tolist() == b.tolist() for a, b in zip(mentiras, de_novo))  # sempre o mesmo resultado


def test_melhora_conta_com_as_casas_que_o_relatorio_mostra():
    assert filtros._melhor(0.42, 0.41) is True
    assert filtros._melhor(0.414, 0.411) is False  # 0,41 → 0,41 na tela
    assert filtros._melhor(None, 0.4) is False and filtros._melhor(0.5, None) is False


def test_escolhe_o_aprovado_de_melhor_nota_no_guardado():
    def t(fid, passou, nota_guardado):
        return {"filtro": {"id": fid}, "passou": passou, "guardado": {"resumo": {"nota": nota_guardado}}}
    assert filtros.escolher([t("a", False, 9.0), t("b", True, 1.0), t("c", True, 2.0)])["filtro"]["id"] == "c"
    assert filtros.escolher([t("a", False, 9.0)]) is None
    falhou = {"checks": {"ajuda_no_treino": True, "ajuda_no_guardado": False, "melhor_que_acaso": False}}
    assert filtros.motivos(falhou) == ["não melhorou no guardado", "não ganhou dos filtros de mentira"]


def test_frase_quando_melhora_mas_perde_dos_filtros_de_mentira():
    from robo.relatorio_etapa4b import observacoes
    t = {"filtro": {"nome": "Só compra com o bitcoin em alta"}, "passou": False, "acaso": 0.68,
         "checks": {"ajuda_no_treino": True, "ajuda_no_guardado": True, "melhor_que_acaso": False},
         "sinais_cancelados": {"treino": 3, "guardado": 2}}
    (tipo, texto), = observacoes({}, [t], 0.80)
    assert tipo == "atencao" and "68%" in texto and "80%" in texto and "sorte de calendário" in texto
