"""Campeã e desafiantes: a troca só com prova em dados novos, o descarte, o limite mais exigente e a volta."""

import json

import numpy as np
import pandas as pd
import pytest

from robo import aprendizado
from robo.matriz import DIA, Matriz

INICIO = int(pd.Timestamp("2025-01-01", tz="UTC").value // 1_000_000)
A = {"familia": "forca_relativa", "parametros": {"janela": 14, "quantas": 3}, "descricao": "A"}
B = {"familia": "explosao", "parametros": {"volume": 2, "dias": 5}, "descricao": "B"}
C = {"familia": "explosao", "parametros": {"volume": 3, "dias": 10}, "descricao": "C"}


def matriz(retornos, comprado=None):
    """Uma matriz pequena feita à mão: uma coluna por estratégia (A, B, C...)."""
    retornos = np.asarray(retornos, dtype=float)
    dias = INICIO + np.arange(len(retornos), dtype=np.int64) * DIA
    lista = [A, B, C][: retornos.shape[1]]
    combos = pd.DataFrame([{"par": "CESTA", "timeframe": "1d", "familia": e["familia"],
                            "parametros": json.dumps(e["parametros"], sort_keys=True), "descricao": e["descricao"]}
                           for e in lista])
    comprado = np.zeros(retornos.shape, dtype=bool) if comprado is None else comprado
    return Matriz(dias, retornos, np.zeros(retornos.shape, dtype=np.float32), comprado,
                  [np.array([], dtype=np.int32)] * retornos.shape[1], combos, {"CESTA": retornos.mean(axis=1)})


def ate(m, t):
    """A mesma matriz como ela estava no dia t (os dias seguintes ainda não existiam)."""
    return Matriz(m.dias[:t], m.retornos[:t], m.exposicao[:t], m.comprado[:t], m.entradas, m.combos,
                  {k: v[:t] for k, v in m.mercado.items()})


def parametros(**mudancas):
    p = {"a_cada_dias": 30, "dias_minimos": 90, "dias_maximos": 180, "confianca": 0.95, "amostras": 600,
         "bloco": 10, "maximo_desafiantes": 6, "busca": {}, "quantas": 4, "minimo_operacoes": 8, "treino_meses": 12,
         "limite_queda": 0.35, "taxa": 0.001, "slippage": 0.002}
    p.update(mudancas)
    return p


@pytest.fixture
def escolha(monkeypatch):
    """Troca a escolha do mês por uma fila de respostas prontas (a escolha de verdade é testada na etapa 9)."""
    fila = []
    monkeypatch.setattr(aprendizado, "escolher", lambda *a, **k: fila.pop(0) if fila else [])
    return fila


def retornos_com_vantagem(dias, semente, vantagem=0.003):
    rng = np.random.default_rng(semente)
    campea = rng.normal(0.0, 0.01, dias)
    desafiante = rng.normal(0.0, 0.01, dias) + vantagem
    return np.column_stack([campea, desafiante])


def test_desafiante_com_vantagem_vira_campea_so_depois_dos_dias_minimos(escolha):
    m = matriz(retornos_com_vantagem(400, 1))
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha.append([B])
    eventos = aprendizado.rodada(estado, ate(m, 130), parametros(), 0)  # 30 dias depois: escolha do mês
    assert [d["estrategias"] for d in estado["desafiantes"]] == [[B]] and "Desafiante 1 entrou em teste" in eventos[0]
    desde = estado["desafiantes"][0]["desde"]
    assert desde == int(m.dias[130])  # o teste começa no dia seguinte ao último dado
    aprendizado.rodada(estado, ate(m, 130 + 89), parametros(), 0)
    assert estado["campea"]["estrategias"] == [A] and estado["desafiantes"][0]["medida"]["p"] is None
    eventos = aprendizado.rodada(estado, ate(m, 130 + 90), parametros(), 0)
    assert estado["campea"]["estrategias"] == [B] and not estado["desafiantes"]
    assert estado["campea"]["desde"] == int(m.dias[219]) + DIA and estado["campea"]["em_teste_desde"] == desde
    assert any("Troca de estratégia: desafiante 1 provou em 90 dias" in x for x in eventos)
    assert estado["historico"][0]["estrategias"] == [A] and estado["historico"][0]["ate"] == estado["campea"]["desde"]
    assert estado["encerradas"][0]["situacao"] == "promovida"


def test_quem_nao_prova_sai_depois_do_prazo(escolha):
    rng = np.random.default_rng(2)
    r = rng.normal(0.0, 0.01, (600, 2))
    m = matriz(r)
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha.append([B])
    aprendizado.rodada(estado, ate(m, 130), parametros(), 0)  # 30 dias depois: a escolha do mês
    for t in range(131, 130 + 182):  # a fila de escolhas está vazia: nenhuma desafiante nova entra
        aprendizado.rodada(estado, ate(m, t), parametros(), 0)
    assert estado["campea"]["estrategias"] == [A] and not estado["desafiantes"]
    assert estado["encerradas"][-1]["motivo"] == "não provou até o último julgamento (180 dias)"
    assert estado["encerradas"][-1]["encerrada_em"] == int(m.dias[130 + 180 - 1]) + DIA  # saiu no dia do último
    assert estado["eventos"][-1]["tipo"] == "descarte"


def test_julga_so_nos_marcos_e_cada_marco_uma_vez(escolha):
    m = matriz(np.random.default_rng(12).normal(0.0, 0.01, (500, 2)))
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha.append([B])
    aprendizado.rodada(estado, ate(m, 130), parametros(), 0)
    julgados_em = []
    for t in range(131, 130 + 181):
        aprendizado.rodada(estado, ate(m, t), parametros(a_cada_dias=30), 0)
        d = estado["desafiantes"][0] if estado["desafiantes"] else None
        if d and d["medida"]["marco"] is not None:
            julgados_em.append(d["medida"]["dias"])
    assert julgados_em == [90, 120, 150] and aprendizado.marcos(parametros()) == 4  # o de 180 encerra o teste
    assert not estado["desafiantes"] and estado["encerradas"][-1]["marcos_julgados"] == [0, 1, 2, 3]
    assert estado["encerradas"][-1]["ultimo_julgamento"]["dias"] == 180


def test_marco_perdido_com_o_pc_desligado_nao_volta(escolha):
    m = matriz(np.random.default_rng(13).normal(0.0, 0.01, (500, 2)))
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha.append([B])
    aprendizado.rodada(estado, ate(m, 130), parametros(), 0)
    aprendizado.rodada(estado, ate(m, 130 + 100), parametros(), 0)  # o PC só voltou com 100 dias: julga o marco 0
    aprendizado.rodada(estado, ate(m, 130 + 175), parametros(), 0)  # e depois com 175: julga o marco 2, não o 1
    assert estado["desafiantes"][0]["marcos_julgados"] == [0, 2]


def test_queda_acima_do_limite_impede_a_troca(escolha):
    r = retornos_com_vantagem(400, 3, vantagem=0.006)
    r[150:156, 1] = -0.12  # um tombo de mais de 50% no meio do teste
    m = matriz(r)
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha.append([B])
    aprendizado.rodada(estado, ate(m, 130), parametros(), 0)
    aprendizado.rodada(estado, ate(m, 260), parametros(), 0)
    x = estado["desafiantes"][0]["medida"]
    assert x["resultado"] > x["campea"] and x["queda"] < -0.35 and not x["passou"]
    assert estado["campea"]["estrategias"] == [A]


def test_mais_desafiantes_deixa_a_prova_mais_exigente(escolha):
    m = matriz(np.column_stack([retornos_com_vantagem(400, 4), retornos_com_vantagem(400, 5)[:, 1]]))
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha += [[B], [C]]
    aprendizado.rodada(estado, ate(m, 130), parametros(confianca=0.99999), 0)
    aprendizado.rodada(estado, ate(m, 160), parametros(confianca=0.99999), 0)
    medidas = aprendizado.julgar(estado, ate(m, 260), parametros(), int(m.dias[259]) + DIA,
                                 lambda i, d: np.random.default_rng(i))
    assert [x["limite"] for x in medidas] == [pytest.approx(0.05 / 4 / 2), pytest.approx(0.05 / 4 / 2)]
    so_uma = aprendizado.julgar(estado, ate(m, 220), parametros(), int(m.dias[219]) + DIA,
                                lambda i, d: np.random.default_rng(i))
    assert so_uma[0]["limite"] == pytest.approx(0.05 / 4) and so_uma[1]["limite"] is None  # a segunda ainda não tem 90 dias


def test_o_julgamento_nao_olha_antes_do_desde(escolha):
    r = retornos_com_vantagem(400, 6)
    m = matriz(r)
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha.append([B])
    aprendizado.rodada(estado, ate(m, 130), parametros(), 0)  # 30 dias depois: a escolha do mês
    loucos = r.copy()
    loucos[:130, 1] = np.random.default_rng(9).normal(0.2, 0.3, 130)  # o passado da desafiante, completamente outro
    outra = json.loads(json.dumps(estado))
    p = parametros(a_cada_dias=1000, dias_minimos=60)
    aprendizado.rodada(estado, ate(m, 200), p, 0, semente=1)
    aprendizado.rodada(outra, ate(matriz(loucos), 200), p, 0, semente=1)
    assert json.dumps(estado, sort_keys=True) == json.dumps(outra, sort_keys=True)


def test_escolha_igual_ou_vazia_nao_cria_desafiante(escolha):
    m = matriz(np.zeros((300, 2)))
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha += [[A], []]
    assert "igual a uma que já está valendo" in aprendizado.rodada(estado, ate(m, 130), parametros(), 0)[0]
    assert "nenhuma combinação passou" in aprendizado.rodada(estado, ate(m, 160), parametros(), 0)[0]
    assert not estado["desafiantes"] and aprendizado.rodada(estado, ate(m, 170), parametros(), 0) == []


def test_no_maximo_n_desafiantes(escolha):
    m = matriz(np.zeros((400, 3)))
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    escolha += [[B], [C], [B, C]]
    for t in (130, 160, 190):
        aprendizado.rodada(estado, ate(m, t), parametros(maximo_desafiantes=2), 0)
    assert [d["id"] for d in estado["desafiantes"]] == [2, 3]
    assert estado["encerradas"][0]["motivo"] == "saiu para dar lugar a uma mais nova"


def test_voltar_para_a_campea_anterior(escolha):
    m = matriz(retornos_com_vantagem(400, 1))
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    with pytest.raises(SystemExit):
        aprendizado.voltar(estado, int(m.dias[120]), 0)
    escolha.append([B])
    aprendizado.rodada(estado, ate(m, 130), parametros(), 0)  # 30 dias depois: a escolha do mês
    aprendizado.rodada(estado, ate(m, 220), parametros(a_cada_dias=1000), 0)
    assert estado["campea"]["estrategias"] == [B]
    aprendizado.voltar(estado, int(m.dias[230]), 5)
    assert estado["campea"]["estrategias"] == [A] and "volta manual" in estado["campea"]["motivo"]
    assert [h["estrategias"] for h in estado["historico"]] == [[A], [B]]
    aprendizado.voltar(estado, int(m.dias[240]), 6)  # voltar de novo desfaz a volta
    assert estado["campea"]["estrategias"] == [B] and estado["eventos"][-1]["tipo"] == "volta"


def test_estrategia_que_saiu_da_grade_vira_aviso():
    m = matriz(np.zeros((200, 2)))
    sumida = {"familia": "explosao", "parametros": {"volume": 9}, "descricao": "Sumida"}
    estado = aprendizado.novo_estado([A, sumida], int(m.dias[100]), "etapa 7", 0)
    eventos = aprendizado.rodada(estado, ate(m, 110), parametros(), 0)
    assert "não estão mais na grade" in eventos[0] and "Sumida" in eventos[0]


def test_dados_mais_velhos_que_a_ultima_rodada_param(escolha):
    m = matriz(np.zeros((200, 2)))
    estado = aprendizado.novo_estado([A], int(m.dias[100]), "etapa 7", 0)
    aprendizado.rodada(estado, ate(m, 150), parametros(), 0)
    with pytest.raises(SystemExit):
        aprendizado.rodada(estado, ate(m, 140), parametros(), 0)


def test_curva_em_partes_iguais_e_caixa():
    r = np.column_stack([np.full(10, 0.01), np.full(10, -0.01)])
    m = matriz(r)
    dias, v = aprendizado.curva(m, [A, B], int(m.dias[2]), int(m.dias[6]), 0.001, 0.002)
    assert list(dias) == list(m.dias[2:6])
    assert v == pytest.approx((1.01 ** np.arange(1, 5) + 0.99 ** np.arange(1, 5)) / 2)
    assert list(aprendizado.curva(m, [], int(m.dias[2]), int(m.dias[6]), 0.001, 0.002)[1]) == [1, 1, 1, 1]
    assert aprendizado.retornos([1.01, 1.0201]) == pytest.approx([0.01, 0.01])
    assert aprendizado.queda_maxima([1.1, 0.88, 1.2]) == pytest.approx(-0.2)
    assert aprendizado.queda_maxima([]) == 0.0


def test_curva_cobra_entrar_e_sair_de_quem_estava_comprado():
    r = np.zeros((10, 1))
    comprado = np.ones((10, 1), dtype=bool)
    m = matriz(r, comprado)
    _, v = aprendizado.curva(m, [A], int(m.dias[2]), int(m.dias[6]), 0.001, 0.002)
    entrar, sair = (1 - 0.001) / (1 + 0.002), (1 - 0.002) * (1 - 0.001)
    assert v[0] == pytest.approx(entrar) and v[-1] == pytest.approx(entrar * sair)


def test_prova_quase_nunca_chama_sorte_de_vantagem():
    rng = np.random.default_rng(10)
    pequenos = 0
    for k in range(120):
        r = rng.normal(0.0, 0.01, (120, 2))
        if aprendizado.prova(r[:, 1], r[:, 0], 400, 10, np.random.default_rng(k)) <= 0.05:
            pequenos += 1
    assert pequenos <= 14  # o esperado é 5% (6 de 120); folga para o acaso do próprio teste


def test_prova_acha_vantagem_plantada_e_casos_extremos():
    r = retornos_com_vantagem(150, 11, vantagem=0.004)
    assert aprendizado.prova(r[:, 1], r[:, 0], 1000, 10, np.random.default_rng(0)) < 0.01
    assert aprendizado.prova(r[:, 0], r[:, 1], 1000, 10, np.random.default_rng(0)) > 0.9
    assert aprendizado.prova(np.full(5, 0.01), np.zeros(5), 100, 10, np.random.default_rng(0)) == 0.0
    assert aprendizado.prova(np.zeros(5), np.zeros(5), 100, 10, np.random.default_rng(0)) == 1.0
    assert aprendizado.prova([0.01], [0.0], 100, 10, np.random.default_rng(0)) == 1.0


def test_a_regra_inteira_deixa_passar_no_maximo_1_em_20_sem_vantagem():
    """Quatro olhadas (90, 120, 150 e 180 dias) com o limite dividido por 4: sorte pura passa pouco."""
    p = parametros()
    limite = (1 - p["confianca"]) / aprendizado.marcos(p)
    passaram = 0
    for k in range(150):
        rng = np.random.default_rng(100 + k)
        campea, desafiante = rng.normal(0.0, 0.01, 180), rng.normal(0.0, 0.01, 180)
        for dias in (90, 120, 150, 180):
            vd, vc = np.cumprod(1 + desafiante[:dias]), np.cumprod(1 + campea[:dias])
            pv = aprendizado.prova(desafiante[:dias], campea[:dias], 300, 10, np.random.default_rng([k, dias]))
            if pv <= limite and vd[-1] > vc[-1]:
                passaram += 1
                break
    assert passaram <= 12  # o máximo esperado é 5% (7 de 150); folga para o acaso do próprio teste


def test_proximo_marco():
    p = parametros()
    assert [aprendizado.proximo_marco(d, p) for d in (0, 89, 90, 119, 120, 179, 180, 200)] == \
        [90, 90, 120, 120, 150, 180, None, None]
