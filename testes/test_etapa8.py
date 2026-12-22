"""Teste de ponta a ponta da etapa 8: radar, Telegram de mentira, mudança, resumo do dia e a chave escondida."""

import json
from datetime import datetime

import pytest

import etapa8
from cesta_falsa import corretoras
from robo import paper
from contexto_falso import FundingFalso, baixar_falso
from telegram_falso import TOKEN, TelegramFalso, arquivo_de_chave
from test_etapa7 import configuracao as configuracao7


def configuracao(tmp_path, **mudancas):
    base = dict(PASTA_DO_PAPER=str(tmp_path / "paper"), TELEGRAM_CHAVES=str(arquivo_de_chave(tmp_path)))
    base.update(mudancas)
    return configuracao7(**base)


def _ms(dia, hora):
    return int(datetime(2026, 12, dia, hora).timestamp() * 1000)


@pytest.fixture
def ambiente(tmp_path):
    criar, pesquisa = corretoras()
    kw = {"criar_corretora": criar, "baixar": baixar_falso,
          "criar_derivativos": lambda nome: FundingFalso(pesquisa.agora)}
    return tmp_path, configuracao(tmp_path), kw


def test_ponta_a_ponta(ambiente, capsys):
    pasta, cfg, kw = ambiente
    falso = TelegramFalso()
    info, caminho = etapa8.executar(cfg, pasta, abrir=False, abrir_url=falso, agora_ms=_ms(22, 7), **kw)
    saida = capsys.readouterr().out
    assert "Vou rodar a etapa 7 primeiro" in saida  # sem a cesta, a etapa 7 roda antes, sozinha
    assert (pasta / "resultados" / "estrategias_etapa7.json").exists()
    assert info["sinais"] and all(s["origem"] == "cesta" for s in info["sinais"])
    assert len(falso.mensagens()) == 1 and "Aviso (primeira rodada): mensagem enviada" in saida
    texto = falso.mensagens()[0]
    assert texto.startswith("<b>Robô cripto · radar</b>") and "(em observação)" in texto
    assert "<b>Cesta · escolhidas pela etapa 7</b>" in texto and "Chance de ser real" in texto
    assert falso.pedidos[0]["campos"]["chat_id"] == "987654321"
    assert "disable_notification" not in falso.pedidos[0]["campos"]  # às 7h já passou do silêncio

    html = caminho.read_text(encoding="utf-8")
    for secao in ['id="resumo"', 'id="sinais"', 'id="mensagem"', 'id="avisos"', 'id="glossario"']:
        assert secao in html
    assert "None" not in html and "NaN" not in html and "Em observação" in html
    estado = json.loads((pasta / "paper" / "radar_estado.json").read_text(encoding="utf-8"))
    for lugar in (saida, html, json.dumps(estado)):
        assert TOKEN not in lugar


def test_segunda_rodada_sem_mudanca_nao_manda_e_o_resumo_chega_depois_das_8(ambiente, capsys):
    pasta, cfg, kw = ambiente
    falso = TelegramFalso()
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=falso, agora_ms=_ms(22, 6), **kw)
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=falso, agora_ms=_ms(22, 7), **kw)
    assert len(falso.mensagens()) == 1 and "Sem aviso: nada mudou." in capsys.readouterr().out
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=falso, agora_ms=_ms(22, 9), **kw)
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=falso, agora_ms=_ms(22, 10), **kw)
    assert len(falso.mensagens()) == 2  # o resumo das 9h, e mais nada no mesmo dia
    etapa8.executar(cfg, pasta, abrir=False, forcar=True, abrir_url=falso, agora_ms=_ms(22, 11), **kw)
    assert len(falso.mensagens()) == 3


def test_de_madrugada_chega_sem_som(ambiente):
    pasta, cfg, kw = ambiente
    falso = TelegramFalso()
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=falso, agora_ms=_ms(22, 3), **kw)
    assert falso.pedidos[0]["campos"]["disable_notification"] == "true"


def test_telegram_fora_do_ar_tenta_de_novo_sem_mostrar_a_chave(ambiente, capsys):
    pasta, cfg, kw = ambiente
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=TelegramFalso(falha="rede"), agora_ms=_ms(22, 9), **kw)
    saida = capsys.readouterr().out
    assert "não consegui mandar" in saida and TOKEN not in saida
    falso = TelegramFalso()
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=falso, agora_ms=_ms(22, 10), **kw)
    assert len(falso.mensagens()) == 1  # a mensagem que falhou foi na rodada seguinte


def test_sem_telegram_configurado_o_radar_funciona(tmp_path, capsys):
    criar, pesquisa = corretoras()
    cfg = configuracao(tmp_path, TELEGRAM_CHAVES=str(tmp_path / "nao_existe.json"))
    info, caminho = etapa8.executar(cfg, tmp_path, abrir=False, criar_corretora=criar, baixar=baixar_falso,
                                    criar_derivativos=lambda nome: FundingFalso(pesquisa.agora), agora_ms=_ms(22, 9))
    assert "Telegram não configurado: sem o arquivo" in capsys.readouterr().out
    assert not info["telegram_ok"] and "não configurado" in caminho.read_text(encoding="utf-8")


