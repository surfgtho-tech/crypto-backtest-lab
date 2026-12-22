"""
Avisos no Telegram (etapa 8).

A chave do bot fica num arquivo NO SEU PC, fora da pasta do projeto, que você mesmo cria:
    <sua pasta de usuário>/robo-cripto-chaves/telegram.json
    {"token": "o token que o @BotFather mandou", "chat_id": "o número da sua conversa"}

O robô nunca mostra a chave na tela, nem grava em relatório ou registro. Se a internet der erro,
a mensagem de erro passa por um filtro que troca a chave por ***.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API = "https://api.telegram.org/bot{token}/{metodo}"
LIMITE = 4000  # o Telegram aceita até 4096 caracteres por mensagem


def caminho_padrao():
    return Path.home() / "robo-cripto-chaves" / "telegram.json"


def carregar(caminho=None):
    """(token, chat_id), ou (None, motivo) se o arquivo não existe ou está incompleto."""
    caminho = Path(caminho) if caminho else caminho_padrao()
    if not caminho.exists():
        return None, f"sem o arquivo {caminho}"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8-sig"))  # aceita o arquivo do Bloco de Notas, com ou sem BOM
    except (ValueError, OSError):
        return None, f"o arquivo {caminho} não é um JSON válido"
    if not isinstance(dados, dict):
        return None, f"o arquivo {caminho} precisa ter o formato {{\"token\": \"...\", \"chat_id\": \"...\"}}"
    token, chat = str(dados.get("token") or "").strip(), str(dados.get("chat_id") or "").strip()
    if not token or ":" not in token:
        return None, f"falta o token do bot em {caminho}"
    return (token, chat), None


def mascarar(texto, token):
    return str(texto).replace(token, "***") if token else str(texto)


def _chamar(token, metodo, campos, abrir_url, timeout=20):
    corpo = urllib.parse.urlencode(campos).encode("utf-8")
    pedido = urllib.request.Request(API.format(token=token, metodo=metodo), data=corpo, method="POST")
    try:
        with abrir_url(pedido, timeout=timeout) as resposta:
            return json.loads(resposta.read().decode("utf-8"))
    except urllib.error.HTTPError as erro:  # o Telegram explica o erro no corpo (ex.: "chat not found")
        try:
            return json.loads(erro.read().decode("utf-8"))
        except (ValueError, OSError):
            raise erro from None


def pedacos(texto, limite=LIMITE):
    """Corta mensagens longas entre linhas, para não partir uma marca <b>...</b> no meio."""
    linhas = []
    for linha in texto.split("\n"):
        while len(linha) > limite:  # linha gigante (não acontece com as mensagens do robô)
            linhas.append(linha[:limite])
            linha = linha[limite:]
        linhas.append(linha)
    saida, atual = [], None
    for linha in linhas:
        if atual is None:
            atual = linha
        elif len(atual) + 1 + len(linha) <= limite:
            atual += "\n" + linha
        else:
            saida.append(atual)
            atual = linha
    saida.append(atual or "")
    return [p for p in saida if p.strip()] or [texto]


def enviar(token, chat_id, texto, abrir_url=urllib.request.urlopen, silencioso=False):
    """Manda uma mensagem (sem som, se `silencioso`). Devolve (deu certo, frase sem a chave)."""
    if not chat_id:
        return False, "falta o chat_id (rode com --descobrir-chat para achar o seu)"
    campos = {"chat_id": chat_id, "parse_mode": "HTML"}
    if silencioso:
        campos["disable_notification"] = "true"
    try:
        for pedaco in pedacos(texto):
            r = _chamar(token, "sendMessage", {**campos, "text": pedaco}, abrir_url)
            if not r.get("ok"):
                return False, mascarar(f"o Telegram recusou: {r.get('description', 'sem motivo')}", token)
        return True, "mensagem enviada"
    except Exception as erro:  # sem internet, chave errada, Telegram fora do ar
        return False, mascarar(f"não consegui mandar ({type(erro).__name__}: {erro})", token)


def descobrir_chats(token, abrir_url=urllib.request.urlopen):
    """As conversas que mandaram mensagem para o bot: [(chat_id, nome)]. Mande um 'oi' para o bot antes."""
    try:
        r = _chamar(token, "getUpdates", {"limit": "50"}, abrir_url)
    except Exception as erro:
        raise SystemExit(mascarar(f"Não consegui falar com o Telegram ({type(erro).__name__}: {erro}).", token))
    if not r.get("ok"):
        raise SystemExit(mascarar(f"O Telegram recusou: {r.get('description', 'confira o token')}.", token))
    chats = {}
    for item in r.get("result", []):
        conversa = (item.get("message") or item.get("channel_post") or {}).get("chat") or {}
        if "id" in conversa:
            nome = conversa.get("title") or " ".join(filter(None, (conversa.get("first_name"), conversa.get("last_name"))))
            chats[str(conversa["id"])] = nome or conversa.get("username") or "?"
    return sorted(chats.items())
