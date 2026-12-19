"""
ETAPA 2 — minerar estratégias (sem dinheiro de verdade)

Testa automaticamente milhares de combinações (estratégia × parâmetros × par × tamanho de vela)
SÓ no período de treino, dá uma nota para cada uma e escolhe as candidatas para a etapa 3.

Como rodar:
    python etapa2.py              baixa/atualiza os dados e minera
    python etapa2.py --offline    usa só os dados já baixados (sem internet)
    python etapa2.py --nao-abrir  não abre o relatório no navegador no final

As configurações ficam em config.py, na parte "ETAPA 2".
"""

import argparse
import sys
import time
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

from robo import dados, mineracao  # noqa: E402
from robo import relatorio_etapa2 as relatorio  # noqa: E402
from robo.estrategias import DESCRICOES  # noqa: E402
from robo.formato import data_br, moeda, num, pct  # noqa: E402

MINIMO_DE_VELAS = 250


def validar(cfg):
    erros = []
    try:
        inicio = datetime.strptime(cfg.DATA_INICIAL, "%Y-%m-%d")
        fim = datetime.strptime(cfg.FIM_DO_TREINO, "%Y-%m-%d")
        if fim - inicio < timedelta(days=365):
            erros.append("FIM_DO_TREINO precisa ficar pelo menos 1 ano depois da DATA_INICIAL")
        if fim > datetime.now() - timedelta(days=90):
            erros.append("FIM_DO_TREINO precisa deixar pelo menos 3 meses guardados para a etapa 3")
    except (TypeError, ValueError):
        erros.append("DATA_INICIAL e FIM_DO_TREINO precisam ser ano-mês-dia, ex.: \"2025-06-30\"")
    if not cfg.PARES:
        erros.append("PARES está vazio")
    if not cfg.TIMEFRAMES_ETAPA2:
        erros.append("TIMEFRAMES_ETAPA2 está vazio: use, por exemplo, [\"4h\", \"1d\"]")
    if not cfg.BUSCA:
        erros.append("BUSCA está vazia: coloque pelo menos uma estratégia para testar")
    if cfg.MINIMO_OPERACOES < 1 or cfg.CANDIDATAS < 1 or cfg.CANDIDATAS_POR_PAR < 1:
        erros.append("MINIMO_OPERACOES, CANDIDATAS e CANDIDATAS_POR_PAR precisam ser 1 ou mais")
    for familia, grade in (cfg.BUSCA or {}).items():
        for nome, valores in grade.items():
            if not isinstance(valores, (list, tuple)) or not valores:
                erros.append(f"BUSCA[{familia!r}][{nome!r}] precisa ser uma lista com pelo menos um valor")
            elif nome == "stop_loss" and not all(0 <= v < 1 for v in valores):
                erros.append(f"stop_loss em {familia!r}: 0.08 quer dizer 8% (0 = sem stop)")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    list(mineracao.combinacoes(cfg.BUSCA))  # confere se todas as estratégias existem


def obter_velas(cfg, pasta_dados, offline, criar_corretora=None):
    """Devolve (nome da corretora, [(par, timeframe, velas), ...])."""
    conjuntos, corretora = [], None
    if offline:
        print("Modo offline: usando os dados que já estão na pasta dados/")
        for timeframe in cfg.TIMEFRAMES_ETAPA2:
            for par in cfg.PARES:
                nome, velas = dados.ler_salvo(cfg.CORRETORAS, par, timeframe, cfg.DATA_INICIAL, pasta_dados)
                if velas is None:
                    print(f"  - {par} {timeframe}: não achei dados salvos, vou pular.")
                    continue
                corretora = corretora or nome
                conjuntos.append((par, timeframe, velas))
        return corretora, conjuntos

    print("1/3  Baixando os preços (dados públicos, sem chave de API)...")
    extra = {"criar": criar_corretora} if criar_corretora else {}
    ex, pares = dados.conectar(cfg.CORRETORAS, cfg.PARES, cfg.TIMEFRAMES_ETAPA2, **extra)
    for timeframe in cfg.TIMEFRAMES_ETAPA2:
        print(f"  Velas de {timeframe}:")
        for par in pares:
            conjuntos.append((par, timeframe, dados.data_download(ex, par, timeframe, cfg.DATA_INICIAL, pasta_dados)))
    return ex.id, conjuntos


