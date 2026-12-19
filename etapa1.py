"""
ETAPA 1 — baixar dados + testar uma estratégia (sem dinheiro de verdade)

Como rodar:
    python etapa1.py              baixa/atualiza os dados e gera o relatório
    python etapa1.py --offline    usa só os dados já baixados (sem internet)
    python etapa1.py --nao-abrir  não abre o relatório no navegador no final

As configurações (pares, velas, datas, estratégia...) ficam em config.py.
"""

import argparse
import sys
import webbrowser
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

from robo import backtest as bt  # noqa: E402
from robo import dados, relatorio  # noqa: E402
from robo.estrategias import DESCRICOES, ESTRATEGIAS, resumo_parametros  # noqa: E402
from robo.formato import moeda, pct  # noqa: E402

MINIMO_DE_VELAS = 250


def validar(cfg):
    erros = []
    if not cfg.PARES:
        erros.append("PARES está vazio: coloque pelo menos um par, ex.: [\"BTC/USDT\"]")
    if not cfg.CORRETORAS:
        erros.append("CORRETORAS está vazio: use, por exemplo, [\"binance\"]")
    try:
        datetime.strptime(cfg.DATA_INICIAL, "%Y-%m-%d")
    except (TypeError, ValueError):
        erros.append(f"DATA_INICIAL precisa ser ano-mês-dia, ex.: \"2023-01-01\" (está {cfg.DATA_INICIAL!r})")
    if not cfg.CAPITAL_INICIAL or cfg.CAPITAL_INICIAL <= 0:
        erros.append("CAPITAL_INICIAL precisa ser maior que zero")
    if not 0 <= cfg.TAXA < 0.05:
        erros.append("TAXA parece errada: 0.001 quer dizer 0,1%")
    if not 0 <= cfg.SLIPPAGE < 0.05:
        erros.append("SLIPPAGE parece errado: 0.0005 quer dizer 0,05%")
    if cfg.ESTRATEGIA.get("nome") not in ESTRATEGIAS:
        erros.append(f"ESTRATEGIA['nome'] precisa ser um destes: {', '.join(ESTRATEGIAS)}")
    stop = cfg.ESTRATEGIA.get("stop_loss", 0) or 0
    if not 0 <= stop < 1:
        erros.append("stop_loss parece errado: 0.08 quer dizer 8% (0 = sem stop)")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))


def obter_velas(cfg, pasta_dados, offline, criar_corretora=None):
    """Devolve (nome da corretora, [(par, velas), ...])."""
    conjuntos, corretora = [], None
    if offline:
        print("Modo offline: usando os dados que já estão na pasta dados/")
        for par in cfg.PARES:
            nome, velas = dados.ler_salvo(cfg.CORRETORAS, par, cfg.TIMEFRAME, cfg.DATA_INICIAL, pasta_dados)
            if velas is None:
                print(f"  - {par}: não achei dados salvos com essas configurações, vou pular.")
                continue
            corretora = corretora or nome
            conjuntos.append((par, velas))
        return corretora, conjuntos

    print("1/3  Baixando os preços (dados públicos, sem chave de API)...")
    extra = {"criar": criar_corretora} if criar_corretora else {}
    ex, pares = dados.conectar(cfg.CORRETORAS, cfg.PARES, cfg.TIMEFRAME, **extra)
    for par in pares:
        conjuntos.append((par, dados.data_download(ex, par, cfg.TIMEFRAME, cfg.DATA_INICIAL, pasta_dados)))
    return ex.id, conjuntos


def testar(cfg, conjuntos, pasta_resultados):
    estrategia = ESTRATEGIAS[cfg.ESTRATEGIA["nome"]]
    params = {k: v for k, v in cfg.ESTRATEGIA.items() if k not in ("nome", "stop_loss")}
    stop = float(cfg.ESTRATEGIA.get("stop_loss", 0) or 0)
    pasta_resultados.mkdir(parents=True, exist_ok=True)
    resultados = []
    for par, velas in conjuntos:
        if len(velas) < MINIMO_DE_VELAS:
            print(f"  - {par}: só {len(velas)} velas, pouco para testar (mínimo {MINIMO_DE_VELAS}). Pulando.")
            continue
        entrada, saida, indicadores = estrategia(velas, **params)
        res = bt.backtest(velas, entrada, saida, cfg.CAPITAL_INICIAL, cfg.TAXA, cfg.SLIPPAGE, stop)
        m = bt.metricas(res)
        r = {
            "par": par, "id": par.replace("/", ""), "velas": velas, "indicadores": indicadores,
            "res": res, "m": m, "obs": bt.observacoes(m),
            "mensal": bt.retornos_por_periodo(res.timestamps, res.patrimonio, res.capital_inicial),
            "anual": bt.retornos_por_periodo(res.timestamps, res.patrimonio, res.capital_inicial, mensal=False),
            "anual_bh": bt.retornos_por_periodo(res.timestamps, res.buy_hold, res.capital_inicial, mensal=False),
        }
        salvar_operacoes(r, pasta_resultados)
        resultados.append(r)
    return resultados


