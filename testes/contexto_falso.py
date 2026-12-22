"""Sentimento e Nasdaq de mentira, no mesmo formato que a alternative.me e o FRED mandam."""

import json

import numpy as np
import pandas as pd


def json_medo_ganancia(inicio="2021-06-01", fim="2026-12-31", semente=1):
    dias = pd.date_range(inicio, fim, freq="D", tz="UTC")
    rng = np.random.default_rng(semente)
    t = np.arange(len(dias))
    valores = np.clip(50 + 35 * np.sin(t / 45) + rng.normal(0, 8, len(dias)), 0, 100).round().astype(int)
    # a API manda do mais novo para o mais velho, com números como texto
    itens = [{"value": str(v), "value_classification": "Neutral", "timestamp": str(int(d.timestamp()))}
             for d, v in zip(dias[::-1], valores[::-1])]
    itens[0]["time_until_update"] = "3600"
    return json.dumps({"name": "Fear and Greed Index", "data": itens, "metadata": {"error": None}})


def csv_fred(serie="NASDAQCOM", inicio="2020-01-01", fim="2026-12-31", semente=2):
    dias = pd.bdate_range(inicio, fim)
    rng = np.random.default_rng(semente)
    precos = 10_000 * np.exp(np.cumsum(rng.normal(0.0003, 0.012, len(dias))))
    linhas = [f"{d:%Y-%m-%d},{'.' if k % 97 == 13 else f'{p:.2f}'}" for k, (d, p) in enumerate(zip(dias, precos))]
    return f"observation_date,{serie}\n" + "\n".join(linhas) + "\n"


def csv_fred_nivel(serie, centro, amplitude, inicio="2019-01-01", fim="2026-12-31", semente=3):
    """Séries que oscilam em volta de um nível (VIX perto de 20, dólar perto de 120)."""
    dias = pd.bdate_range(inicio, fim)
    rng = np.random.default_rng(semente)
    t = np.arange(len(dias))
    valores = centro + amplitude * np.sin(t / 37) + rng.normal(0, amplitude / 4, len(dias))
    linhas = [f"{d:%Y-%m-%d},{'.' if k % 89 == 7 else f'{v:.2f}'}" for k, (d, v) in enumerate(zip(dias, valores))]
    return f"observation_date,{serie}\n" + "\n".join(linhas) + "\n"


def baixar_falso(url):
    if "alternative.me" in url:
        return json_medo_ganancia()
    if "fred.stlouisfed.org" in url:
        serie = url.split("id=")[-1]
        if serie == "VIXCLS":
            return csv_fred_nivel("VIXCLS", 22, 10)
        if serie == "DTWEXBGS":
            return csv_fred_nivel("DTWEXBGS", 120, 4, semente=4)
        return csv_fred(serie)
    raise ConnectionError("endereço desconhecido")


class FundingFalso:
    """Imita os contratos perpétuos de BTC: um funding a cada 8 horas desde 2020."""

    def __init__(self, agora, limite=1000, falhar=False):
        self.agora, self.limite, self.falhar = agora, limite, falhar
        inicio = int(pd.Timestamp("2020-01-01", tz="UTC").value // 1_000_000)
        passos = np.arange(inicio, agora, 8 * 3_600_000)
        t = np.arange(len(passos))
        self.eventos = [{"timestamp": int(ts), "fundingRate": float(0.0003 + 0.0004 * np.sin(k / 90))}
                        for k, ts in zip(t, passos)]
        self.pedidos = 0

    def load_markets(self):
        if self.falhar:
            raise ConnectionError("fora do ar")
        return {}

    def milliseconds(self):
        return self.agora

    def fetch_funding_rate_history(self, simbolo, since=None, limit=None):
        self.pedidos += 1
        lote = [e for e in self.eventos if e["timestamp"] >= (since or 0)]
        return lote[: min(limit or self.limite, self.limite)]


def sem_internet(url):
    raise ConnectionError("sem internet")
