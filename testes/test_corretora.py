"""A corretora: a chave lida do arquivo e nunca mostrada, o modo demo obrigatório e as ordens a mercado."""

import json

import pytest

from okx_falsa import CHAVES, OkxFalsa, criar
from robo import corretora as okx


def _arquivo(tmp_path, dados, bom=False):
    caminho = tmp_path / "okx_demo.json"
    texto = json.dumps(dados)
    caminho.write_bytes((b"\xef\xbb\xbf" if bom else b"") + texto.encode("utf-8"))
    return caminho


def test_carregar_chaves_explica_o_que_falta(tmp_path):
    assert "sem o arquivo" in okx.carregar_chaves(tmp_path / "nao.json")[1]
    ruim = tmp_path / "ruim.json"
    ruim.write_text("{", encoding="utf-8")
    assert "não é um JSON válido" in okx.carregar_chaves(ruim)[1]
    assert "precisa ter o formato" in okx.carregar_chaves(_arquivo(tmp_path, [1]))[1]
    assert "falta secret, password" in okx.carregar_chaves(_arquivo(tmp_path, {"apiKey": "x"}))[1]
    assert okx.carregar_chaves(_arquivo(tmp_path, CHAVES, bom=True)) == (CHAVES, None)
    assert okx.caminho_padrao().parts[-2:] == ("robo-cripto-chaves", "okx_demo.json")


def test_mascarar():
    assert okx.mascarar(f"erro {CHAVES['secret']} e {CHAVES['apiKey']}", CHAVES) == "erro *** e ***"
    assert okx.mascarar("nada aqui", CHAVES) == "nada aqui"


def test_modo_demo_e_obrigatorio():
    falsa = OkxFalsa({"BTC": 100.0})
    c = okx.Corretora(CHAVES, demo=True, criar=criar(falsa))
    assert falsa.headers == {"x-simulated-trading": "1"} and falsa.config["apiKey"] == CHAVES["apiKey"]
    with pytest.raises(SystemExit) as erro:
        okx.Corretora(CHAVES, demo=True, criar=criar(OkxFalsa({"BTC": 100.0}, falha="sem_demo")))
    assert "nenhuma ordem sai" in str(erro.value)
    c.ex.headers.pop("x-simulated-trading")  # alguém desligou o modo demo no meio do caminho
    with pytest.raises(SystemExit):
        c.comprar("BTC/USDC", 10.0)
    assert not falsa.pedidos


def test_conta_de_verdade_nunca_com_o_modo_demo():
    falsa = OkxFalsa({"BTC": 100.0})
    falsa.headers["x-simulated-trading"] = "1"
    with pytest.raises(SystemExit) as erro:
        okx.Corretora(CHAVES, demo=False, criar=criar(falsa))
    assert "modo demo ligado" in str(erro.value)


def test_compra_e_venda_a_mercado():
    falsa = OkxFalsa({"BTC": 100.0}, slippage=0.002, taxa=0.001)
    c = okx.Corretora(CHAVES, demo=True, criar=criar(falsa))
    c.carregar()
    compra = c.comprar("BTC/USDC", 50.0)
    assert compra["preco"] == pytest.approx(100.2) and compra["valor"] == 50.0
    assert compra["quantidade"] == pytest.approx(50 / 100.2) and compra["moeda_da_taxa"] == "BTC"
    venda = c.vender("BTC/USDC", 0.123456789)
    assert venda["quantidade"] == 0.123456 and venda["moeda_da_taxa"] == "USDC"  # arredondada para baixo
    assert all(p["demo"] for p in falsa.pedidos)
    assert c.minimo("BTC/USDC") == (5.0, 1e-6)
    assert c.precos(["BTC/USDC"]) == {"BTC/USDC": 100.0} and c.saldos()["USDC"] < 5000


def test_erro_da_corretora_sai_sem_a_chave():
    c = okx.Corretora(CHAVES, demo=True, criar=criar(OkxFalsa({"BTC": 100.0}, falha="compra")))
    with pytest.raises(okx.ErroDaCorretora) as erro:
        c.comprar("BTC/USDC", 10.0)
    texto = str(erro.value)
    assert "insufficient balance" in texto and "***" in texto
    assert all(v not in texto for v in CHAVES.values()) and erro.value.__cause__ is None
    with pytest.raises(okx.ErroDaCorretora):
        okx.Corretora(CHAVES, demo=True, criar=criar(OkxFalsa({"BTC": 1.0}, falha="rede"))).carregar()
    with pytest.raises(okx.ErroDaCorretora) as pequena:
        okx.Corretora(CHAVES, demo=True, criar=criar(OkxFalsa({"BTC": 1.0}))).vender("BTC/USDC", 1e-9)
    assert "pequena demais" in str(pequena.value)