def salvar_operacoes(r, pasta):
    import pandas as pd

    linhas = [{
        "compra_utc": pd.to_datetime(op.entrada_ts, unit="ms", utc=True).strftime("%Y-%m-%d %H:%M"),
        "venda_utc": pd.to_datetime(op.saida_ts, unit="ms", utc=True).strftime("%Y-%m-%d %H:%M"),
        "preco_compra": op.preco_entrada, "preco_venda": op.preco_saida, "quantidade": op.quantidade,
        "investido_usdt": round(op.investido, 4), "recebido_usdt": round(op.recebido, 4),
        "lucro_usdt": round(op.lucro, 4), "resultado_pct": round(op.retorno * 100, 4),
        "taxas_usdt": round(op.taxas, 4), "motivo": op.motivo,
    } for op in r["res"].operacoes]
    colunas = ["compra_utc", "venda_utc", "preco_compra", "preco_venda", "quantidade", "investido_usdt",
               "recebido_usdt", "lucro_usdt", "resultado_pct", "taxas_usdt", "motivo"]
    pd.DataFrame(linhas, columns=colunas).to_csv(pasta / f"operacoes_{r['id']}.csv", index=False)


def imprimir_resumo(resultados, total):
    print("\nResumo (estratégia contra buy & hold = só comprar e segurar):")
    print(f"  {'Par':<13}{'Estratégia':>11}{'Buy & hold':>12}{'Operações':>11}{'Acerto':>8}{'Queda máx.':>12}")
    linhas = [(r["par"], r["m"]) for r in resultados] + [("Todos juntos", total)]
    for nome, m in linhas:
        print(f"  {nome:<13}{pct(m['retorno'], menos='-'):>11}{pct(m['retorno_bh'], menos='-'):>12}"
              f"{m['operacoes']:>11}{pct(m['acerto'], 0, sinal=False):>8}{pct(m['queda_maxima'], menos='-'):>12}")
    print(f"\n  {total['pares_que_ganharam_do_bh']} de {total['pares']} pares ganharam do buy & hold. "
          f"Taxas pagas no total: {moeda(total['taxas'], menos='-')} USDT.")


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None):
    pasta_base = Path(pasta_base)
    validar(cfg)
    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 1: baixar dados + testar a estratégia")
    print(" (simulação com o passado: nenhum dinheiro de verdade)")
    print("=" * 64)

    corretora, conjuntos = obter_velas(cfg, pasta_base / "dados", offline, criar_corretora)
    if not conjuntos:
        raise SystemExit("Não tenho dados de nenhum par para testar.")

    print("\n2/3  Testando a estratégia vela por vela...")
    resultados = testar(cfg, conjuntos, pasta_base / "resultados")
    if not resultados:
        raise SystemExit("Nenhum par tinha velas suficientes para testar. Tente uma DATA_INICIAL mais antiga.")
    total = bt.combinar(resultados, cfg.CAPITAL_INICIAL)

    print("3/3  Montando o relatório...")
    est = cfg.ESTRATEGIA
    params = resumo_parametros(est["nome"], {k: v for k, v in est.items() if k not in ("nome", "stop_loss")})
    stop = est.get("stop_loss", 0) or 0
    info = {
        "titulo": f"Backtest: {DESCRICOES.get(est['nome'], est['nome']).lower()}",
        "corretora": corretora,
        "timeframe": cfg.TIMEFRAME,
        "intradiario": not cfg.TIMEFRAME.endswith(("d", "w", "M")),
        "gerado_em": datetime.now().strftime("%d/%m/%Y às %H:%M"),
        "resumo_config": [
            ("Corretora", corretora),
            ("Velas", cfg.TIMEFRAME),
            ("Desde", datetime.strptime(cfg.DATA_INICIAL, "%Y-%m-%d").strftime("%d/%m/%Y")),
            ("Capital por par", f"{moeda(cfg.CAPITAL_INICIAL, 0)} USDT"),
            ("Custos por ordem", f"taxa {pct(cfg.TAXA, 2, sinal=False)} + slippage {pct(cfg.SLIPPAGE, 2, sinal=False)}"),
            ("Estratégia", f"{DESCRICOES.get(est['nome'], est['nome'])} ({params})"),
            ("Stop", f"{pct(stop, 0, sinal=False)} abaixo da compra" if stop else "sem stop"),
        ],
    }
    caminho = relatorio.gerar_relatorio(resultados, total, info, pasta_base / "resultados" / "relatorio_etapa1.html")
    imprimir_resumo(resultados, total)
    print(f"\nRelatório: {caminho}")
    print(f"Operações de cada par (abre no Excel): {pasta_base / 'resultados'}")
    if abrir:
        print("Abrindo o relatório no navegador...")
        webbrowser.open(caminho.resolve().as_uri())
    return resultados, total, caminho


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 1: baixa os preços e testa a estratégia (sem dinheiro real).")
    parser.add_argument("--offline", action="store_true", help="não baixa nada; usa os dados já salvos na pasta dados/")
    parser.add_argument("--nao-abrir", action="store_true", help="não abre o relatório no navegador no final")
    args = parser.parse_args(argv)
    import config

    try:
        executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir)
    except KeyboardInterrupt:
        print("\nInterrompido. Pode rodar de novo quando quiser: os pares que já terminaram de baixar ficam salvos.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
