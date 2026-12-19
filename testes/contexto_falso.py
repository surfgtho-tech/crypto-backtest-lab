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


def baixar_falso(url):
    if "alternative.me" in url:
        return json_medo_ganancia()
    if "fred.stlouisfed.org" in url:
        return csv_fred()
    raise ConnectionError("endereço desconhecido")


def sem_internet(url):
    raise ConnectionError("sem internet")
