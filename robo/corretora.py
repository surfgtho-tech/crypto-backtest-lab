"""
A corretora de verdade (etapas 11 e 12): a OKX da Europa (eea.okx.com), pelo ccxt.

A chave fica num arquivo NO SEU PC, fora do projeto, que você mesmo cria:
    <sua pasta de usuário>/robo-cripto-chaves/okx_demo.json
    {"apiKey": "...", "secret": "...", "password": "a passphrase que você escolheu na OKX"}
O robô nunca mostra a chave na tela nem grava em relatório ou registro; toda mensagem de erro passa por
um filtro que troca as três partes por ***.

Na conta demo, o robô SEMPRE liga o modo de simulação da OKX (o cabeçalho x-simulated-trading: 1) e
confere que ele está ligado antes de cada ordem. Uma chave demo não funciona na conta de verdade, nem o
contrário.
"""

import json
from pathlib import Path

CAMPOS = ("apiKey", "secret", "password")
CABECALHO_DEMO = "x-simulated-trading"


class ErroDaCorretora(Exception):
    """Um erro da corretora, já com a chave escondida."""


def caminho_padrao(nome="okx_demo.json"):
    return Path.home() / "robo-cripto-chaves" / nome


def carregar_chaves(caminho=None, nome="okx_demo.json"):
    """({"apiKey", "secret", "password"}, None), ou (None, motivo) se falta o arquivo ou alguma parte."""
    caminho = Path(caminho) if caminho else caminho_padrao(nome)
    if not caminho.exists():
        return None, f"sem o arquivo {caminho}"
    try:
        dados = json.loads(caminho.read_text(encoding="utf-8-sig"))
    except (ValueError, OSError):
        return None, f"o arquivo {caminho} não é um JSON válido"
    if not isinstance(dados, dict):
        return None, f"o arquivo {caminho} precisa ter o formato {{\"apiKey\": ..., \"secret\": ..., \"password\": ...}}"
    faltando = [c for c in CAMPOS if not str(dados.get(c) or "").strip()]
    if faltando:
        return None, f"falta {', '.join(faltando)} no arquivo {caminho}"
    return {c: str(dados[c]).strip() for c in CAMPOS}, None


def mascarar(texto, chaves):
    texto = str(texto)
    for valor in (chaves or {}).values():
        if valor and len(valor) >= 4:
            texto = texto.replace(valor, "***")
    return texto


def criar_okx(config):
    import ccxt
    return ccxt.myokx(config)


class Corretora:
    """Uma conta na OKX da Europa, com as travas: modo conferido antes de cada ordem e chaves escondidas."""

    def __init__(self, chaves, demo=True, criar=None):
        self.demo = demo
        self._chaves = dict(chaves)
        self.ex = (criar or criar_okx)({**self._chaves, "enableRateLimit": True})
        if demo:
            self.ex.set_sandbox_mode(True)
        self.conferir_modo()

    def conferir_modo(self):
        ligado = (getattr(self.ex, "headers", None) or {}).get(CABECALHO_DEMO) == "1"
        if self.demo and not ligado:
            raise SystemExit("O modo demo da OKX não ligou. Por segurança, nenhuma ordem sai. Atualize o ccxt "
                             "(rodar_windows.bat instala de novo) e tente outra vez.")
        if not self.demo and ligado:
            raise SystemExit("A conta de verdade está com o modo demo ligado: por segurança, nenhuma ordem sai.")

    def _seguro(self, funcao, *args, **kw):
        try:
            return funcao(*args, **kw)
        except Exception as erro:  # o texto do ccxt pode trazer a requisição: sai sem a chave e sem o erro original
            raise ErroDaCorretora(mascarar(f"{type(erro).__name__}: {erro}", self._chaves)) from None

    def carregar(self):
        self._seguro(self.ex.load_markets)
        return self.ex.markets

    def mercado(self, par):
        return self.ex.markets.get(par)

    def minimo(self, par):
        """O menor valor de ordem (em USDC) e a menor quantidade que a corretora aceita no par."""
        m = self.mercado(par) or {}
        limites = m.get("limits") or {}
        return float((limites.get("cost") or {}).get("min") or 0.0), float((limites.get("amount") or {}).get("min") or 0.0)

    def precos(self, pares):
        tickers = self._seguro(self.ex.fetch_tickers, list(pares))
        return {p: float(t["last"]) for p, t in tickers.items() if p in pares and t.get("last")}

    def saldos(self):
        return {moeda: float(v or 0.0) for moeda, v in (self._seguro(self.ex.fetch_balance).get("free") or {}).items()}

    def _preenchimento(self, ordem, par):
        detalhe = self._seguro(self.ex.fetch_order, ordem["id"], par)
        taxa = detalhe.get("fee") or {}
        return {"id": str(detalhe.get("id") or ordem["id"]), "status": detalhe.get("status"),
                "quantidade": float(detalhe.get("filled") or 0.0), "preco": float(detalhe.get("average") or 0.0),
                "valor": float(detalhe.get("cost") or 0.0), "taxa": float(taxa.get("cost") or 0.0),
                "moeda_da_taxa": taxa.get("currency")}

    def comprar(self, par, valor):
        """Compra a mercado gastando `valor` na moeda de cotação (USDC)."""
        self.conferir_modo()
        ordem = self._seguro(self.ex.create_market_buy_order_with_cost, par, float(valor))
        return self._preenchimento(ordem, par)

    def vender(self, par, quantidade):
        """Vende a mercado `quantidade` da moeda (arredondada para o que a corretora aceita)."""
        self.conferir_modo()
        q = float(self._seguro(self.ex.amount_to_precision, par, quantidade))
        if q <= 0:
            raise ErroDaCorretora(f"quantidade pequena demais para vender em {par}")
        ordem = self._seguro(self.ex.create_market_sell_order, par, q)
        return self._preenchimento(ordem, par)
