"""Teste de ponta a ponta da etapa 5: várias rodadas de paper trading com o relógio da corretora andando."""

import json
import os
import re

import numpy as np
import pandas as pd
import pytest

import etapa5
from contexto_falso import baixar_falso
from corretora_ao_vivo import CorretoraAoVivo
from robo import dados, paper
from sintetico import gerar_velas
from test_dados import INICIO_2023, PASSO_4H
from test_etapa4 import configuracao_etapa4, escrever_sobreviventes

MINUTO = 60_000
REGRA_RAPIDA = {"familia": "cruzamento_medias", "parametros": {"media_rapida": 5, "media_lenta": 20, "stop_loss": 0.03},
                "descricao": "Médias 5/20 · stop 3%"}
META = {"corretora": "binance", "data_inicial": "2023-01-01", "fim_do_treino": "2024-12-31", "capital_inicial": 1000.0,
        "taxa": 0.001, "slippage": 0.0005}


@pytest.fixture
def corretora():
    historicos = {}
    for k, par in enumerate(["BTC/USDT", "ETH/USDT"]):
        historicos[(par, "4h")] = gerar_velas(n=8000, passo_ms=PASSO_4H, inicio_ms=INICIO_2023, semente=30 + k)
        historicos[(par, "1d")] = gerar_velas(n=1400, passo_ms=86_400_000, inicio_ms=INICIO_2023, semente=40 + k)
    ex = CorretoraAoVivo(historicos, agora=0)
    ex.ts = historicos[("BTC/USDT", "4h")]["timestamp"].tolist()
    ex.agora = ex.ts[7000] + 5 * MINUTO
    return ex


def configuracao(pasta, **mudancas):
    return configuracao_etapa4(PASTA_DO_PAPER=str(pasta / "paper"), PAPER_DIAS_MINIMOS=5, PAPER_OPERACOES_MINIMAS=2,
                               **mudancas)


def escrever_carteira(pasta, regra=REGRA_RAPIDA):
    fatias = [{"ideia": 1, "par": par, "timeframe": "4h", **regra, "peso": 0.5, "capital": 500.0}
              for par in ("BTC/USDT", "ETH/USDT")]
    caminho = pasta / "resultados" / "carteira_etapa4.json"
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps({"meta": META, "fatias": fatias}, ensure_ascii=False), encoding="utf-8")


def rodadas(pasta, ex, velas, cfg=None, pular=1, inicio=7000, **kw):
    """Uma rodada 5 minutos depois da abertura de cada vela de 4 horas (ou de `pular` em `pular` velas)."""
    cfg = cfg or configuracao(pasta)
    r = None
    for k in range(inicio, inicio + velas, pular):
        ex.agora = ex.ts[k] + 5 * MINUTO
        r = etapa5.executar(cfg, pasta, abrir=False, criar_corretora=lambda nome: ex, **kw)
    return r


def test_a_primeira_rodada_cria_a_conta_fora_do_projeto(tmp_path, corretora, capsys):
    escrever_sobreviventes(tmp_path)  # sem carteira: a etapa 4 roda antes, sozinha
    r = rodadas(tmp_path, corretora, 1)
    saida = capsys.readouterr().out
    assert "Vou rodar a etapa 4 primeiro" in saida and "Nova: 1.000 USDT" in saida
    conta = paper.carregar(str(tmp_path / "paper" / "conta.json"))
    assert len(conta["rodadas"]) == 1 and conta["criada_ms"] == corretora.agora
    passos = {"4h": PASSO_4H, "1d": 86_400_000}
    for f in conta["fatias"]:  # cada fatia começa na última vela fechada do seu tempo de vela
        assert f["inicio_ts"] + passos[f["timeframe"]] <= corretora.agora < f["inicio_ts"] + 2 * passos[f["timeframe"]]
    assert (tmp_path / "paper" / "registro.txt").read_text(encoding="utf-8").count("\n") == 1
    assert not (tmp_path / "paper" / "conta.json.trava").exists()
    html = r["caminho"].read_text(encoding="utf-8")
    for secao in ['id="resumo"', 'id="conferencia"', 'id="posicoes"', 'id="operacoes"', 'id="fatias"']:
        assert secao in html


