"""Avisos no Telegram: a chave nunca aparece, mensagens longas são cortadas entre linhas e erros viram frases."""

import json

import pytest

from robo import telegram
from telegram_falso import TOKEN, TelegramFalso, arquivo_de_chave


def test_carregar_explica_o_que_falta(tmp_path):
    chaves, motivo = telegram.carregar(tmp_path / "nao_existe.json")
    assert chaves is None and "sem o arquivo" in motivo
    ruim = tmp_path / "ruim.json"
    ruim.write_text("{token:", encoding="utf-8")
    assert "não é um JSON válido" in telegram.carregar(ruim)[1]
    sem_token = tmp_path / "sem_token.json"
    sem_token.write_text(json.dumps({"chat_id": 1}), encoding="utf-8")
    assert "falta o token" in telegram.carregar(sem_token)[1]


def test_carregar_aceita_chat_id_numero(tmp_path):
    caminho = tmp_path / "t.json"
    caminho.write_text(json.dumps({"token": TOKEN, "chat_id": 987654321}), encoding="utf-8")
    assert telegram.carregar(caminho) == ((TOKEN, "987654321"), None)


def test_arquivo_do_bloco_de_notas_com_bom(tmp_path):
    caminho = tmp_path / "t.json"
    caminho.write_bytes(b"\xef\xbb\xbf" + json.dumps({"token": TOKEN, "chat_id": "1"}).encode("utf-8"))
    assert telegram.carregar(caminho)[0] == (TOKEN, "1")
    caminho.write_text("[1, 2]", encoding="utf-8")
    assert "precisa ter o formato" in telegram.carregar(caminho)[1]


def test_caminho_padrao_fica_fora_do_projeto():
    caminho = telegram.caminho_padrao()
    assert caminho.parts[-2:] == ("robo-cripto-chaves", "telegram.json")
    assert "crypto-backtest-lab" not in str(caminho)


def test_enviar_manda_em_html_e_sem_som_quando_pedido(tmp_path):
    falso = TelegramFalso()
    ok, frase = telegram.enviar(TOKEN, "42", "<b>oi</b>", abrir_url=falso, silencioso=True)
    assert ok and frase == "mensagem enviada"
    campos = falso.pedidos[0]["campos"]
    assert campos == {"chat_id": "42", "parse_mode": "HTML", "disable_notification": "true", "text": "<b>oi</b>"}
    telegram.enviar(TOKEN, "42", "oi", abrir_url=falso)
    assert "disable_notification" not in falso.pedidos[1]["campos"]


def test_mensagem_longa_e_cortada_entre_linhas():
    linhas = [f"<b>linha {k}</b> " + "x" * 90 for k in range(120)]
    falso = TelegramFalso()
    ok, _ = telegram.enviar(TOKEN, "42", "\n".join(linhas), abrir_url=falso)
    partes = falso.mensagens()
    assert ok and len(partes) >= 3
    assert all(len(p) <= telegram.LIMITE for p in partes)
    assert [linha for p in partes for linha in p.split("\n")] == linhas  # nada perdido, nada partido


def test_linha_gigante_tambem_cabe():
    partes = telegram.pedacos("y" * 9000)
    assert [len(p) for p in partes] == [4000, 4000, 1000]


def test_recusa_do_telegram_vira_frase_sem_a_chave():
    ok, frase = telegram.enviar(TOKEN, "42", "oi", abrir_url=TelegramFalso(falha="recusa"))
    assert not ok and frase == "o Telegram recusou: Bad Request: chat not found"


def test_erro_de_rede_nunca_mostra_a_chave():
    ok, frase = telegram.enviar(TOKEN, "42", "oi", abrir_url=TelegramFalso(falha="rede"))
    assert not ok and "URLError" in frase
    assert TOKEN not in frase and "***" in frase  # o erro trazia o endereço com a chave dentro


def test_sem_chat_id_nao_tenta_mandar():
    falso = TelegramFalso()
    ok, frase = telegram.enviar(TOKEN, "", "oi", abrir_url=falso)
    assert not ok and "--descobrir-chat" in frase and not falso.pedidos


def test_descobrir_chats_le_as_conversas():
    atualizacoes = [
        {"update_id": 1, "message": {"chat": {"id": 987654321, "first_name": "William", "type": "private"}}},
        {"update_id": 2, "message": {"chat": {"id": 987654321, "first_name": "William", "type": "private"}}},
        {"update_id": 3, "channel_post": {"chat": {"id": -100123, "title": "Robô", "type": "channel"}}},
        {"update_id": 4, "edited_message": {"chat": {"id": 5}}},
    ]
    chats = telegram.descobrir_chats(TOKEN, abrir_url=TelegramFalso(atualizacoes=atualizacoes))
    assert chats == [("-100123", "Robô"), ("987654321", "William")]


def test_descobrir_chats_com_erro_sai_explicando_sem_a_chave():
    with pytest.raises(SystemExit) as erro:
        telegram.descobrir_chats(TOKEN, abrir_url=TelegramFalso(falha="rede"))
    assert "Não consegui falar com o Telegram" in str(erro.value) and TOKEN not in str(erro.value)


def test_arquivo_de_chave_do_teste(tmp_path):
    caminho = arquivo_de_chave(tmp_path)
    assert telegram.carregar(caminho)[0] == (TOKEN, "987654321")
