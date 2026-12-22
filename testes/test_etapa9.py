"""Teste de ponta a ponta da etapa 9: a campeã nasce da etapa 7, o tempo passa e o radar segue a campeã."""

import json
from datetime import datetime

import pytest

import etapa8
import etapa9
from cesta_falsa import DIA, INICIO_2021, corretoras
from contexto_falso import FundingFalso, baixar_falso
from robo import aprendizado
from telegram_falso import TelegramFalso
from test_etapa8 import configuracao


def _ms(dia, hora):
    return int(datetime(2026, 12, dia, hora).timestamp() * 1000)


def _kw(dias):
    criar, pesquisa = corretoras(dias=dias)
    return {"criar_corretora": criar, "baixar": baixar_falso,
            "criar_derivativos": lambda nome: FundingFalso(pesquisa.agora)}, pesquisa


def test_ponta_a_ponta(tmp_path, capsys):
    cfg = configuracao(tmp_path)
    kw, pesquisa = _kw(2100)
    info, caminho = etapa9.executar(cfg, tmp_path, abrir=False, **kw)
    saida = capsys.readouterr().out
    assert "Vou rodar a etapa 7 primeiro" in saida and "Primeira rodada: a campeã é a escolha da etapa 7" in saida
    e7 = json.loads((tmp_path / "resultados" / "estrategias_etapa7.json").read_text(encoding="utf-8"))
    estado = json.loads((tmp_path / "paper" / "aprendizado.json").read_text(encoding="utf-8"))
    assert estado["campea"]["estrategias"] == e7["escolhidas_agora"]
    assert estado["ultima_rodada"] == int(info["m"].dias[-1]) and len(info["m"].combos) == 2 * 2 * 2 * 3 + 2 * 3
    html = caminho.read_text(encoding="utf-8")
    for secao in ['id="resumo"', 'id="campea"', 'id="desafiantes"', 'id="historico"', 'id="glossario"']:
        assert secao in html
    assert "None" not in html and "NaN" not in html and "Campeã desde" in html


def test_o_tempo_passa_e_a_escolha_do_mes_acontece(tmp_path, capsys):
    cfg = configuracao(tmp_path)
    kw, _ = _kw(2060)
    etapa9.executar(cfg, tmp_path, abrir=False, **kw)
    capsys.readouterr()
    kw, _ = _kw(2100)  # 40 dias depois
    info, caminho = etapa9.executar(cfg, tmp_path, abrir=False, **kw)
    estado = info["estado"]
    tipos = [x["tipo"] for x in estado["eventos"]]
    assert "escolha" in tipos or "nova" in tipos  # a escolha do mês rodou (nova desafiante ou igual à campeã)
    assert estado["ultima_escolha"] == int(info["m"].dias[-1]) + DIA
    if estado["desafiantes"]:
        d = estado["desafiantes"][0]
        assert d["desde"] == estado["ultima_escolha"] and d["medida"]["dias"] == 0
        assert "Desafiante 1: começa a contar em" in capsys.readouterr().out


def test_offline_nao_grava_e_precisa_rodar(tmp_path):
    cfg = configuracao(tmp_path)
    kw, pesquisa = _kw(2100)
    agora = pesquisa.agora
    assert etapa9.precisa_rodar(cfg, agora)  # ainda não existe estado
    info, _ = etapa9.executar(cfg, tmp_path, abrir=False, agora_ms=agora, **kw)
    arquivo = tmp_path / "paper" / "aprendizado.json"
    antes = arquivo.read_text(encoding="utf-8")
    assert not etapa9.precisa_rodar(cfg, agora)  # o último fechamento já foi julgado
    assert etapa9.precisa_rodar(cfg, agora + DIA)  # fechou mais um dia
    etapa9.executar(cfg, tmp_path, offline=True, abrir=False, agora_ms=agora + DIA)
    assert arquivo.read_text(encoding="utf-8") == antes


def test_voltar(tmp_path, capsys):
    cfg = configuracao(tmp_path)
    with pytest.raises(SystemExit):
        etapa9.voltar(cfg)
    kw, _ = _kw(2100)
    info, _ = etapa9.executar(cfg, tmp_path, abrir=False, **kw)
    with pytest.raises(SystemExit) as erro:
        etapa9.voltar(cfg)
    assert "não há para onde voltar" in str(erro.value)
    arquivo = tmp_path / "paper" / "aprendizado.json"
    estado = json.loads(arquivo.read_text(encoding="utf-8"))
    antiga = {"estrategias": [], "desde": INICIO_2021, "ate": estado["campea"]["desde"], "motivo": "teste",
              "motivo_saida": "teste"}
    estado["historico"].append(antiga)
    arquivo.write_text(json.dumps(estado), encoding="utf-8")
    novo = etapa9.voltar(cfg)
    assert novo["campea"]["estrategias"] == [] and "Volta manual" in capsys.readouterr().out


def test_validar(tmp_path):
    for errado, trecho in [({"APRENDER_A_CADA_DIAS": 0}, "APRENDER_A_CADA_DIAS"),
                           ({"APRENDER_CONFIANCA": 1.0}, "APRENDER_CONFIANCA"),
                           ({"APRENDER_DIAS_MAXIMOS": 30}, "APRENDER_DIAS_MAXIMOS")]:
        with pytest.raises(SystemExit) as erro:
            etapa9.validar(configuracao(tmp_path, **errado))
        assert trecho in str(erro.value)


def test_o_radar_segue_a_campea_e_avisa_a_novidade(tmp_path, capsys):
    cfg = configuracao(tmp_path)
    kw, _ = _kw(2100)
    etapa9.executar(cfg, tmp_path, abrir=False, **kw)
    falso = TelegramFalso()
    etapa8.executar(cfg, tmp_path, abrir=False, abrir_url=falso, agora_ms=_ms(22, 9), **kw)
    texto = falso.mensagens()[0]
    assert "<b>Cesta · campeã da etapa 9 desde " in texto
    arquivo = tmp_path / "paper" / "aprendizado.json"
    estado = json.loads(arquivo.read_text(encoding="utf-8"))
    estado["eventos"].append({"ms": _ms(22, 10), "tipo": "troca", "texto": "Troca de estratégia: teste."})
    arquivo.write_text(json.dumps(estado), encoding="utf-8")
    etapa8.executar(cfg, tmp_path, abrir=False, abrir_url=falso, agora_ms=_ms(22, 11), **kw)
    assert len(falso.mensagens()) == 2 and "Aviso (novidade da etapa 9)" in capsys.readouterr().out
    assert "<b>Novidades da etapa 9</b>\n• Troca de estratégia: teste." in falso.mensagens()[1]
    etapa8.executar(cfg, tmp_path, abrir=False, abrir_url=falso, agora_ms=_ms(22, 12), **kw)
    assert len(falso.mensagens()) == 2  # a novidade já foi avisada


def test_a_rodada_completa_aprende_uma_vez_por_fechamento(tmp_path, monkeypatch):
    cfg = configuracao(tmp_path)
    kw, pesquisa = _kw(2100)
    chamadas = []
    original = etapa9.executar
    monkeypatch.setattr(etapa9, "executar", lambda *a, **k: chamadas.append(1) or original(*a, **k))
    for _ in range(2):
        etapa8.rodada_completa(cfg, tmp_path, abrir=False, abrir_url=TelegramFalso(), agora_ms=pesquisa.agora, **kw)
    assert chamadas == [1]
    assert aprendizado.VERSAO == json.loads((tmp_path / "paper" / "aprendizado.json").read_text(encoding="utf-8"))["versao"]
