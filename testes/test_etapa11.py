"""Teste de ponta a ponta da etapa 11: a conta demo comprando o alvo, sem repetir ordem, parando e escondendo a chave."""

import json
from datetime import datetime, timezone

import pytest

import etapa8
import etapa11
from cesta_falsa import corretoras, historicos_diarios
from contexto_falso import FundingFalso, baixar_falso
from okx_falsa import CHAVES, OkxFalsa, criar
from telegram_falso import TelegramFalso
from test_etapa8 import configuracao as configuracao8

MOEDAS = ["BTC", "ETH", "SOL", "XRP", "DOGE", "ADA"]


def ultimos_precos():
    """O último fechamento de cada moeda no histórico de mentira: o preço da OKX de mentira."""
    historicos = historicos_diarios()
    return {m: float(historicos[f"{m}/USDT"]["close"].iloc[-1]) for m in MOEDAS}


def configuracao(tmp_path, **mudancas):
    chave = tmp_path / "chaves" / "okx_demo.json"
    chave.parent.mkdir(parents=True, exist_ok=True)
    chave.write_text(json.dumps(CHAVES), encoding="utf-8")
    return configuracao8(tmp_path, OKX_DEMO_CHAVES=str(chave), **mudancas)


def ms(dia, hora):
    return int(datetime(2026, 12, dia, hora, tzinfo=timezone.utc).timestamp() * 1000)


@pytest.fixture
def ambiente(tmp_path):
    criar_dados, pesquisa = corretoras()
    precos = ultimos_precos()
    falsa = OkxFalsa(precos)
    kw = {"criar": criar(falsa), "criar_corretora": criar_dados, "baixar": baixar_falso,
          "criar_derivativos": lambda nome: FundingFalso(pesquisa.agora)}
    return tmp_path, configuracao(tmp_path), falsa, kw


def _todos_os_arquivos(pasta):
    return "".join(p.read_text(encoding="utf-8", errors="ignore") for p in pasta.rglob("*")
                   if p.is_file() and p.suffix in (".json", ".html", ".txt", ".csv") and p.name != "okx_demo.json")


def test_ponta_a_ponta(ambiente, capsys):
    pasta, cfg, falsa, kw = ambiente
    info, caminho = etapa11.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    saida = capsys.readouterr().out
    conta = info["conta"]
    assert "Conta nova: 1.000,00 USDC" in saida and falsa.pedidos and all(p["demo"] for p in falsa.pedidos)
    assert all(p["lado"] == "buy" for p in falsa.pedidos)  # conta nova: só compras
    investido = sum(q * info["precos"][m] for m, q in conta["posicoes"].items())
    alvo = sum(conta["alvo"].values()) * 1000
    assert investido == pytest.approx(alvo, rel=0.03) and conta["caixa"] >= 0
    assert set(conta["posicoes"]) == {m for m, w in conta["alvo"].items() if w * 1000 >= 20}
    assert not conta["pendente"] and conta["decisao"] == info["backtest"]["dias"][-1] if info["backtest"] else True
    html = caminho.read_text(encoding="utf-8")
    for secao in ['id="resumo"', 'id="checklist"', 'id="posicoes"', 'id="ordens"', 'id="glossario"']:
        assert secao in html
    assert "None" not in html and "NaN" not in html and "Pronto para dinheiro de verdade?" in html
    tudo = saida + _todos_os_arquivos(pasta)
    assert all(valor not in tudo for valor in CHAVES.values())


def test_a_mesma_decisao_nao_vira_ordem_de_novo(ambiente, capsys):
    pasta, cfg, falsa, kw = ambiente
    etapa11.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    antes = len(falsa.pedidos)
    falsa.precos = {m: p * 1.15 for m, p in falsa.precos.items()}  # o mercado subiu 15% no meio do dia
    info, _ = etapa11.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 5), **kw)
    assert len(falsa.pedidos) == antes and "Nenhuma ordem: nada mudou" in capsys.readouterr().out
    assert len(info["conta"]["rodadas"]) == 2


def test_parar_vende_tudo_e_nao_compra(ambiente):
    pasta, cfg, falsa, kw = ambiente
    etapa11.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    (pasta / "paper" / "PARAR.txt").write_text("teste", encoding="utf-8")
    antes = len(falsa.pedidos)
    info, _ = etapa11.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 3), **kw)
    novos = falsa.pedidos[antes:]
    assert novos and all(p["lado"] == "sell" for p in novos) and not info["conta"]["posicoes"]
    assert info["protecao"]["situacao"] == "parado"
    estado = json.loads((pasta / "paper" / "disjuntores_demo.json").read_text(encoding="utf-8"))
    assert estado["situacao"] == "parado" and estado["conta"] == "conta demo (etapa 11)"


