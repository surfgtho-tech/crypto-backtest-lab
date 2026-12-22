"""Etapa 12: travada por padrão, cada trava segura sozinha, teto de valor e por compra, e sair sempre é possível."""

import json
from datetime import datetime, timezone

import pytest

import etapa7
import etapa8
import etapa12
from cesta_falsa import corretoras
from contexto_falso import FundingFalso, baixar_falso
from okx_falsa import OkxFalsa, criar
from telegram_falso import TelegramFalso
from test_etapa8 import configuracao as configuracao8
from test_etapa11 import ultimos_precos

CHAVES_REAIS = {"apiKey": "REAL-publica-0987654321", "secret": "REAL-SEGREDO-zyxwvutsrq", "password": "REAL-frase-42"}


def ms(dia, hora):
    return int(datetime(2026, 12, dia, hora, tzinfo=timezone.utc).timestamp() * 1000)


def configuracao(tmp_path, **mudancas):
    chave = tmp_path / "chaves" / "okx_real.json"
    chave.parent.mkdir(parents=True, exist_ok=True)
    chave.write_text(json.dumps(CHAVES_REAIS), encoding="utf-8")
    base = {"OKX_REAL_CHAVES": str(chave), "OKX_DEMO_CHAVES": str(tmp_path / "chaves" / "okx_demo.json")}
    base.update(mudancas)
    return configuracao8(tmp_path, **base)


def _kw():
    criar_dados, pesquisa = corretoras()
    return {"criar_corretora": criar_dados, "baixar": baixar_falso,
            "criar_derivativos": lambda nome: FundingFalso(pesquisa.agora)}


def tudo_verde(tmp_path, cfg, kw, **sem):
    """Deixa as travas verdes, menos as pedidas em `sem` (auditoria, paper, demo, confirmacao)."""
    arquivo7 = tmp_path / etapa7.ARQUIVO_SAIDA
    if not arquivo7.exists():
        etapa7.executar(cfg, tmp_path, abrir=False, **kw)
    e7 = json.loads(arquivo7.read_text(encoding="utf-8"))
    e7["confianca"] = len(e7["checklist"]) - (1 if sem.get("auditoria") else 0)
    arquivo7.write_text(json.dumps(e7), encoding="utf-8")
    pasta = tmp_path / "paper"
    pasta.mkdir(parents=True, exist_ok=True)
    item = lambda s: {"item": "x", "situacao": s, "detalhe": ""}  # noqa: E731
    (pasta / "checklist_paper.json").write_text(json.dumps(
        {"ms": 0, "checklist": [item("ok"), item("falta" if sem.get("paper") else "ok")]}), encoding="utf-8")
    (pasta / "conta_demo.json").write_text(json.dumps(
        {"checklist": [item("ok"), item("falta" if sem.get("demo") else "ok")], "posicoes": {}}), encoding="utf-8")
    if not sem.get("confirmacao"):
        assert etapa12.confirmar(cfg, entrada=lambda _: etapa12.frase(cfg.CAPITAL_MAXIMO_REAL), agora_ms=ms(20, 9))


@pytest.fixture
def verde(tmp_path):
    cfg = configuracao(tmp_path, REAL_HABILITADO=True)
    kw = _kw()
    tudo_verde(tmp_path, cfg, kw)
    falsa = OkxFalsa(ultimos_precos())
    return tmp_path, cfg, {**kw, "criar": criar(falsa)}, falsa


def test_travada_por_padrao(tmp_path, capsys):
    cfg = configuracao(tmp_path)
    falsa = OkxFalsa(ultimos_precos())
    r, caminho = etapa12.executar(cfg, tmp_path, abrir=False, criar=criar(falsa), **_kw())
    assert not r["liberado"] and not r["ordens"] and not falsa.pedidos
    assert [x["situacao"] for x in r["travas"]][0] == "falta" and len(r["travas"]) == 7
    assert "Travado: nenhuma ordem com dinheiro de verdade." in capsys.readouterr().out
    html = caminho.read_text(encoding="utf-8")
    assert "Travado:" in html and "não é recomendação" in html


@pytest.mark.parametrize("falta", ["habilitado", "auditoria", "paper", "demo", "chave", "confirmacao", "parar"])
def test_cada_trava_segura_sozinha(tmp_path, falta):
    cfg = configuracao(tmp_path, REAL_HABILITADO=falta != "habilitado",
                       **({"OKX_REAL_CHAVES": str(tmp_path / "nao.json")} if falta == "chave" else {}))
    kw = _kw()
    tudo_verde(tmp_path, cfg, kw, **{falta: True})
    if falta == "parar":
        (tmp_path / "paper" / "PARAR.txt").write_text("x", encoding="utf-8")
    falsa = OkxFalsa(ultimos_precos())
    r, _ = etapa12.executar(cfg, tmp_path, abrir=False, criar=criar(falsa), **kw)
    assert not r["liberado"] and not r["ordens"] and not falsa.pedidos
    assert sum(1 for x in r["travas"] if x["situacao"] != "ok") == 1


def test_confirmacao_com_o_teto_na_frase(tmp_path):
    cfg = configuracao(tmp_path)
    assert etapa12.frase(100.0) == "EU ENTENDO O RISCO DE PERDER 100 USDC"
    assert not etapa12.confirmar(cfg, entrada=lambda _: "sim")
    assert etapa12.travas(cfg, tmp_path)[5]["situacao"] == "falta"
    assert etapa12.confirmar(cfg, entrada=lambda _: "  EU ENTENDO O RISCO DE PERDER 100 USDC ")
    assert etapa12.travas(cfg, tmp_path)[5]["situacao"] == "ok"
    outro = configuracao(tmp_path, CAPITAL_MAXIMO_REAL=200.0)
    trava = etapa12.travas(outro, tmp_path)[5]
    assert trava["situacao"] == "falta" and "o teto mudou" in trava["detalhe"]


