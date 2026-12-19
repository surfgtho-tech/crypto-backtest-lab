"""Testes do download com uma corretora de mentira (não precisa de internet)."""

import ccxt
import pandas as pd
import pytest

from robo import dados
from sintetico import gerar_velas, lista_ohlcv

PASSO_4H = 4 * 3_600_000
INICIO_2023 = 1_672_531_200_000  # 01/01/2023 00:00 UTC


class CorretoraFalsa:
    """Imita o ccxt: devolve velas de um histórico inventado, com as manias de uma corretora real."""

    def __init__(self, historicos, agora, limite=1000, nome="binance", falhas=0, mais_novas_primeiro=False):
        # historicos: {"BTC/USDT": velas} (o mesmo para qualquer vela) ou {("BTC/USDT", "1d"): velas}
        self.id = nome
        self.historicos = {chave: lista_ohlcv(df) for chave, df in historicos.items()}
        self.agora = agora
        self.features = {"spot": {"fetchOHLCV": {"limit": limite}}}
        self.timeframes = {"1h": "1h", "4h": "4h", "1d": "1d"}
        self.markets = {(chave if isinstance(chave, str) else chave[0]): {} for chave in historicos}
        self.falhas = falhas
        self.mais_novas_primeiro = mais_novas_primeiro  # como a OKX: corta pelas mais recentes
        self.pedidos = []

    def load_markets(self):
        return self.markets

    def parse_timeframe(self, tf):
        return {"1h": 3600, "4h": 14400, "1d": 86400}[tf]

    def parse8601(self, texto):
        try:
            return int(pd.Timestamp(texto).value // 1_000_000)
        except ValueError:
            return None

    def milliseconds(self):
        return self.agora

    def fetch_ohlcv(self, par, timeframe, since=None, limit=None, params=None):
        params = params or {}
        self.pedidos.append((par, since, limit, dict(params)))
        if self.falhas:
            self.falhas -= 1
            raise ccxt.RequestTimeout("falha de rede simulada")
        ate = params.get("until")
        historico = self.historicos.get((par, timeframe)) or self.historicos[par]
        # inclui de propósito a vela que ainda está aberta (v[0] <= agora), como as corretoras fazem
        janela = [v for v in historico if v[0] >= since and (ate is None or v[0] <= ate) and v[0] <= self.agora]
        return janela[-limit:] if self.mais_novas_primeiro else janela[:limit]


def agora_na_vela(df, k):
    """Um instante no meio da vela k (ela ainda está aberta)."""
    return int(df["timestamp"].iloc[k]) + PASSO_4H // 2


def test_baixa_tudo_sem_buracos_e_sem_a_vela_aberta(tmp_path):
    historico = gerar_velas(n=3000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023)
    ex = CorretoraFalsa({"BTC/USDT": historico}, agora=agora_na_vela(historico, 2500))
    velas = dados.data_download(ex, "BTC/USDT", "4h", "2023-01-01", pasta=tmp_path, mostrar=False)
    assert len(velas) == 2500  # velas 0..2499 fechadas; a 2500 ainda está aberta
    assert velas["timestamp"].diff().iloc[1:].eq(PASSO_4H).all()
    pd.testing.assert_series_equal(velas["close"], historico["close"].iloc[:2500], check_names=False)
    assert (tmp_path / "binance_BTCUSDT_4h_desde_2023-01-01.csv").exists()


def test_atualiza_so_o_que_falta(tmp_path):
    historico = gerar_velas(n=3000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023)
    ex = CorretoraFalsa({"BTC/USDT": historico}, agora=agora_na_vela(historico, 2000))
    assert len(dados.data_download(ex, "BTC/USDT", "4h", "2023-01-01", pasta=tmp_path, mostrar=False)) == 2000
    ex.agora, ex.pedidos = agora_na_vela(historico, 2600), []
    velas = dados.data_download(ex, "BTC/USDT", "4h", "2023-01-01", pasta=tmp_path, mostrar=False)
    assert len(velas) == 2600
    assert ex.pedidos[0][1] == int(historico["timestamp"].iloc[2000])  # continuou de onde parou
    assert len(ex.pedidos) == 1


def test_tenta_de_novo_quando_a_rede_falha(tmp_path, monkeypatch):
    monkeypatch.setattr(dados.time, "sleep", lambda s: None)
    historico = gerar_velas(n=1500, passo_ms=PASSO_4H, inicio_ms=INICIO_2023)
    ex = CorretoraFalsa({"BTC/USDT": historico}, agora=agora_na_vela(historico, 1400), falhas=2)
    velas = dados.data_download(ex, "BTC/USDT", "4h", "2023-01-01", pasta=tmp_path, mostrar=False)
    assert len(velas) == 1400


def test_desiste_depois_de_varias_falhas(tmp_path, monkeypatch):
    monkeypatch.setattr(dados.time, "sleep", lambda s: None)
    historico = gerar_velas(n=500, passo_ms=PASSO_4H, inicio_ms=INICIO_2023)
    ex = CorretoraFalsa({"BTC/USDT": historico}, agora=agora_na_vela(historico, 400), falhas=99)
    with pytest.raises(ccxt.NetworkError):
        dados.data_download(ex, "BTC/USDT", "4h", "2023-01-01", pasta=tmp_path, mostrar=False)


def test_corretora_que_entrega_menos_velas_por_pedido(tmp_path):
    historico = gerar_velas(n=3000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023)
    ex = CorretoraFalsa({"BTC/USDT": historico}, agora=agora_na_vela(historico, 2999),
                        limite=300, nome="okx", mais_novas_primeiro=True)
    velas = dados.data_download(ex, "BTC/USDT", "4h", "2023-01-01", pasta=tmp_path, mostrar=False)
    assert len(velas) == 2999
    assert velas["timestamp"].diff().iloc[1:].eq(PASSO_4H).all()


def test_moeda_que_comecou_depois_da_data_inicial(tmp_path):
    inicio_2024 = 1_704_067_200_000
    historico = gerar_velas(n=1200, passo_ms=PASSO_4H, inicio_ms=inicio_2024)
    ex = CorretoraFalsa({"NOVA/USDT": historico}, agora=agora_na_vela(historico, 1100))
    velas = dados.data_download(ex, "NOVA/USDT", "4h", "2023-01-01", pasta=tmp_path, mostrar=False)
    assert len(velas) == 1100
    assert int(velas["timestamp"].iloc[0]) == inicio_2024


def test_conectar_pula_corretora_que_nao_responde(capsys):
    historico = gerar_velas(n=10)

    class Fora(CorretoraFalsa):
        def load_markets(self):
            raise ccxt.ExchangeNotAvailable("fora do ar")

    def criar(nome):
        if nome == "binance":
            return Fora({"BTC/USDT": historico}, agora=0, nome="binance")
        return CorretoraFalsa({"BTC/USDT": historico}, agora=0, nome=nome)

    ex, pares = dados.conectar(["binance", "bybit"], ["BTC/USDT", "XYZ/USDT"], "4h", criar=criar)
    assert ex.id == "bybit"
    assert pares == ["BTC/USDT"]
    saida = capsys.readouterr().out
    assert "binance: não respondeu" in saida and "XYZ/USDT não existe" in saida


def test_sem_nenhuma_corretora_explica_o_que_fazer():
    def criar(nome):
        raise ccxt.ExchangeNotAvailable("sem internet")

    with pytest.raises(SystemExit) as erro:
        dados.conectar(["binance"], ["BTC/USDT"], "4h", criar=criar)
    assert "--offline" in str(erro.value)


def test_offline_le_o_que_foi_salvo(tmp_path):
    historico = gerar_velas(n=800, passo_ms=PASSO_4H, inicio_ms=INICIO_2023)
    ex = CorretoraFalsa({"BTC/USDT": historico}, agora=agora_na_vela(historico, 700))
    baixado = dados.data_download(ex, "BTC/USDT", "4h", "2023-01-01", pasta=tmp_path, mostrar=False)
    nome, lido = dados.ler_salvo(["bybit", "binance"], "BTC/USDT", "4h", "2023-01-01", pasta=tmp_path)
    assert nome == "binance"
    pd.testing.assert_frame_equal(baixado, lido)


def test_criar_corretora_real_so_com_mercado_a_vista():
    ex = dados.criar_corretora("binance")  # não conecta: só cria o objeto
    assert ex.options["fetchMarkets"]["types"] == ["spot"]
    assert dados._limite_por_pedido(ex) >= 100
