"""Corretoras de mentira para a etapa 7: a de operação (OKX da Europa, só volumes) e a de pesquisa (velas)."""

import pandas as pd

from sintetico import gerar_velas
from test_dados import CorretoraFalsa

DIA = 86_400_000
INICIO_2021 = int(pd.Timestamp("2021-01-01", tz="UTC").value // 1_000_000)
MOEDAS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA", "LINK", "AVAX"]
DIAS = 2150  # de 01/01/2021 até perto do fim de 2026


class OperacaoFalsa:
    """Só o que o universo precisa da OKX da Europa: os mercados e o volume de 24 horas."""

    def __init__(self, volumes, cotacao="USDC", falhar=False, nome="myokx"):
        self.id = nome
        self.falhar = falhar
        self.markets = {f"{m}/{cotacao}": {"base": m, "quote": cotacao, "spot": True, "active": True} for m in volumes}
        self._tickers = {f"{m}/{cotacao}": {"quoteVolume": v} for m, v in volumes.items()}
        # o que precisa ficar de fora: stablecoin, contrato perpétuo, mercado desligado e outra cotação
        self.markets["USDT/USDC"] = {"base": "USDT", "quote": "USDC", "spot": True, "active": True}
        self._tickers["USDT/USDC"] = {"quoteVolume": 9e12}
        self.markets["BTC/USDC:USDC"] = {"base": "BTC", "quote": "USDC", "spot": False, "active": True}
        self._tickers["BTC/USDC:USDC"] = {"quoteVolume": 8e12}
        self.markets["MORTA/USDC"] = {"base": "MORTA", "quote": "USDC", "spot": True, "active": False}
        self._tickers["MORTA/USDC"] = {"quoteVolume": 7e12}
        self.markets["ETH/EUR"] = {"base": "ETH", "quote": "EUR", "spot": True, "active": True}
        self._tickers["ETH/EUR"] = {"quoteVolume": 6e12}

    def load_markets(self):
        if self.falhar:
            raise ConnectionError("fora do ar")
        return self.markets

    def fetch_tickers(self):
        return self._tickers


def historicos_diarios(moedas=MOEDAS, dias=DIAS, curtas=("AVAX",)):
    """Velas diárias desde 2021. As moedas em `curtas` só começam 2 anos e meio depois do resto."""
    historicos = {}
    for k, m in enumerate(moedas):
        atraso = 900 if m in curtas else 0
        historicos[f"{m}/USDT"] = gerar_velas(n=dias - atraso, passo_ms=DIA, inicio_ms=INICIO_2021 + atraso * DIA,
                                              preco_inicial=10 + 7 * k, semente=70 + k)
    return historicos


class PesquisaFalsa(CorretoraFalsa):
    """A corretora de pesquisa também responde o volume de 24 horas (em USDT), para o plano B do universo."""

    def __init__(self, historicos, agora, volumes, **kw):
        super().__init__(historicos, agora, **kw)
        self.markets = {p: {"base": p.split("/")[0], "quote": "USDT", "spot": True, "active": True} for p in historicos}
        self._tickers = {f"{m}/USDT": {"quoteVolume": v} for m, v in volumes.items() if f"{m}/USDT" in historicos}

    def fetch_tickers(self):
        return self._tickers


def corretoras(volumes=None, falhar_operacao=False, dias=DIAS, curtas=("AVAX",)):
    """(função criar(nome), corretora de pesquisa) para passar a etapa7.executar(criar_corretora=...)."""
    volumes = volumes or {m: 1e9 / (k + 1) for k, m in enumerate(MOEDAS + ["SEMVELA"])}
    historicos = historicos_diarios(dias=dias, curtas=curtas)
    pesquisa = PesquisaFalsa(historicos, INICIO_2021 + dias * DIA + DIA // 2, volumes, nome="binance")
    operacao = OperacaoFalsa(volumes, falhar=falhar_operacao)

    def criar(nome):
        return operacao if nome == "myokx" else pesquisa

    return criar, pesquisa
