"""Preços inventados (com fases de alta, queda e lateral) para testar o programa sem internet."""

import numpy as np
import pandas as pd

from robo.dados import COLUNAS


def gerar_velas(n=3000, passo_ms=4 * 3_600_000, inicio_ms=1_672_531_200_000, preco_inicial=100.0, semente=1):
    rng = np.random.default_rng(semente)
    dt = passo_ms / (365 * 86_400_000)
    regimes = [(0.9, 0.55), (-0.7, 0.75), (0.0, 0.45)]  # (tendência ao ano, volatilidade ao ano)
    regime = 0
    retornos = np.empty(n)
    for i in range(n):
        if rng.random() < 1 / 250:
            regime = int(rng.integers(len(regimes)))
        mu, sigma = regimes[regime]
        retornos[i] = (mu - 0.5 * sigma**2) * dt + sigma * np.sqrt(dt) * rng.standard_normal()
    fecha = preco_inicial * np.exp(np.cumsum(retornos))
    abre = np.concatenate([[preco_inicial], fecha[:-1]]) * (1 + rng.normal(0, 0.0005, n))
    sobe = np.abs(rng.normal(0, 0.006, n))
    desce = np.abs(rng.normal(0, 0.006, n))
    alta = np.maximum(abre, fecha) * (1 + sobe)
    baixa = np.minimum(abre, fecha) * (1 - desce)
    volume = rng.lognormal(10, 0.5, n)
    ts = inicio_ms + passo_ms * np.arange(n, dtype=np.int64)
    return pd.DataFrame(np.column_stack([ts, abre, alta, baixa, fecha, volume]), columns=COLUNAS).astype(
        {"timestamp": "int64"}
    )


def lista_ohlcv(df):
    """Formato que o ccxt devolve: [[timestamp, open, high, low, close, volume], ...]"""
    return [[int(r[0]), float(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])] for r in df[COLUNAS].to_numpy()]
