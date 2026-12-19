import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))


@pytest.fixture
def corretora_4h_1d():
    """Corretora de mentira com BTC e ETH em velas de 4h e de 1 dia (usada nas etapas 2 e 3)."""
    from sintetico import gerar_velas
    from test_dados import INICIO_2023, PASSO_4H, CorretoraFalsa, agora_na_vela

    historicos = {}
    for k, par in enumerate(["BTC/USDT", "ETH/USDT"]):
        historicos[(par, "4h")] = gerar_velas(n=8000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=30 + k)
        historicos[(par, "1d")] = gerar_velas(n=1400, passo_ms=24 * 3_600_000, inicio_ms=INICIO_2023, semente=40 + k)
    return CorretoraFalsa(historicos, agora=agora_na_vela(historicos[("BTC/USDT", "4h")], 7900))
