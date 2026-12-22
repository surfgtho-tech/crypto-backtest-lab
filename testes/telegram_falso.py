"""Um Telegram de mentira: responde como a API de bots, sem internet, e guarda o que o robô pediu."""

import io
import json
import urllib.error
import urllib.parse

TOKEN = "123456789:AAEhBP0av28kkqAbCdEfGhIjKlMnOpQrStU"


class _Resposta:
    def __init__(self, corpo):
        self._corpo = json.dumps(corpo).encode("utf-8")

    def read(self):
        return self._corpo

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class TelegramFalso:
    """Chame como urllib.request.urlopen. `falha`: None, "recusa" (HTTP 400 com explicação) ou "rede"."""

    def __init__(self, falha=None, atualizacoes=None):
        self.falha = falha
        self.atualizacoes = atualizacoes or []
        self.pedidos = []

    def __call__(self, pedido, timeout=None):
        metodo = pedido.full_url.rsplit("/", 1)[-1]
        campos = dict(urllib.parse.parse_qsl(pedido.data.decode("utf-8")))
        self.pedidos.append({"url": pedido.full_url, "metodo": metodo, "campos": campos})
        if self.falha == "rede":
            raise urllib.error.URLError(f"sem internet para {pedido.full_url}")
        if self.falha == "recusa":
            corpo = json.dumps({"ok": False, "error_code": 400, "description": "Bad Request: chat not found"})
            raise urllib.error.HTTPError(pedido.full_url, 400, "Bad Request", {}, io.BytesIO(corpo.encode("utf-8")))
        if metodo == "getUpdates":
            return _Resposta({"ok": True, "result": self.atualizacoes})
        return _Resposta({"ok": True, "result": {"message_id": len(self.pedidos)}})

    def mensagens(self):
        return [p["campos"]["text"] for p in self.pedidos if p["metodo"] == "sendMessage"]


def arquivo_de_chave(pasta, token=TOKEN, chat_id="987654321"):
    caminho = pasta / "chaves" / "telegram.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps({"token": token, "chat_id": chat_id}), encoding="utf-8")
    return caminho
