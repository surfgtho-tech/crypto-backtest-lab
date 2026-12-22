"""
ETAPA 6 — BASE ESTATÍSTICA: o robô se audita antes de operar sozinho (sem dinheiro de verdade)

Responde três perguntas com estatística:
  1. Sorte ou vantagem? Quem testa milhares de combinações sempre acha uma que parece genial. O Sharpe
     deflacionado e o teste de Hansen descontam a sorte de ter testado tanta coisa.
  2. O método de escolher funciona em dados novos, várias vezes seguidas? O walk-forward repete
     minerar → escolher → operar os 3 meses seguintes, de 3 em 3 meses, e compara com escolher no sorteio.
  3. Quanto dá para perder em um ano? O Monte Carlo monta milhares de anos possíveis da carteira atual.
O resultado vira um checklist de confiança estatística e os limites de perda que os disjuntores vão usar.

Como rodar:
    python etapa6.py              atualiza os preços e refaz todas as contas
    python etapa6.py --offline    usa só os dados já baixados (sem internet)
    python etapa6.py --nao-abrir  não abre o relatório no navegador no final
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

import etapa2  # noqa: E402
import etapa3  # noqa: E402
import etapa4  # noqa: E402
from robo import carteira, estatistica, funil, mineracao, navegador, walkforward  # noqa: E402
from robo import matriz as mtz  # noqa: E402
from robo import relatorio_etapa6 as relatorio  # noqa: E402
from robo.formato import data_br, milhar, num, pct  # noqa: E402

ARQUIVO_CANDIDATAS = Path("resultados") / "candidatas_etapa2.json"
ARQUIVO_SOBREVIVENTES = Path("resultados") / "sobreviventes_etapa3.json"
ARQUIVO_CARTEIRA = Path("resultados") / "carteira_etapa4.json"
ARQUIVO_FILTROS = Path("resultados") / "filtros_etapa4b.json"
ARQUIVO_SAIDA = Path("resultados") / "estatistica_etapa6.json"
SEMENTE = 20261220  # sorteios sempre iguais: rodar de novo dá o mesmo resultado com os mesmos dados


def _inteiro(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _numero(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def validar(cfg):
    p = {
        "treino_meses": getattr(cfg, "WF_TREINO_MESES", 12),
        "teste_meses": getattr(cfg, "WF_TESTE_MESES", 3),
        "minimo_operacoes": getattr(cfg, "WF_MINIMO_OPERACOES", 8),
        "sorteios": getattr(cfg, "WF_SORTEIOS", 500),
        "melhor_que_sorteio": getattr(cfg, "WF_MELHOR_QUE_SORTEIO", 0.80),
        "amostras": getattr(cfg, "BOOTSTRAP_AMOSTRAS", 1000),
        "bloco": getattr(cfg, "BOOTSTRAP_BLOCO_DIAS", 10),
        "caminhos": getattr(cfg, "MONTE_CARLO_CAMINHOS", 10_000),
        "confianca": getattr(cfg, "CONFIANCA_MINIMA", 0.95),
    }
    erros = []
    if not (_inteiro(p["treino_meses"]) and 3 <= p["treino_meses"] <= 36):
        erros.append("WF_TREINO_MESES precisa ser um número inteiro de meses, entre 3 e 36 (ex.: 12)")
    if not (_inteiro(p["teste_meses"]) and 1 <= p["teste_meses"] <= 12):
        erros.append("WF_TESTE_MESES precisa ser um número inteiro de meses, entre 1 e 12 (ex.: 3)")
    if not (_inteiro(p["minimo_operacoes"]) and 1 <= p["minimo_operacoes"] <= 200):
        erros.append("WF_MINIMO_OPERACOES precisa ser um número inteiro entre 1 e 200 (ex.: 8)")
    if not (_inteiro(p["sorteios"]) and 50 <= p["sorteios"] <= 5000):
        erros.append("WF_SORTEIOS precisa ser um número inteiro entre 50 e 5000 (ex.: 500)")
    if not (_numero(p["melhor_que_sorteio"]) and 0 < p["melhor_que_sorteio"] < 1):
        erros.append("WF_MELHOR_QUE_SORTEIO precisa ficar entre 0 e 1 (0.80 = ganhar de 80%)")
    if not (_inteiro(p["amostras"]) and 200 <= p["amostras"] <= 20_000):
        erros.append("BOOTSTRAP_AMOSTRAS precisa ser um número inteiro entre 200 e 20000 (ex.: 1000)")
    if not (_numero(p["bloco"]) and 1 <= p["bloco"] <= 60):
        erros.append("BOOTSTRAP_BLOCO_DIAS precisa ficar entre 1 e 60 dias (ex.: 10)")
    if not (_inteiro(p["caminhos"]) and 1000 <= p["caminhos"] <= 100_000):
        erros.append("MONTE_CARLO_CAMINHOS precisa ser um número inteiro entre 1000 e 100000 (ex.: 10000)")
    if not (_numero(p["confianca"]) and 0.5 <= p["confianca"] < 1):
        erros.append("CONFIANCA_MINIMA precisa ficar entre 0.5 e 0.999 (0.95 = 95%)")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    return p


def _ms(dia):
    return int(pd.Timestamp(dia, tz="UTC").value // 1_000_000)


def _chave(par, timeframe, familia, parametros):
    return (par, timeframe, familia, json.dumps(parametros, sort_keys=True))


def preparar_entradas(cfg, pasta_base, offline, criar_corretora):
    """As saídas das etapas 2, 3, 4 e 4b. Roda antes as que ainda não rodaram nesta pasta."""
    arquivo = pasta_base / ARQUIVO_CANDIDATAS
    if not arquivo.exists():
        print("Ainda não tenho as candidatas da etapa 2 nesta pasta. Vou rodar a etapa 2 primeiro...\n")
        etapa2.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora)
        print()
    meta, candidatas = funil.carregar_candidatas(arquivo)
    if not (pasta_base / ARQUIVO_SOBREVIVENTES).exists():
        print("Ainda não tenho as sobreviventes da etapa 3 nesta pasta. Vou rodar a etapa 3 primeiro...\n")
        etapa3.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora)
        print()
    _, sobreviventes = carteira.carregar_sobreviventes(pasta_base / ARQUIVO_SOBREVIVENTES)
    if sobreviventes and not (pasta_base / ARQUIVO_CARTEIRA).exists():
        print("Ainda não tenho a carteira da etapa 4 nesta pasta. Vou rodar a etapa 4 primeiro...\n")
        etapa4.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora)
        print()
    fatias = []
    if (pasta_base / ARQUIVO_CARTEIRA).exists():
        fatias = json.loads((pasta_base / ARQUIVO_CARTEIRA).read_text(encoding="utf-8"))["fatias"]
    filtro = None
    if (pasta_base / ARQUIVO_FILTROS).exists():
        salvo = json.loads((pasta_base / ARQUIVO_FILTROS).read_text(encoding="utf-8"))
        filtro = next((f for f in salvo.get("filtros", []) if f.get("id") == salvo.get("escolhido")), None)
    return meta, candidatas, sobreviventes, fatias, filtro


def sorte_ou_vantagem(m, meta, candidatas, sobreviventes, cfg, p, rng):
    """Sharpe deflacionado de cada candidata e teste de Hansen, no período de treino da etapa 2."""
    a, b = m.periodo(_ms(meta["data_inicial"]), _ms(meta["fim_do_treino"]) + mtz.DIA)
    tabela = mtz.medir(m, a, b, cfg.MINIMO_OPERACOES)
    x = m.retornos[a:b]
    desvio = x.std(axis=0, ddof=1)
    validas = np.flatnonzero(~tabela["poucas_operacoes"].to_numpy() & (desvio > 1e-12))
    if len(validas) < 2:
        raise SystemExit("Poucas combinações com operações suficientes no treino para medir a sorte. "
                         "Confira MINIMO_OPERACOES e BUSCA no config.py.")
    sharpes = x[:, validas].mean(axis=0) / desvio[validas]
    variancia = float(np.var(sharpes, ddof=1))
    rho = estatistica.correlacao_media(x[:, validas], semente=SEMENTE)
    independentes = estatistica.testes_independentes(len(validas), rho)
    sorte = estatistica.maximo_esperado(independentes, variancia)

    nomes_sobreviventes = {_chave(s["par"], s["timeframe"], s["familia"], s["parametros"]) for s in sobreviventes}
    lista = []
    for c in candidatas:
        coluna = m.coluna(c["par"], c["timeframe"], c["familia"], c["parametros"])
        if coluna is None:
            continue
        r = x[:, coluna]
        dsr, _ = estatistica.sharpe_deflacionado(r, independentes, variancia)
        lista.append({
            "par": c["par"], "timeframe": c["timeframe"], "familia": c["familia"], "parametros": c["parametros"],
            "descricao": c["descricao"],
            "sobrevivente": _chave(c["par"], c["timeframe"], c["familia"], c["parametros"]) in nomes_sobreviventes,
            "sharpe_ano": estatistica.ao_ano(estatistica.sharpe(r)),
            "psr": estatistica.sharpe_probabilistico(r, 0.0),
            "dsr": dsr,
            "operacoes": int(tabela.loc[coluna, "operacoes"]),
        })

    # Teste de Hansen contra quem fica comprado o mesmo tanto de tempo, sem escolher hora:
    # uma combinação que passa 40% do tempo comprada precisa ganhar de deixar 40% do dinheiro na moeda.
    pares = m.combos["par"].to_numpy()
    mercado = np.column_stack([m.mercado[par][a:b] for par in pares[validas]])
    exposicao = m.exposicao[a:b][:, validas].astype(float).mean(axis=0)
    excessos = x[:, validas] - exposicao * mercado
    spa = estatistica.teste_spa(excessos, amostras=p["amostras"], bloco_medio=p["bloco"], rng=rng)
    melhor = None
    if spa["melhor"] is not None:
        linha = m.combos.loc[int(validas[spa["melhor"]])]
        melhor = nome_da_combinacao(linha)
    return {
        "periodo": (int(m.dias[a]), int(m.dias[b - 1])),
        "dias": int(b - a),
        "testadas": int(len(m.combos)),
        "validas": int(len(validas)),
        "correlacao": rho,
        "independentes": independentes,
        "sharpe_da_sorte_ano": estatistica.ao_ano(sorte),
        "desvio_dos_sharpes_ano": estatistica.ao_ano(float(np.sqrt(variancia))),
        "candidatas": lista,
        "spa": {**spa, "melhor": melhor},
    }


def carteira_no_guardado(m, meta, fatias, taxa, slippage):
    """Resultado de cada dia da carteira da etapa 4 no período guardado (o que o paper trading opera)."""
    inicio = int(funil.inicio_do_guardado(meta["fim_do_treino"]).value // 1_000_000)
    a, b = m.periodo(inicio, int(m.dias[-1]) + mtz.DIA)
    if b - a < 20:
        return None, []
    entrar, _ = mtz.fatores_de_custo(taxa, slippage)
    valores, pesos, fora = [], [], []
    for f in fatias:
        coluna = m.coluna(f["par"], f["timeframe"], f["familia"], f["parametros"])
        if coluna is None:
            fora.append(f"{f['par']} {f['timeframe']} · {f['descricao']}")
            continue
        eq = np.cumprod(1 + m.retornos[a:b, coluna])
        if a > 0 and m.comprado[a - 1, coluna]:
            eq = eq * entrar
        valores.append(eq)
        pesos.append(float(f.get("capital") or f.get("peso") or 1.0))
    if not valores:
        return None, fora
    total = np.average(np.column_stack(valores), axis=1, weights=pesos)
    return np.r_[total[0] - 1, total[1:] / total[:-1] - 1], fora


def nome_da_combinacao(c):
    """"SOL/USDT 4h · Médias 15/50..." nas etapas por moeda; só o nome nas estratégias da cesta."""
    return c["descricao"] if c["par"] == "CESTA" else f"{c['par']} {c['timeframe']} · {c['descricao']}"


def montar_checklist(sv, wf, mc, fonte_mc, p, limite_queda):
    alfa = 1 - p["confianca"]
    itens = []
    spa = sv["spa"]
    itens.append((
        "A mineração achou algo que a sorte não explica",
        "ok" if spa["p"] <= alfa else "problema",
        f"teste de Hansen com {milhar(sv['independentes'])} apostas independentes: p = {num(spa['p'], 2)} "
        f"(precisa ser {num(alfa, 2)} ou menos; abaixo disso, a sorte dificilmente explica a melhor combinação)"))
    com_dsr = [c for c in sv["candidatas"] if c["dsr"] is not None]
    melhor = max(com_dsr, key=lambda c: c["dsr"]) if com_dsr else None
    itens.append((
        "Alguma candidata resiste à correção pelo número de testes",
        "ok" if melhor and melhor["dsr"] >= p["confianca"] else "problema",
        (f"a melhor, {nome_da_combinacao(melhor)}, tem "
         f"{pct(melhor['dsr'], 0, sinal=False)} de chance de ser real depois de descontar a sorte "
         f"(precisa de {pct(p['confianca'], 0, sinal=False)})") if melhor else "nenhuma candidata para medir"))
    acima = wf["melhor_que_sorteio"]
    itens.append((
        "Escolher pela nota ganha de escolher no sorteio",
        "ok" if acima is not None and acima >= p["melhor_que_sorteio"] else "problema",
        f"nos dados novos, o método ganhou de {pct(acima, 0, sinal=False)} das {wf['sorteio']['quantos']} escolhas "
        f"no sorteio (precisa de {pct(p['melhor_que_sorteio'], 0, sinal=False)})"))
    met, bh = wf["metodo"], wf["buy_hold"]
    if met["nota"] is not None and bh["nota"] is not None:
        ganhou = met["nota"] > bh["nota"]
        texto = (f"nota {num(met['nota'], 2)} contra {num(bh['nota'], 2)} do buy & hold das moedas "
                 f"({pct(met['retorno'], 0)} contra {pct(bh['retorno'], 0)}, em {len(wf['janelas'])} janelas)")
    else:
        ganhou = met["retorno"] > bh["retorno"]
        texto = f"{pct(met['retorno'], 0)} contra {pct(bh['retorno'], 0)} do buy & hold das moedas"
    itens.append(("Nos dados novos, o método ganha de segurar as moedas", "ok" if ganhou else "problema", texto))
    pior = mc["queda"]["p5"]
    itens.append((
        "O risco de um ano fica dentro do limite",
        "ok" if pior >= -limite_queda else "problema",
        f"em 1 de cada 20 anos simulados {fonte_mc}, a queda passa de {pct(pior, 0)} "
        f"(o limite do config.py é {pct(-limite_queda, 0)})"))
    return itens


PROXIMO_PASSO = ("Não é defeito do código, é o que falta de dados: mais moedas e mais ideias (o próximo bloco) dão "
                 "ao teste o poder de separar sorte de vantagem.")


def conclusao(itens, proximo=PROXIMO_PASSO):
    ok = sum(1 for _, s, _ in itens if s == "ok")
    if ok == len(itens):
        return ("Os números sustentam o robô: a vantagem resiste à correção pelos testes, se repete em dados novos e o "
                "risco cabe no limite. O próximo passo é provar isso ao vivo, no paper trading, por meses.")
    if itens[0][1] != "ok" and itens[1][1] != "ok":
        return ("Ainda não dá para confiar que o robô opere sozinho: com tanta coisa testada, o que a mineração achou "
                "cabe dentro do que a sorte produz. " + proximo)
    return (f"{ok} de {len(itens)} itens passaram: há sinais de vantagem, mas não o bastante para o robô operar sozinho. "
            "Os itens que falharam mostram onde trabalhar antes do paper trading.")


def imprimir_resumo(sv, wf, mc, fonte_mc, itens, origem="no treino da etapa 2", nome_bh="buy & hold das moedas"):
    spa = sv["spa"]
    print(f"\nSorte ou vantagem ({origem}):")
    print(f"  {milhar(sv['testadas'])} combinações testadas; {milhar(sv['validas'])} com operações suficientes, que "
          f"valem umas {milhar(sv['independentes'])} apostas independentes.")
    print(f"  Só por sorte, a melhor delas teria Sharpe de {num(sv['sharpe_da_sorte_ano'], 2, menos='-')} ao ano.")
    veredito = "a sorte dificilmente explica" if spa["p"] <= 0.05 else "precisaria ficar abaixo de 0,05 para a sorte não explicar"
    print(f"  Teste de Hansen: p = {num(spa['p'], 2)} ({veredito})")
    if sv["candidatas"]:
        print("  Candidatas (Sharpe ao ano no treino -> chance de ser real descontando os testes):")
        for c in sv["candidatas"]:
            marca = "  (sobrevivente)" if c["sobrevivente"] else ""
            print(f"    {nome_da_combinacao(c)}: {num(c['sharpe_ano'], 2, menos='-')} -> "
                  f"{pct(c['dsr'], 0, sinal=False)}{marca}")
    met, bh = wf["metodo"], wf["buy_hold"]
    print(f"\nWalk-forward ({len(wf['janelas'])} janelas, de {data_br(met['inicio'])} a {data_br(met['fim'])}):")
    print(f"  Método: {pct(met['retorno'], 1, menos='-')} (queda máxima {pct(met['queda_maxima'], 0, menos='-')}) · "
          f"{nome_bh}: {pct(bh['retorno'], 1, menos='-')} · ganhou de "
          f"{pct(wf['melhor_que_sorteio'], 0, sinal=False)} das escolhas no sorteio")
    print(f"\nMonte Carlo ({milhar(mc['caminhos'])} anos possíveis {fonte_mc}):")
    print(f"  Resultado do ano: metade termina acima de {pct(mc['retorno']['p50'], 0, menos='-')}; "
          f"1 em 20 termina abaixo de {pct(mc['retorno']['p5'], 0, menos='-')}")
    print(f"  Queda dentro do ano: metade cai até {pct(mc['queda']['p50'], 0, menos='-')}; "
          f"1 em 20 cai mais de {pct(mc['queda']['p5'], 0, menos='-')}")
    ok = sum(1 for _, s, _ in itens if s == "ok")
    print(f"\nConfiança estatística: {ok} de {len(itens)}")
    for rotulo, situacao, _ in itens:
        print(f"  [{'ok' if situacao == 'ok' else 'não'}] {rotulo}")


def _para_json(x):
    if isinstance(x, dict):
        return {str(k): _para_json(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_para_json(v) for v in x]
    if isinstance(x, (np.integer,)):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if not np.isfinite(x) else float(x)
    if isinstance(x, np.bool_):
        return bool(x)
    if isinstance(x, np.ndarray):
        return _para_json(x.tolist())
    return x


def salvar(caminho, meta, sv, wf, mc, fonte_mc, itens, limite_queda, p):
    saida = {
        "meta": {**meta, "gerado_em": datetime.now().isoformat(timespec="seconds"), "parametros": p},
        "sorte_ou_vantagem": sv,
        "walk_forward": {k: v for k, v in wf.items() if k not in ("dias", "curva", "curva_bh", "retornos")},
        "monte_carlo": {**mc, "fonte": fonte_mc},
        # o bloco dos disjuntores vai usar estes números: se a conta cair mais que isso, algo mudou
        "limites_para_disjuntores": {"queda_1_em_20_anos": mc["queda"]["p5"], "queda_1_em_100_anos": mc["queda"]["p1"],
                                     "limite_do_config": -limite_queda},
        "checklist": [{"item": a, "situacao": s, "detalhe": t} for a, s, t in itens],
        "confianca": sum(1 for _, s, _ in itens if s == "ok"),
    }
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(_para_json(saida), ensure_ascii=False, indent=2), encoding="utf-8")
    return caminho


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None):
    pasta_base = Path(pasta_base)
    p = validar(cfg)
    meta, candidatas, sobreviventes, fatias, filtro = preparar_entradas(cfg, pasta_base, offline, criar_corretora)
    taxa, slippage = meta["taxa"], meta["slippage"]
    rng = np.random.default_rng(SEMENTE)
    limite_queda = abs(cfg.FUNIL.get("queda_maxima") or 0.35)

    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 6: base estatística (o robô se audita)")
    print(" (sorte ou vantagem, walk-forward e Monte Carlo; nada aqui usa dinheiro de verdade)")
    print("=" * 64)
    pedidos = [(par, tf) for tf in cfg.TIMEFRAMES_ETAPA2 for par in cfg.PARES]
    velas = etapa3.obter_velas(cfg, meta, pedidos, pasta_base / "dados", offline, criar_corretora,
                               titulo="1/5  Atualizando os preços até hoje (dados públicos, sem chave de API)...")
    conjuntos = [(par, tf, velas[(par, tf)]) for par, tf in pedidos if (par, tf) in velas]
    if not conjuntos:
        raise SystemExit("Não tenho os preços das moedas. Rode sem --offline para baixar.")

    n = sum(1 for _ in mineracao.combinacoes(cfg.BUSCA)) * len(conjuntos)
    print(f"\n2/5  Rodando as {milhar(n)} combinações da etapa 2 no histórico inteiro, dia a dia...")
    inicio = time.perf_counter()
    m = mtz.montar(conjuntos, cfg.BUSCA, meta["capital_inicial"], taxa, slippage, avisar=etapa2._progresso())
    print(f"  {milhar(len(m.dias))} dias, de {data_br(int(m.dias[0]))} a {data_br(int(m.dias[-1]))} "
          f"({time.perf_counter() - inicio:.0f} s)")

    print(f"\n3/5  Sorte ou vantagem: Sharpe deflacionado e teste de Hansen ({milhar(p['amostras'])} históricos "
          "alternativos)...")
    sv = sorte_ou_vantagem(m, meta, candidatas, sobreviventes, cfg, p, rng)

    print(f"\n4/5  Walk-forward: escolhe com {p['treino_meses']} meses, opera os {p['teste_meses']} seguintes, repete "
          f"(e {p['sorteios']} vezes escolhendo no sorteio)...")
    wf = walkforward.rodar(m, cfg.BUSCA, p["treino_meses"], p["teste_meses"], p["minimo_operacoes"], cfg.CANDIDATAS,
                           cfg.CANDIDATAS_POR_PAR, taxa, slippage, sorteios=p["sorteios"], semente=SEMENTE)

    print(f"\n5/5  Monte Carlo: {milhar(p['caminhos'])} anos possíveis...")
    retornos, fora = carteira_no_guardado(m, meta, fatias, taxa, slippage) if fatias else (None, [])
    if retornos is not None:
        fonte_mc = "da carteira da etapa 4, no período guardado"
    else:
        retornos, fonte_mc = wf["retornos"], "do método do walk-forward, nos dados novos"
    for nome in fora:
        print(f"  - {nome}: fora da grade da etapa 2, ficou de fora do Monte Carlo.")
    mc = estatistica.monte_carlo(retornos, dias=365, caminhos=p["caminhos"], bloco_medio=p["bloco"], rng=rng)

    itens = montar_checklist(sv, wf, mc, fonte_mc, p, limite_queda)
    texto_final = conclusao(itens)
    pasta_res = pasta_base / "resultados"
    meta_saida = {"corretora": meta["corretora"], "data_inicial": meta["data_inicial"],
                  "fim_do_treino": meta["fim_do_treino"], "pares": cfg.PARES, "timeframes": cfg.TIMEFRAMES_ETAPA2,
                  "taxa": taxa, "slippage": slippage, "filtro_da_etapa_4b": filtro["nome"] if filtro else None}
    arquivo = salvar(pasta_res / ARQUIVO_SAIDA.name, meta_saida, sv, wf, mc, fonte_mc, itens, limite_queda, p)
    info = {"meta": meta_saida, "sv": sv, "wf": wf, "mc": mc, "fonte_mc": fonte_mc, "checklist": itens,
            "conclusao": texto_final, "parametros": p, "limite_queda": limite_queda, "filtro": filtro,
            "arquivo": "resultados/" + arquivo.name}
    caminho = relatorio.gerar_relatorio(info, pasta_res / "relatorio_etapa6.html")

    imprimir_resumo(sv, wf, mc, fonte_mc, itens)
    print(f"\n{texto_final}")
    print(f"\nRelatório: {caminho}")
    print(f"Números para os próximos blocos: {arquivo}")
    if abrir:
        navegador.abrir(caminho)
    return info, caminho


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 6: base estatística (sem dinheiro de verdade)")
    parser.add_argument("--offline", action="store_true", help="usar só os dados já baixados (sem internet)")
    parser.add_argument("--nao-abrir", action="store_true", help="não abrir o relatório no navegador no final")
    args = parser.parse_args(argv)
    import config
    try:
        executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir)
    except KeyboardInterrupt:
        print("\nParado.")


if __name__ == "__main__":
    main()