def test_validar(tmp_path):
    for errado, trecho in [({"CAPITAL_MAXIMO_REAL": 5000.0}, "teto do código"),
                           ({"ORDEM_MAXIMA_REAL": 500.0}, "ORDEM_MAXIMA_REAL"),
                           ({"REAL_HABILITADO": "sim"}, "REAL_HABILITADO"), ({"OKX_REAL_CHAVES": 1}, "OKX_REAL_CHAVES")]:
        with pytest.raises(SystemExit) as erro:
            etapa12.validar(configuracao(tmp_path, **errado))
        assert trecho in str(erro.value)


def test_com_tudo_verde_opera_com_teto_e_limite_por_compra(verde, capsys):
    pasta, cfg, kw, falsa = verde
    r, caminho = etapa12.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    assert r["liberado"] and r["ordens"] and falsa.pedidos
    assert not any(p["demo"] for p in falsa.pedidos) and "x-simulated-trading" not in falsa.headers
    assert all(p["lado"] == "buy" and p["valor"] <= 25.0 + 1e-9 for p in falsa.pedidos)
    conta = r["conta"]
    assert conta["capital"] == 100.0 and conta["pendente"]  # o teto vale, mesmo com 5.000 USDC na corretora
    saida = capsys.readouterr().out
    assert "compras limitadas a 25,00 USDC por ordem" in saida
    antes = len(falsa.pedidos)
    r2, _ = etapa12.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 2), **kw)
    assert len(falsa.pedidos) > antes  # continua comprando, em partes, até o alvo
    investido = sum(q * r2["precos"][m] for m, q in r2["conta"]["posicoes"].items())
    assert investido <= 100.0
    html = caminho.read_text(encoding="utf-8")
    assert "Conta de verdade" in html and "Travas da etapa 12" in html
    tudo = saida + "".join(p.read_text(encoding="utf-8", errors="ignore") for p in pasta.rglob("*.json")
                           if p.name != "okx_real.json")
    assert all(v not in tudo for v in CHAVES_REAIS.values())


def test_conta_de_verdade_com_modo_demo_ligado_nao_opera(verde):
    pasta, cfg, kw, falsa = verde
    falsa.headers["x-simulated-trading"] = "1"
    with pytest.raises(SystemExit) as erro:
        etapa12.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    assert "modo demo ligado" in str(erro.value) and not falsa.pedidos


def test_parar_vende_tudo_mesmo_com_a_trava_vermelha(verde):
    pasta, cfg, kw, falsa = verde
    etapa12.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    (pasta / "paper" / "PARAR.txt").write_text("x", encoding="utf-8")
    antes = len(falsa.pedidos)
    r, _ = etapa12.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 3), **kw)
    novos = falsa.pedidos[antes:]
    assert not r["liberado"] and novos and all(p["lado"] == "sell" for p in novos) and not r["conta"]["posicoes"]
    depois = len(falsa.pedidos)
    r, _ = etapa12.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 4), **kw)
    assert len(falsa.pedidos) == depois and not r["ordens"]  # sem posições, nada mais a fazer


def test_trava_vermelha_com_posicoes_abertas_avisa(verde, capsys):
    pasta, cfg, kw, falsa = verde
    etapa12.executar(cfg, pasta, abrir=False, agora_ms=ms(22, 1), **kw)
    desligado = configuracao(pasta, REAL_HABILITADO=False)
    antes = len(falsa.pedidos)
    r, _ = etapa12.executar(desligado, pasta, abrir=False, agora_ms=ms(22, 2), **kw)
    assert len(falsa.pedidos) == antes and not r["ordens"]
    assert "posições abertas" in capsys.readouterr().out
    status = json.loads((pasta / "paper" / "real_status.json").read_text(encoding="utf-8"))
    assert status["posicoes_abertas"] and status["eventos"][-1]["tipo"] == "travas"
    telegram = TelegramFalso()
    etapa8.executar(desligado, pasta, abrir=False, abrir_url=telegram, agora_ms=ms(22, 9),
                    **{k: v for k, v in kw.items() if k != "criar"})
    texto = telegram.mensagens()[0]
    assert "Dinheiro de verdade: travado (" in texto and "Posições abertas:" in texto
    assert "Conta de verdade (OKX):" in texto


def test_status_so_mostra(verde):
    pasta, cfg, kw, falsa = verde
    r, caminho = etapa12.executar(cfg, pasta, abrir=False, so_status=True, agora_ms=ms(22, 1), **kw)
    assert r["liberado"] and not r["ordens"] and not falsa.pedidos
    assert "Liberado" in caminho.read_text(encoding="utf-8")


def test_a_8s_so_chama_a_etapa_12_quando_habilitada(tmp_path, monkeypatch):
    chamadas = []
    monkeypatch.setattr(etapa12, "executar", lambda *a, **k: chamadas.append(1))
    monkeypatch.setattr(etapa8.etapa5, "executar", lambda *a, **k: None)
    kw = _kw()
    etapa8.rodada_completa(configuracao(tmp_path), tmp_path, abrir=False, abrir_url=TelegramFalso(),
                           agora_ms=ms(22, 9), **kw)
    assert chamadas == []
    etapa8.rodada_completa(configuracao(tmp_path, REAL_HABILITADO=True), tmp_path, abrir=False,
                           abrir_url=TelegramFalso(), agora_ms=ms(22, 10), **kw)
    assert chamadas == [1]