def test_ordem_recusada_fica_anotada_sem_a_chave_e_tenta_ate_3_vezes(tmp_path, capsys):
    criar_dados, pesquisa = corretoras()
    precos = ultimos_precos()
    falsa = OkxFalsa(precos, falha="compra")
    cfg = configuracao(tmp_path)
    kw = {"criar": criar(falsa), "criar_corretora": criar_dados, "baixar": baixar_falso,
          "criar_derivativos": lambda nome: FundingFalso(pesquisa.agora)}
    for k, hora in enumerate((1, 2, 3, 4)):
        info, _ = etapa11.executar(cfg, tmp_path, abrir=False, agora_ms=ms(22, hora), **kw)
        assert info["conta"]["pendente"] == (k < 2)
    tentativas = len({p["par"] for p in falsa.pedidos})
    assert len(falsa.pedidos) == 3 * tentativas  # três rodadas com a mesma decisão, e chega
    recusadas = [o for o in info["conta"]["ordens"] if o["situacao"] == "recusada"]
    assert recusadas and all("***" in o["motivo"] for o in recusadas)
    saida = capsys.readouterr().out + _todos_os_arquivos(tmp_path)
    assert "recusada" in saida and all(v not in saida for v in CHAVES.values())


def test_sem_chave_sem_demo_e_sem_saldo(tmp_path):
    criar_dados, pesquisa = corretoras()
    kw = {"criar_corretora": criar_dados, "baixar": baixar_falso,
          "criar_derivativos": lambda nome: FundingFalso(pesquisa.agora)}
    with pytest.raises(SystemExit) as erro:
        etapa11.executar(configuracao8(tmp_path, OKX_DEMO_CHAVES=str(tmp_path / "nao.json")), tmp_path, abrir=False, **kw)
    assert "LEIA-ME" in str(erro.value)
    cfg = configuracao(tmp_path)
    with pytest.raises(SystemExit) as erro:
        etapa11.executar(cfg, tmp_path, abrir=False, criar=criar(OkxFalsa({"BTC": 1.0}, falha="sem_demo")), **kw)
    assert "modo demo" in str(erro.value)
    with pytest.raises(SystemExit) as erro:
        etapa11.executar(cfg, tmp_path, abrir=False, criar=criar(OkxFalsa({"BTC": 1.0}, saldos={"USDC": 100.0})), **kw)
    assert "só 100,00 USDC livres" in str(erro.value)


def test_testar_sem_mandar_ordem(ambiente, capsys, monkeypatch):
    pasta, cfg, falsa, kw = ambiente
    monkeypatch.setattr(etapa11, "PASTA", pasta)
    etapa11.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    antes = len(falsa.pedidos)
    r = etapa11.testar(cfg, criar=kw["criar"])
    assert len(falsa.pedidos) == antes and r["existem"] == r["pares"] == 6
    assert "modo demo ligado e conferido" in capsys.readouterr().out


def test_checklist():
    p = etapa11.validar(configuracao8.__globals__["configuracao7"]())
    agora = ms(22, 1)
    conta = {"criada_ms": agora - 61 * 86_400_000, "avisos": [],
             "ordens": [{"situacao": "executada", "slippage": 0.001}] * 25}
    itens = etapa11.checklist(conta, p, 0.002, {"demo": 0.05, "backtest": 0.04}, agora)
    assert [x["situacao"] for x in itens] == ["ok"] * 6
    ruim = {**conta, "avisos": [{"ms": agora - 86_400_000, "texto": "x"}],
            "ordens": [{"situacao": "executada", "slippage": 0.004}] * 10 + [{"situacao": "recusada"}] * 3}
    itens = etapa11.checklist(ruim, p, 0.002, {"demo": -0.10, "backtest": 0.0}, agora)
    assert [x["situacao"] for x in itens] == ["ok", "falta", "problema", "problema", "problema", "problema"]
    novo = etapa11.checklist({"criada_ms": agora, "avisos": [], "ordens": []}, p, 0.002, None, agora)
    assert [x["situacao"] for x in novo] == ["falta"] * 6


def test_validar(tmp_path):
    for errado, trecho in [({"DEMO_CAPITAL": 5}, "DEMO_CAPITAL"), ({"DEMO_TOLERANCIA": 1.5}, "DEMO_TOLERANCIA"),
                           ({"DEMO_DIAS_MINIMOS": 0}, "DEMO_DIAS_MINIMOS"), ({"OKX_DEMO_CHAVES": 3}, "OKX_DEMO_CHAVES")]:
        with pytest.raises(SystemExit) as erro:
            etapa11.validar(configuracao8(tmp_path, **errado))
        assert trecho in str(erro.value)


def test_o_radar_mostra_a_conta_demo(ambiente):
    pasta, cfg, falsa, kw = ambiente
    etapa11.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    telegram = TelegramFalso()
    dados = {k: v for k, v in kw.items() if k != "criar"}
    etapa8.executar(cfg, pasta, abrir=False, abrir_url=telegram, agora_ms=ms(22, 9), **dados)
    texto = telegram.mensagens()[0]
    assert "Conta demo (OKX): " in texto and "Disjuntores: normal." in texto and "Conta demo: compra" in texto


def test_a_rodada_completa_roda_a_conta_demo(ambiente, monkeypatch):
    pasta, cfg, falsa, kw = ambiente
    monkeypatch.setattr(etapa8.etapa5, "executar", lambda *a, **k: None)
    etapa8.rodada_completa(cfg, pasta, abrir=False, abrir_url=TelegramFalso(), agora_ms=ms(22, 9),
                           criar_okx=kw["criar"], **{k: v for k, v in kw.items() if k != "criar"})
    assert falsa.pedidos and (pasta / "paper" / "conta_demo.json").exists()
