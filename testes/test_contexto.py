"""Dados de contexto: leitura da alternative.me e do FRED, e o arquivo guardado em dados/."""

import json

import pandas as pd
import pytest

from contexto_falso import baixar_falso, sem_internet
from robo import contexto


def test_le_o_medo_e_ganancia_como_a_api_manda():
    texto = json.dumps({"name": "Fear and Greed Index", "data": [
        {"value": "40", "value_classification": "Fear", "timestamp": "1767225600", "time_until_update": "100"},
        {"value": "72", "value_classification": "Greed", "timestamp": "1767139200"},
    ], "metadata": {"error": None}})
    df = contexto.ler_medo_ganancia(texto)
    assert df["data"].dt.strftime("%Y-%m-%d").tolist() == ["2025-12-31", "2026-01-01"]  # do mais velho ao mais novo
    assert df["valor"].tolist() == [72.0, 40.0]


def test_erro_da_api_vira_mensagem():
    with pytest.raises(ValueError, match="erro"):
        contexto.ler_medo_ganancia(json.dumps({"data": [], "metadata": {"error": "limite de pedidos"}}))
    with pytest.raises(ValueError, match="nenhum dia"):
        contexto.ler_medo_ganancia(json.dumps({"data": [], "metadata": {"error": None}}))


@pytest.mark.parametrize("cabecalho", ["observation_date", "DATE"])
def test_le_o_fred_e_pula_os_dias_sem_pregao(cabecalho):
    texto = f"{cabecalho},NASDAQCOM\n2026-01-02,100.5\n2026-01-05,.\n2026-01-06,101.25\n"
    df = contexto.ler_fred(texto, "NASDAQCOM")
    assert df["data"].dt.strftime("%Y-%m-%d").tolist() == ["2026-01-02", "2026-01-06"]
    assert df["valor"].tolist() == [100.5, 101.25]
    with pytest.raises(ValueError, match="NASDAQCOM"):
        contexto.ler_fred("observation_date,SP500\n2026-01-02,1\n", "NASDAQCOM")


def test_salva_e_le_igual(tmp_path):
    online, como = contexto.obter("medo_ganancia", tmp_path, baixar=baixar_falso)
    assert como == "atualizado"
    offline, como = contexto.obter("medo_ganancia", tmp_path, offline=True)
    assert como == "dados salvos"
    pd.testing.assert_frame_equal(online, offline)
    nasdaq, _ = contexto.obter("nasdaq", tmp_path, baixar=baixar_falso, desde="2024-01-01")
    assert nasdaq["data"].min() >= pd.Timestamp("2024-01-01", tz="UTC")


def test_sem_internet_usa_o_que_ja_tinha(tmp_path):
    contexto.obter("nasdaq", tmp_path, baixar=baixar_falso)
    df, como = contexto.obter("nasdaq", tmp_path, baixar=sem_internet)
    assert df is not None and "usando os dados salvos" in como
    vazio, como = contexto.obter("medo_ganancia", tmp_path, baixar=sem_internet)
    assert vazio is None and "não consegui baixar" in como
    assert contexto.obter("medo_ganancia", tmp_path / "vazia", offline=True) == (None, "não achei dados salvos")


def test_diario_das_velas_e_em_ms():
    velas = pd.DataFrame({"timestamp": [1_735_689_600_000, 1_735_776_000_000], "close": [10.0, 11.0]})
    velas["data"] = pd.to_datetime(velas["timestamp"], unit="ms", utc=True)
    diario = contexto.diario_das_velas(velas)
    assert diario["valor"].tolist() == [10.0, 11.0]
    assert contexto.em_ms(diario["data"]).tolist() == [1_735_689_600_000, 1_735_776_000_000]