def _progresso():
    inicio = time.perf_counter()
    ultimo = [0.0]

    def avisar(feitas, total, par, timeframe):
        agora = time.perf_counter()
        if feitas == total or agora - ultimo[0] > 0.5:
            ultimo[0] = agora
            fracao = feitas / total
            restante = (agora - inicio) / fracao * (1 - fracao) if fracao else 0
            texto = (f"\r  {feitas:,} de {total:,} combinações ({fracao:.0%}) · {par} {timeframe} · "
                     f"falta cerca de {restante:,.0f} s   ").replace(",", ".")
            print(texto, end="", flush=True)
            if feitas == total:
                print()
    return avisar


def salvar_tabela(tabela, caminho):
    colunas = {
        "par": "par", "timeframe": "velas", "descricao": "estrategia", "parametros": "parametros",
        "nota": "nota", "nota_robusta": "nota_robusta", "nota_bh": "nota_buy_hold",
        "retorno": "resultado_pct", "retorno_bh": "buy_hold_pct", "queda_maxima": "queda_maxima_pct",
        "operacoes": "operacoes", "acerto": "acerto_pct", "fator_lucro": "fator_lucro", "taxas": "taxas_usdt",
        "poucas_operacoes": "poucas_operacoes", "pico_isolado": "pico_isolado",
    }
    saida = tabela[list(colunas)].rename(columns=colunas).copy()
    for col in ("resultado_pct", "buy_hold_pct", "queda_maxima_pct", "acerto_pct"):
        saida[col] = (saida[col] * 100).round(2)
    for col in ("nota", "nota_robusta", "nota_buy_hold", "fator_lucro", "taxas_usdt"):
        saida[col] = saida[col].round(4)
    saida.sort_values(["par", "velas", "nota"], ascending=[True, True, False]).to_csv(caminho, index=False)