def test_varias_rodadas_fazem_o_mesmo_que_o_backtest(tmp_path, corretora):
    escrever_carteira(tmp_path)
    r = rodadas(tmp_path, corretora, 80)
    conta, info = r["conta"], r["info"]
    assert len(conta["rodadas"]) == 80
    assert info["fechadas"] >= 2
    assert all(c["ok"] for c in info["conferencias"]) and info["diferencas"] == 0
    assert sum(c["eventos"] for c in info["conferencias"]) >= 4  # compras e vendas conferidas uma a uma
    situacoes = {rotulo: s for rotulo, s, _ in info["checklist"]}
    assert situacoes["Ao vivo igual ao backtest"] == "ok"
    assert situacoes["Robô ligado na hora das ordens"] == "ok"  # rodou em toda vela
    assert situacoes["Custo real dentro do previsto"] == "ok"  # o preço de agora é 0,03% acima da abertura
    assert all(x["como"] == "ao vivo" for f in conta["fatias"] for x in f["execucoes"])
    html = r["caminho"].read_text(encoding="utf-8")
    assert "NaN" not in html and ">nan" not in html and "None" not in html
    bruto = re.search(r'id="dados-graficos">(.*?)</script>', html, re.S).group(1)
    dados_html = json.loads(bruto, parse_constant=lambda c: (_ for _ in ()).throw(ValueError(c)))
    assert [s["n"] for s in dados_html["CONTA"]["pat"]["s"]][-1] == "Conta de mentira"


def test_com_o_robo_desligado_as_ordens_sao_recuperadas_e_batem(tmp_path, corretora):
    escrever_carteira(tmp_path)
    r = rodadas(tmp_path, corretora, 80, pular=9)  # rodando só de 9 em 9 velas
    execucoes = [x for f in r["conta"]["fatias"] for x in f["execucoes"]]
    assert any(x["como"] == "recuperada" for x in execucoes)
    assert all(c["ok"] for c in r["info"]["conferencias"])
    situacoes = {rotulo: s for rotulo, s, _ in r["info"]["checklist"]}
    assert situacoes["Robô ligado na hora das ordens"] == "problema"


def test_rodar_duas_vezes_na_mesma_hora_nao_repete_ordem(tmp_path, corretora):
    escrever_carteira(tmp_path)
    rodadas(tmp_path, corretora, 40)
    antes = paper.carregar(str(tmp_path / "paper" / "conta.json"))
    corretora.agora += 20 * MINUTO  # mesma vela aberta
    depois = etapa5.executar(configuracao(tmp_path), tmp_path, abrir=False, criar_corretora=lambda nome: corretora)["conta"]
    assert [f["operacoes"] for f in depois["fatias"]] == [f["operacoes"] for f in antes["fatias"]]
    assert [f["aberta"] for f in depois["fatias"]] == [f["aberta"] for f in antes["fatias"]]
    assert len(depois["rodadas"]) == len(antes["rodadas"]) + 1


def test_offline_so_refaz_o_relatorio(tmp_path, corretora):
    escrever_carteira(tmp_path)
    rodadas(tmp_path, corretora, 5)
    (tmp_path / "resultados" / "relatorio_etapa5.html").unlink()
    r = etapa5.executar(configuracao(tmp_path), tmp_path, offline=True, abrir=False)
    assert len(r["conta"]["rodadas"]) == 5 and r["caminho"].exists()


def test_recomecar_guarda_a_conta_antiga(tmp_path, corretora):
    escrever_carteira(tmp_path)
    rodadas(tmp_path, corretora, 3)
    r = rodadas(tmp_path, corretora, 1, inicio=7003, recomecar=True)
    antigas = [n for n in os.listdir(tmp_path / "paper") if n.startswith("conta_ate_")]
    assert len(antigas) == 1 and len(r["conta"]["rodadas"]) == 1


def test_a_trava_impede_duas_rodadas_ao_mesmo_tempo(tmp_path, corretora):
    escrever_carteira(tmp_path)
    (tmp_path / "paper").mkdir()
    (tmp_path / "paper" / "conta.json.trava").write_text("123")
    with pytest.raises(SystemExit) as erro:
        rodadas(tmp_path, corretora, 1)
    assert "Outra rodada" in str(erro.value)


def test_sempre_ligado_roda_e_espera_a_proxima_hora(tmp_path, corretora):
    escrever_carteira(tmp_path)
    oito_horas = 1_766_217_600  # 20/12/2025 08:00 UTC
    relogio = {"agora": oito_horas + 23 * 60.0}  # 08:23
    esperas = []

    def dormir(s):
        esperas.append(s)
        relogio["agora"] += s
        corretora.agora += int(s * 1000)

    pedidos = []

    def acordado(ligar):
        pedidos.append(ligar)
        return True

    feitas = etapa5.sempre(configuracao(tmp_path), tmp_path, abrir=False, criar_corretora=lambda nome: corretora,
                           relogio=lambda: relogio["agora"], dormir=dormir, maximo=2, acordado=acordado)
    assert feitas == 2 and esperas and max(esperas) <= 30
    assert pedidos == [True, False]  # pede para o PC não dormir e devolve ao normal no fim
    assert len(paper.carregar(str(tmp_path / "paper" / "conta.json"))["rodadas"]) == 2
    assert etapa5.proxima_rodada(oito_horas + 23 * 60) == oito_horas + 65 * 60  # 08:23 -> 09:05
    assert etapa5.proxima_rodada(oito_horas + 3 * 60) == oito_horas + 5 * 60  # 08:03 -> 08:05
    assert etapa5.proxima_rodada(oito_horas + 5 * 60) == oito_horas + 65 * 60  # 08:05 em ponto -> 09:05