def test_inclui_a_carteira_do_paper_trading(ambiente):
    pasta, cfg, kw = ambiente
    conta = {"versao": paper.VERSAO, "fatias": [
        {"par": "SOL/USDT", "timeframe": "4h", "familia": "medias", "descricao": "Médias 15/50 + filtro 200 · stop 5%",
         "pendente": None, "aberta": {"ts": _ms(20, 8), "preco": 182.4}, "stop": 173.28}]}
    (pasta / "paper").mkdir(parents=True)
    (pasta / "paper" / "conta.json").write_text(json.dumps(conta), encoding="utf-8")
    falso = TelegramFalso()
    info, caminho = etapa8.executar(cfg, pasta, abrir=False, abrir_url=falso, agora_ms=_ms(22, 9), **kw)
    texto = falso.mensagens()[0]
    assert "Paper trading (etapa 5)" in texto and "SOL/USDT 4h · Médias 15/50" in texto
    assert "comprado desde 20/12/2026 08:00 a 182,40; stop 173,28" in texto
    assert "Paper trading (etapa 5)" in caminho.read_text(encoding="utf-8")


def test_offline_nao_manda_nada(ambiente, capsys):
    pasta, cfg, kw = ambiente
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=TelegramFalso(), agora_ms=_ms(22, 9), **kw)
    falso = TelegramFalso()
    info, _ = etapa8.executar(cfg, pasta, offline=True, abrir=False, abrir_url=falso, agora_ms=_ms(22, 10))
    assert not falso.pedidos and info["sinais"] and "modo offline não manda mensagem" in capsys.readouterr().out


def test_testar_e_descobrir_chat(tmp_path, capsys):
    cfg = configuracao(tmp_path)
    falso = TelegramFalso(atualizacoes=[{"message": {"chat": {"id": 987654321, "first_name": "William"}}}])
    assert etapa8.testar_telegram(cfg, abrir_url=falso)
    assert etapa8.descobrir_chat(cfg, abrir_url=falso) == [("987654321", "William")]
    saida = capsys.readouterr().out
    assert "Deu certo: mensagem enviada." in saida and "987654321  (William)" in saida and TOKEN not in saida
    assert etapa8.descobrir_chat(cfg, abrir_url=TelegramFalso()) == []
    assert "mande um 'oi' para o seu bot" in capsys.readouterr().out


def test_sem_arquivo_da_chave_explica_onde_esta_o_passo_a_passo(tmp_path):
    cfg = configuracao(tmp_path, TELEGRAM_CHAVES=str(tmp_path / "nao_existe.json"))
    with pytest.raises(SystemExit) as erro:
        etapa8.testar_telegram(cfg, abrir_url=TelegramFalso())
    assert "LEIA-ME" in str(erro.value)


def test_validar(tmp_path):
    for errado, trecho in [({"RADAR_HORA_DO_RESUMO": 24}, "RADAR_HORA_DO_RESUMO"),
                           ({"RADAR_SILENCIO": (23,)}, "RADAR_SILENCIO"),
                           ({"TELEGRAM_CHAVES": 5}, "TELEGRAM_CHAVES")]:
        with pytest.raises(SystemExit) as erro:
            etapa8.validar(configuracao(tmp_path, **errado))
        assert trecho in str(erro.value)
    assert etapa8.validar(configuracao(tmp_path, RADAR_SILENCIO=None))["silencio"] is None


def test_silencio():
    assert etapa8.em_silencio(_ms(22, 23), (23, 7)) and etapa8.em_silencio(_ms(22, 3), (23, 7))
    assert not etapa8.em_silencio(_ms(22, 7), (23, 7)) and not etapa8.em_silencio(_ms(22, 12), (23, 7))
    assert etapa8.em_silencio(_ms(22, 3), (1, 5)) and not etapa8.em_silencio(_ms(22, 5), (1, 5))
    assert not etapa8.em_silencio(_ms(22, 3), None)


def test_sempre_ligado_continua_depois_de_um_erro(ambiente, capsys):
    pasta, cfg, kw = ambiente
    relogio = iter(range(1_800_000_000, 1_800_000_000 + 10**7, 1800))
    chamadas = []
    rodadas = []
    original = etapa8.executar

    def executar_falso(*a, **k):
        rodadas.append(1)
        if len(rodadas) == 2:
            raise SystemExit("A internet caiu. Confira e rode de novo.")
        return original(*a, **{**k, "abrir_url": TelegramFalso(), "agora_ms": _ms(22, 9)})

    etapa8.executar = executar_falso
    try:
        feitas = etapa8.sempre(cfg, pasta, abrir=False, relogio=lambda: next(relogio), dormir=lambda s: None,
                               maximo=3, acordado=lambda ligar: chamadas.append(ligar) or True, **kw)
    finally:
        etapa8.executar = original
    saida = capsys.readouterr().out
    assert feitas == 3 and chamadas == [True, False]
    assert "Esta rodada não rodou: a internet caiu. Tento de novo na próxima, sozinho." in saida
    assert "Próxima rodada às" in saida
