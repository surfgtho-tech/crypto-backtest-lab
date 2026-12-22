"""Teste de ponta a ponta da etapa 10: a conta de mentira vigiada, o PARAR.txt, o religar e o radar avisando."""

import json
from datetime import datetime, timezone

import pytest

import etapa8
import etapa10
from cesta_falsa import corretoras
from contexto_falso import FundingFalso, baixar_falso
from robo import paper
from telegram_falso import TelegramFalso
from test_etapa8 import configuracao


def ms(ano, mes, dia, hora=0):
    return int(datetime(ano, mes, dia, hora, tzinfo=timezone.utc).timestamp() * 1000)


def _kw():
    criar, pesquisa = corretoras()
    return {"criar_corretora": criar, "baixar": baixar_falso,
            "criar_derivativos": lambda nome: FundingFalso(pesquisa.agora)}


def conta_de_mentira(pasta, valores_por_dia):
    """Uma conta da etapa 5 com uma rodada por dia, nos valores pedidos."""
    rodadas = [{"ts": ms(2026, 12, d, 23), "total": float(v), "fatias": [float(v)], "novas_velas": 1}
               for d, v in valores_por_dia]
    conta = {"versao": paper.VERSAO, "capital": 1000.0, "criada_ms": rodadas[0]["ts"], "rodadas": rodadas,
             "fatias": [{"par": "SOL/USDT", "timeframe": "4h", "familia": "medias", "descricao": "Médias 15/50",
                         "pendente": None, "aberta": None, "stop": None}]}
    (pasta / "paper").mkdir(parents=True, exist_ok=True)
    (pasta / "paper" / "conta.json").write_text(json.dumps(conta), encoding="utf-8")


def test_ponta_a_ponta_sem_conta_de_mentira(tmp_path, capsys):
    cfg = configuracao(tmp_path)
    info, caminho = etapa10.executar(cfg, tmp_path, abrir=False, **_kw())
    saida = capsys.readouterr().out
    assert "Ainda não existe conta de mentira" in saida and "dias sem compras novas" in saida
    sim = info["simulacao"]
    assert len(sim["com"]) == len(sim["sem"]) > 1000 and sim["de_quem"] == "a escolha da etapa 7"
    assert info["tamanhos"] and all(0.25 <= x["multiplicador"] <= 1 for x in info["tamanhos"])
    html = caminho.read_text(encoding="utf-8")
    for secao in ['id="agora"', 'id="historico"', 'id="tamanhos"', 'id="glossario"']:
        assert secao in html
    assert "None" not in html and "NaN" not in html and "Sem conta de mentira" in html


def test_a_conta_de_mentira_em_pausa(tmp_path):
    cfg = configuracao(tmp_path)
    conta_de_mentira(tmp_path, [(20, 1000), (21, 1010), (22, 950)])  # −5,9% no dia 22 (o limite é 5%)
    estado, eventos = etapa10.avaliar_agora(cfg, tmp_path, ms(2026, 12, 23, 9))
    assert estado["situacao"] == "pausado" and estado["pausa_ate"] == ms(2026, 12, 24)
    assert estado["limites"]["queda"] == 0.35 and "FUNIL" in estado["limite_de_onde"]  # sem auditoria da etapa 6
    salvo = json.loads((tmp_path / "paper" / "disjuntores_paper.json").read_text(encoding="utf-8"))
    assert salvo["situacao"] == "pausado" and eventos