def test_internet_caindo_no_meio_nao_desliga_o_robo(tmp_path, corretora, capsys):
    escrever_carteira(tmp_path)
    relogio = {"agora": 1_766_217_600.0}
    chamadas = []

    def dormir(s):
        relogio["agora"] += s
        corretora.agora += int(s * 1000)

    def criar(nome):
        chamadas.append(nome)
        if 2 <= len(chamadas) <= 4:  # na 2ª rodada a internet caiu: nenhuma das 3 corretoras responde
            raise ConnectionError("internet caiu")
        return corretora

    feitas = etapa5.sempre(configuracao(tmp_path), tmp_path, abrir=False, criar_corretora=criar,
                           relogio=lambda: relogio["agora"], dormir=dormir, maximo=3, acordado=lambda ligar: False)
    assert feitas == 3
    saida = capsys.readouterr().out
    assert "Esta rodada não rodou: nenhuma corretora respondeu. Tento de novo" in saida
    assert "o PC sem dormir" in saida
    assert len(paper.carregar(str(tmp_path / "paper" / "conta.json"))["rodadas"]) == 2  # a 1ª e a 3ª


def test_sempre_para_logo_se_a_primeira_rodada_nao_pode_rodar(tmp_path):
    cfg = configuracao(tmp_path)
    cfg.CAPITAL_DO_PAPER = 0
    pedidos = []
    with pytest.raises(SystemExit):
        etapa5.sempre(cfg, tmp_path, abrir=False, maximo=3, acordado=lambda ligar: pedidos.append(ligar) or True)
    assert pedidos == [True, False]


def test_manter_acordado_so_age_no_windows():
    import sys
    if sys.platform != "win32":
        assert etapa5.manter_acordado(True) is False and etapa5.manter_acordado(False) is False


def test_o_filtro_escolhido_na_etapa4b_vale_ao_vivo(tmp_path, corretora):
    escrever_carteira(tmp_path)
    filtro = {"id": "ganancia", "serie": "medo_ganancia", "nome": "Não compra com ganância extrema", "acima_de": 0,
              "regra": "teste: bloqueia sempre"}
    (tmp_path / "resultados" / "filtros_etapa4b.json").write_text(
        json.dumps({"filtros": [filtro], "escolhido": "ganancia"}), encoding="utf-8")
    pasta_dados = tmp_path / "dados"
    pasta_dados.mkdir()
    from robo import contexto
    contexto.obter("medo_ganancia", pasta_dados, baixar=baixar_falso)  # índice de mentira salvo
    r = rodadas(tmp_path, corretora, 40, baixar=baixar_falso)
    assert r["conta"]["filtro"]["id"] == "ganancia"
    assert r["info"]["fechadas"] == 0 and r["info"]["abertas"] == 0  # o filtro não deixou comprar nenhuma vez


@pytest.mark.parametrize("mudanca, texto", [
    ({"CAPITAL_DO_PAPER": 0}, "CAPITAL_DO_PAPER"),
    ({"PAPER_DIAS_MINIMOS": 0}, "PAPER_DIAS_MINIMOS"),
    ({"PAPER_AO_VIVO_MINIMO": 1.5}, "PAPER_AO_VIVO_MINIMO"),
    ({"PASTA_DO_PAPER": 5}, "PASTA_DO_PAPER"),
])
def test_config_invalida(tmp_path, mudanca, texto):
    cfg = configuracao(tmp_path)
    for nome, valor in mudanca.items():
        setattr(cfg, nome, valor)
    with pytest.raises(SystemExit) as erro:
        etapa5.executar(cfg, tmp_path, abrir=False)
    assert texto in str(erro.value)


def test_sem_conta_o_offline_explica(tmp_path):
    with pytest.raises(SystemExit) as erro:
        etapa5.executar(configuracao(tmp_path), tmp_path, offline=True, abrir=False)
    assert "Ainda não existe conta" in str(erro.value)


def test_velas_salvas_batem_com_as_da_corretora(tmp_path, corretora):
    escrever_carteira(tmp_path)
    rodadas(tmp_path, corretora, 2)
    conta = paper.carregar(str(tmp_path / "paper" / "conta.json"))
    salvas = etapa5.ler_velas_salvas(conta, tmp_path / "dados")
    assert set(salvas) == {("BTC/USDT", "4h"), ("ETH/USDT", "4h")}
    v = salvas[("BTC/USDT", "4h")]
    assert int(v["timestamp"].iloc[-1]) == corretora.ts[7000]  # a última vela fechada
    assert isinstance(v, pd.DataFrame) and np.all(np.diff(v["timestamp"].to_numpy()) == PASSO_4H)
    assert dados.velas_faltando(v, PASSO_4H) == 0
