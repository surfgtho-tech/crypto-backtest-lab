"""
ETAPA 3 — re-testar as candidatas no período guardado (sem dinheiro de verdade)

Pega as candidatas que a etapa 2 escolheu e testa cada uma SÓ nos dados depois do fim do
treino, que nenhuma delas viu. Compara com o buy & hold e com robôs aleatórios, e passa
todas pelo funil de critérios do config.py. As que sobrevivem vão para a etapa 4.

Como rodar:
    python etapa3.py              atualiza os dados e re-testa
    python etapa3.py --offline    usa só os dados já baixados (sem internet)
    python etapa3.py --nao-abrir  não abre o relatório no navegador no final
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

from robo import dados, funil, navegador  # noqa: E402
from robo import relatorio_etapa3 as relatorio  # noqa: E402
from robo.formato import data_br, moeda, pct  # noqa: E402

ARQUIVO_CANDIDATAS = Path("resultados") / "candidatas_etapa2.json"


def validar(cfg):
    regras = getattr(cfg, "FUNIL", None)
    erros = []
    if not isinstance(regras, dict) or not regras:
        erros.append("FUNIL está faltando ou vazio")
    else:
        desconhecidas = [k for k in regras if k not in dict(funil.CRITERIOS)]
        if desconhecidas:
            erros.append(f"FUNIL tem critérios que não existem: {', '.join(desconhecidas)}")
        if regras.get("queda_maxima") and not 0 < regras["queda_maxima"] < 1:
            erros.append("queda_maxima do FUNIL: 0.35 quer dizer 35%")
        if regras.get("melhor_que_acaso") and not 0 < regras["melhor_que_acaso"] < 1:
            erros.append("melhor_que_acaso do FUNIL: 0.80 quer dizer ganhar de 80% dos robôs aleatórios")
    if getattr(cfg, "ROBOS_ALEATORIOS", 0) < 1:
        erros.append("ROBOS_ALEATORIOS precisa ser 1 ou mais (o padrão é 300)")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    return regras


def obter_velas(cfg, meta, pedidos, pasta_dados, offline, criar_corretora=None,
                titulo="1/3  Atualizando os preços até hoje (dados públicos, sem chave de API)..."):
    """Devolve {pedido: velas} com o histórico todo, atualizado até hoje.

    Cada pedido é (par, timeframe), que começa na data inicial da etapa 2, ou
    (par, timeframe, data_inicial), para começar em outra data.
    """
    # primeiro a mesma corretora da etapa 2, para os preços baterem
    corretoras = [meta["corretora"]] + [c for c in cfg.CORRETORAS if c != meta["corretora"]]
    velas = {}
    if offline:
        print("Modo offline: usando os dados que já estão na pasta dados/")
        for pedido in pedidos:
            par, timeframe = pedido[0], pedido[1]
            desde = pedido[2] if len(pedido) > 2 else meta["data_inicial"]
            _, v = dados.ler_salvo(corretoras, par, timeframe, desde, pasta_dados)
            if v is None:
                print(f"  - {par} {timeframe}: não achei dados salvos, vou pular.")
                continue
            velas[pedido] = v
        return velas

    print(titulo)
    pares = list(dict.fromkeys(p[0] for p in pedidos))
    timeframes = list(dict.fromkeys(p[1] for p in pedidos))
    extra = {"criar": criar_corretora} if criar_corretora else {}
    ex, disponiveis = dados.conectar(corretoras, pares, timeframes, **extra)
    if ex.id != meta["corretora"]:
        print(f"  Aviso: a etapa 2 usou a {meta['corretora']}; agora vou usar a {ex.id}.")
    for pedido in pedidos:
        par, timeframe = pedido[0], pedido[1]
        desde = pedido[2] if len(pedido) > 2 else meta["data_inicial"]
        if par in disponiveis:
            velas[pedido] = dados.data_download(ex, par, timeframe, desde, pasta_dados)
    return velas


def imprimir_resumo(resultados):
    print("\nResultado no período guardado (dados que nenhuma candidata viu):")
    print(f"  {'Nº':<4}{'Par':<11}{'Velas':<6}{'Estratégia':<44}{'Guardado':>10}{'B&H':>9}{'Acaso':>7}  Veredito")
    for k, r in enumerate(resultados, 1):
        c, m = r["candidata"], r["m"]
        veredito = "SOBREVIVEU" if r["sobreviveu"] else "reprovada: " + ", ".join(funil.motivos(r))
        print(f"  {k:<4}{c['par']:<11}{c['timeframe']:<6}{c['descricao'][:43]:<44}{pct(m['retorno'], menos='-'):>10}"
              f"{pct(m['retorno_bh'], menos='-'):>9}{pct(r['acaso'], 0, sinal=False):>7}  {veredito}")


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None):
    pasta_base = Path(pasta_base)
    regras = validar(cfg)
    arquivo = pasta_base / ARQUIVO_CANDIDATAS
    if not arquivo.exists():
        # a etapa 3 depende das candidatas da etapa 2: se ainda não existem, roda a etapa 2 antes
        print("Ainda não tenho as candidatas da etapa 2 nesta pasta. Vou rodar a etapa 2 primeiro...\n")
        import etapa2

        etapa2.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora)
        print()
    meta, candidatas = funil.carregar_candidatas(arquivo)
    if not candidatas:
        raise SystemExit("A etapa 2 não deixou nenhuma candidata: não há o que re-testar.")
    if getattr(cfg, "FIM_DO_TREINO", meta["fim_do_treino"]) != meta["fim_do_treino"]:
        print(f"  Aviso: o config.py diz FIM_DO_TREINO = {cfg.FIM_DO_TREINO}, mas as candidatas foram escolhidas "
              f"com {meta['fim_do_treino']}. Vou usar {meta['fim_do_treino']}, senão o teste não vale.")
    inicio = funil.inicio_do_guardado(meta["fim_do_treino"])
    capital, taxa, slippage = meta["capital_inicial"], meta["taxa"], meta["slippage"]

    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 3: re-testar no período guardado")
    print(f" (só os dados a partir de {inicio.strftime('%d/%m/%Y')}, que nenhuma candidata viu)")
    print("=" * 64)

    pedidos = list(dict.fromkeys((c["par"], c["timeframe"]) for c in candidatas))
    velas = obter_velas(cfg, meta, pedidos, pasta_base / "dados", offline, criar_corretora)

    print(f"\n2/3  Re-testando {len(candidatas)} candidatas e comparando com {cfg.ROBOS_ALEATORIOS} robôs aleatórios cada...")
    resultados = []
    for c in candidatas:
        v = velas.get((c["par"], c["timeframe"]))
        if v is None:
            print(f"  - {c['par']} {c['timeframe']}: sem dados, pulando.")
            continue
        try:
            resultados.append(funil.retestar(c, v, inicio, capital, taxa, slippage, regras, cfg.ROBOS_ALEATORIOS))
        except ValueError as erro:
            print(f"  - {c['par']} {c['timeframe']}: {erro}, pulando.")
    if not resultados:
        raise SystemExit("Nenhuma candidata pôde ser re-testada (faltam dados do período guardado).")
    etapas = funil.contagem_do_funil(resultados)

    print("3/3  Montando o relatório...")
    pasta_res = pasta_base / "resultados"
    fim = max(int(r["res"].timestamps[-1]) for r in resultados)
    sobreviventes = sum(r["sobreviveu"] for r in resultados)
    meta_saida = {**meta, "inicio_do_guardado": inicio.strftime("%Y-%m-%d"),
                  "fim_do_guardado": datetime.fromtimestamp(fim / 1000, tz=timezone.utc).strftime("%Y-%m-%d"),
                  "funil": regras, "robos_aleatorios": cfg.ROBOS_ALEATORIOS,
                  "gerado_em": datetime.now().isoformat(timespec="seconds")}
    funil.salvar_sobreviventes(resultados, pasta_res / "sobreviventes_etapa3.json", meta_saida)
    criterios = []
    if regras.get("queda_maxima"):
        criterios.append(f"queda até {pct(regras['queda_maxima'], 0, sinal=False)}")
    if regras.get("minimo_operacoes"):
        criterios.append(f"{regras['minimo_operacoes']}+ operações")
    if regras.get("melhor_que_acaso"):
        criterios.append(f"ganhar de {pct(regras['melhor_que_acaso'], 0, sinal=False)} dos robôs aleatórios")
    info = {
        "titulo": f"Funil: {sobreviventes} de {len(resultados)} candidatas sobreviveram",
        "subtitulo": (f"Testadas só nos dados a partir de {inicio.strftime('%d/%m/%Y')}, que nenhuma delas viu na etapa 2. "
                      "Cada uma começou zerada e foi comparada com o buy & hold e com robôs aleatórios."),
        "resumo_config": [
            ("Período guardado", relatorio.periodo_texto(int(inicio.value // 1_000_000), fim)),
            ("Treino (etapa 2)", f"{data_br(_ms(meta['data_inicial']))} a {data_br(_ms(meta['fim_do_treino']))}"),
            ("Corretora", meta["corretora"]),
            ("Custos por ordem", f"taxa {pct(taxa, 2, sinal=False)} + slippage {pct(slippage, 2, sinal=False)}"),
            ("Capital por teste", f"{moeda(capital, 0)} USDT"),
            ("Robôs aleatórios", f"{cfg.ROBOS_ALEATORIOS} por candidata"),
            ("Critérios", ", ".join(["lucrar", "ganhar do buy & hold"] + criterios)),
        ],
        "rodape": (f"Gerado em {datetime.now().strftime('%d/%m/%Y às %H:%M')} · dados públicos da {meta['corretora']} · "
                   "horários em UTC · resultado passado não garante resultado futuro"),
    }
    caminho = relatorio.gerar_relatorio(resultados, etapas, info, regras, pasta_res / "relatorio_etapa3.html")

    imprimir_resumo(resultados)
    print("\n  Funil: " + " → ".join(f"{n}" for _, n in etapas) + f"  ({sobreviventes} sobreviveram)")
    print(f"\nRelatório: {caminho}")
    print(f"Sobreviventes (para a etapa 4): {pasta_res / 'sobreviventes_etapa3.json'}")
    if abrir:
        navegador.abrir(caminho)
    return resultados, etapas, caminho


def _ms(dia):
    """'2025-06-30' -> milissegundos da meia-noite desse dia (UTC)."""
    return int((datetime.strptime(dia, "%Y-%m-%d") - datetime(1970, 1, 1)).total_seconds() * 1000)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 3: re-testa as candidatas no período guardado.")
    parser.add_argument("--offline", action="store_true", help="não baixa nada; usa os dados já salvos na pasta dados/")
    parser.add_argument("--nao-abrir", action="store_true", help="não abre o relatório no navegador no final")
    args = parser.parse_args(argv)
    import config

    try:
        executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir)
    except KeyboardInterrupt:
        print("\nInterrompido. Pode rodar de novo quando quiser.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
