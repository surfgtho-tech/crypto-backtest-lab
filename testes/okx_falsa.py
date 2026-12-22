"""Uma OKX de mentira para as etapas 11 e 12: imita o ccxt (mercados, preços, saldos, ordens a mercado e taxas)."""

import math

CHAVES = {"apiKey": "chave-publica-1234567890", "secret": "SEGREDO-abcdefghijklmnop", "password": "minha-passphrase-99"}


class OkxFalsa:
    """Executa ordens a mercado no último preço (mais um slippage) e cobra a taxa na moeda recebida, como a OKX.

    falha: None; "compra" ou "venda" (recusa esse lado, com a chave na mensagem, para testar o filtro);
    "sem_demo" (o modo demo não liga); "rede" (a corretora não responde).
    """

    def __init__(self, precos, saldos=None, slippage=0.001, taxa=0.001, falha=None, minimo=5.0, casas=6):
        self.precos = dict(precos)
        self.saldo = {"USDC": 5000.0, **(saldos or {})}
        self.slippage, self.taxa, self.falha = slippage, taxa, falha
        self.headers = {}
        self.casas = casas
        self.markets = {f"{m}/USDC": {"symbol": f"{m}/USDC", "base": m, "quote": "USDC", "spot": True, "active": True,
                                      "limits": {"cost": {"min": minimo}, "amount": {"min": 10 ** -casas}},
                                      "precision": {"amount": 10 ** -casas}} for m in precos}
        self.pedidos, self._ordens, self.config = [], {}, None

    # --- o que o robô chama
    def set_sandbox_mode(self, ligar):
        if self.falha != "sem_demo" and ligar:
            self.headers["x-simulated-trading"] = "1"

    def load_markets(self):
        if self.falha == "rede":
            raise ConnectionError("sem resposta")
        return self.markets

    def market(self, par):
        return self.markets[par]

    def fetch_tickers(self, pares=None):
        return {f"{m}/USDC": {"last": p} for m, p in self.precos.items() if pares is None or f"{m}/USDC" in pares}

    def fetch_balance(self):
        return {"free": dict(self.saldo)}

    def amount_to_precision(self, par, quantidade):
        fator = 10 ** self.casas
        return f"{math.floor(quantidade * fator) / fator:.{self.casas}f}"

    def create_market_buy_order_with_cost(self, par, valor):
        return self._executar(par, "buy", valor=valor)

    def create_market_sell_order(self, par, quantidade):
        return self._executar(par, "sell", quantidade=quantidade)

    def fetch_order(self, id_, par):
        return self._ordens[id_]

    # --- por dentro
    def _executar(self, par, lado, valor=None, quantidade=None):
        self.pedidos.append({"par": par, "lado": lado, "valor": valor, "quantidade": quantidade,
                             "demo": self.headers.get("x-simulated-trading") == "1"})
        if (self.falha == "compra" and lado == "buy") or (self.falha == "venda" and lado == "sell"):
            raise RuntimeError(f"51008 Order failed: insufficient balance (apiKey={CHAVES['apiKey']}, "
                               f"sign={CHAVES['secret']})")
        base = par.split("/")[0]
        if lado == "buy":
            preco = self.precos[base] * (1 + self.slippage)
            if valor > self.saldo["USDC"] + 1e-9:
                raise RuntimeError("51008 Order failed: insufficient USDC")
            qtd = valor / preco
            taxa = qtd * self.taxa
            self.saldo["USDC"] -= valor
            self.saldo[base] = self.saldo.get(base, 0.0) + qtd - taxa
            ordem = {"filled": qtd, "average": preco, "cost": valor, "fee": {"cost": taxa, "currency": base}}
        else:
            preco = self.precos[base] * (1 - self.slippage)
            if quantidade > self.saldo.get(base, 0.0) + 1e-12:
                raise RuntimeError(f"51008 Order failed: insufficient {base}")
            valor = quantidade * preco
            taxa = valor * self.taxa
            self.saldo[base] -= quantidade
            self.saldo["USDC"] += valor - taxa
            ordem = {"filled": quantidade, "average": preco, "cost": valor, "fee": {"cost": taxa, "currency": "USDC"}}
        id_ = str(len(self._ordens) + 1)
        self._ordens[id_] = {"id": id_, "status": "closed", **ordem}
        return {"id": id_}


def criar(falsa):
    """A função `criar` que a Corretora recebe: guarda a configuração (com as chaves) e devolve a falsa."""
    def _criar(config):
        falsa.config = config
        return falsa
    return _criar