def imprimir_candidatas(candidatas):
    print("\nCandidatas para a etapa 3 (as melhores pela nota robusta):")
    if candidatas.empty:
        print("  Nenhuma combinação teve nota robusta positiva no treino.")
        return
    print(f"  {'Par':<11}{'Velas':<6}{'Estratégia':<46}{'Nota rob.':>10}{'Treino':>10}{'B&H':>10}")
    for _, r in candidatas.iterrows():
        print(f"  {r['par']:<11}{r['timeframe']:<6}{r['descricao'][:45]:<46}{num(r['nota_robusta'], 2, menos='-'):>10}"
              f"{pct(r['retorno'], menos='-'):>10}{pct(r['retorno_bh'], menos='-'):>10}")


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None):
    pasta_base = Path(pasta_base)
    validar(cfg)
    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 2: minerar estratégias")
    print(f" (só o período de treino, até {data_br(_ms(cfg.FIM_DO_TREINO))}; o resto fica guardado)")
    print("=" * 64)

    corretora, conjuntos = obter_velas(cfg, pasta_base / "dados", offline, criar_corretora)
    treinos = []
    for par, timeframe, velas in conjuntos:
        treino = mineracao.periodo_de_treino(velas, cfg.FIM_DO_TREINO)
        if len(treino) < MINIMO_DE_VELAS:
            print(f"  - {par} {timeframe}: só {len(treino)} velas no treino, pouco para testar. Pulando.")
            continue
        treinos.append((par, timeframe, treino))
    if not treinos:
        raise SystemExit("Não tenho dados de treino suficientes para minerar.")

    n_combinacoes = sum(1 for _ in mineracao.combinacoes(cfg.BUSCA))
    print(f"\n2/3  Testando {n_combinacoes} combinações em {len(treinos)} conjuntos (par × vela)...")
    tabela = mineracao.minerar(treinos, cfg.BUSCA, cfg.CAPITAL_INICIAL, cfg.TAXA, cfg.SLIPPAGE,
                               cfg.MINIMO_OPERACOES, avisar=_progresso())
    tabela = mineracao.nota_robusta(tabela, cfg.BUSCA)
    candidatas = mineracao.escolher_candidatas(tabela, cfg.CANDIDATAS, cfg.CANDIDATAS_POR_PAR)
    resumo = mineracao.resumo_por_conjunto(tabela)

    print("3/3  Salvando os resultados e montando o relatório...")
    pasta_res = pasta_base / "resultados"
    pasta_res.mkdir(parents=True, exist_ok=True)
    salvar_tabela(tabela, pasta_res / "mineracao_etapa2.csv")
    inicio_treino, fim_treino = int(tabela["inicio"].min()), int(tabela["fim"].max())
    meta = {
        "corretora": corretora,
        "data_inicial": cfg.DATA_INICIAL,
        "fim_do_treino": cfg.FIM_DO_TREINO,
        "capital_inicial": cfg.CAPITAL_INICIAL,
        "taxa": cfg.TAXA,
        "slippage": cfg.SLIPPAGE,
        "combinacoes_testadas": int(len(tabela)),
        "gerado_em": datetime.now().isoformat(timespec="seconds"),
    }
    arquivo_candidatas = mineracao.salvar_candidatas(candidatas, pasta_res / "candidatas_etapa2.json", meta)

    familias = ", ".join(DESCRICOES.get(f, f).lower() for f in cfg.BUSCA)
    info = {
        "titulo": f"Mineração: {len(tabela):,} combinações testadas".replace(",", "."),
        "arquivo_candidatas": "resultados/" + arquivo_candidatas.name,
        "resumo_config": [
            ("Corretora", corretora),
            ("Treino", relatorio.periodo_texto(inicio_treino, fim_treino)),
            ("Guardado para a etapa 3", f"depois de {data_br(_ms(cfg.FIM_DO_TREINO))}"),
            ("Velas", ", ".join(cfg.TIMEFRAMES_ETAPA2)),
            ("Estratégias", familias),
            ("Custos por ordem", f"taxa {pct(cfg.TAXA, 2, sinal=False)} + slippage {pct(cfg.SLIPPAGE, 2, sinal=False)}"),
            ("Capital por teste", f"{moeda(cfg.CAPITAL_INICIAL, 0)} USDT"),
            ("Mínimo de operações", str(cfg.MINIMO_OPERACOES)),
        ],
        "rodape": (f"Gerado em {datetime.now().strftime('%d/%m/%Y às %H:%M')} · dados públicos da {corretora} · "
                   "horários em UTC · resultado passado não garante resultado futuro"),
    }
    caminho = relatorio.gerar_relatorio(tabela, resumo, candidatas, info, cfg.BUSCA,
                                        pasta_res / "relatorio_etapa2.html")

    validas = tabela[~tabela["poucas_operacoes"]]
    print(f"\n  {len(tabela):,} combinações testadas; {int(tabela['poucas_operacoes'].sum()):,} descartadas por poucas"
          f" operações; {int(resumo['acima_do_bh'].sum()):,} de {len(validas):,} com nota acima do buy & hold."
          .replace(",", "."))
    imprimir_candidatas(candidatas)
    print(f"\nRelatório: {caminho}")
    print(f"Todas as combinações (abre no Excel): {pasta_res / 'mineracao_etapa2.csv'}")
    if abrir:
        print("Abrindo o relatório no navegador...")
        webbrowser.open(caminho.resolve().as_uri())
    return tabela, candidatas, caminho


def _ms(dia):
    """'2025-06-30' -> milissegundos da meia-noite desse dia (UTC)."""
    return int((datetime.strptime(dia, "%Y-%m-%d") - datetime(1970, 1, 1)).total_seconds() * 1000)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 2: testa milhares de combinações no período de treino.")
    parser.add_argument("--offline", action="store_true", help="não baixa nada; usa os dados já salvos na pasta dados/")
    parser.add_argument("--nao-abrir", action="store_true", help="não abre o relatório no navegador no final")
    args = parser.parse_args(argv)
    import config

    try:
        executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir)
    except KeyboardInterrupt:
        print("\nInterrompido. Pode rodar de novo quando quiser: os dados já baixados ficam salvos.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