def test_parar_religar_e_o_radar_avisando(tmp_path, capsys):
    cfg = configuracao(tmp_path)
    conta_de_mentira(tmp_path, [(20, 1000), (21, 1010)])
    kw = _kw()
    falso = TelegramFalso()
    etapa10.avaliar_agora(cfg, tmp_path, ms(2026, 12, 22, 8))
    etapa8.executar(cfg, tmp_path, abrir=False, abrir_url=falso, agora_ms=ms(2026, 12, 22, 9), **kw)
    assert "Conta de mentira · Disjuntores: normal." in falso.mensagens()[0]
    etapa10.parar(cfg, ms(2026, 12, 22, 10))
    assert (tmp_path / "paper" / "PARAR.txt").exists()
    etapa8.executar(cfg, tmp_path, abrir=False, abrir_url=falso, agora_ms=ms(2026, 12, 22, 11), **kw)
    texto = falso.mensagens()[1]
    assert "Disjuntores: PARADO" in texto and "<b>Novidades</b>" in texto
    assert etapa10.religar(cfg, entrada=lambda _: "não", agora_ms=ms(2026, 12, 22, 12))["situacao"] == "parado"
    assert (tmp_path / "paper" / "PARAR.txt").exists() and "continua parado" in capsys.readouterr().out
    estado = etapa10.religar(cfg, entrada=lambda _: "RELIGAR", agora_ms=ms(2026, 12, 22, 13))
    assert estado["situacao"] == "normal" and not (tmp_path / "paper" / "PARAR.txt").exists()
    estado, _ = etapa10.avaliar_agora(cfg, tmp_path, ms(2026, 12, 22, 14))
    assert estado["situacao"] == "normal"
    capsys.readouterr()
    etapa10.religar(cfg, entrada=lambda _: "RELIGAR")
    assert "não há o que religar" in capsys.readouterr().out


def test_queda_grande_para_e_continua_parada(tmp_path):
    cfg = configuracao(tmp_path)
    conta_de_mentira(tmp_path, [(10, 1000), (12, 1200), (20, 700)])
    estado, _ = etapa10.avaliar_agora(cfg, tmp_path, ms(2026, 12, 21, 1))
    assert estado["situacao"] == "parado" and "desde o topo" in estado["motivo"]
    conta_de_mentira(tmp_path, [(10, 1000), (12, 1200), (20, 700), (21, 1300)])
    estado, _ = etapa10.avaliar_agora(cfg, tmp_path, ms(2026, 12, 22, 1))
    assert estado["situacao"] == "parado"


def test_limite_de_queda():
    p = {"queda_config": None, "limite_config": 0.35}
    assert etapa10.limite_de_queda(p, None) == (0.35, "o limite de queda da carteira (FUNIL do config.py)")
    auditoria = {"limites_para_disjuntores": {"queda_1_em_20_anos": -0.30}}
    assert etapa10.limite_de_queda(p, auditoria) == (0.30, "a queda de 1 em 20 anos do Monte Carlo")
    assert etapa10.limite_de_queda(p, {"limites_para_disjuntores": {"queda_1_em_20_anos": -0.45}})[0] == 0.35
    assert etapa10.limite_de_queda({**p, "queda_config": 0.2}, auditoria) == (0.2, "QUEDA_PARA_PARAR do config.py")


def test_validar(tmp_path):
    for errado, trecho in [({"PERDA_MAXIMA_DIA": 3}, "PERDA_MAXIMA_DIA"), ({"QUEDA_PARA_PARAR": 0}, "QUEDA_PARA_PARAR"),
                           ({"VOLATILIDADE_JANELA_DIAS": 5}, "VOLATILIDADE_JANELA_DIAS"),
                           ({"TAMANHO_MINIMO": 1.5}, "TAMANHO_MINIMO")]:
        with pytest.raises(SystemExit) as erro:
            etapa10.validar(configuracao(tmp_path, **errado))
        assert trecho in str(erro.value)


def test_a_rodada_completa_confere_os_disjuntores(tmp_path, capsys, monkeypatch):
    cfg = configuracao(tmp_path)
    conta_de_mentira(tmp_path, [(20, 1000), (21, 1010)])
    kw = _kw()
    chamadas = []
    monkeypatch.setattr(etapa8.etapa5, "executar", lambda *a, **k: chamadas.append("paper"))  # testado na etapa 5
    etapa8.rodada_completa(cfg, tmp_path, abrir=False, abrir_url=TelegramFalso(), agora_ms=ms(2026, 12, 22, 9), **kw)
    assert chamadas == ["paper"] and "Disjuntores: normal." in capsys.readouterr().out
    assert (tmp_path / "paper" / "disjuntores_paper.json").exists()
