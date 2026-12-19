"""
ETAPA 4 — montar a carteira (sem dinheiro de verdade)

Pega as sobreviventes da etapa 3, junta as que são a mesma ideia, testa cada ideia em todas as
moedas do config.py (com os mesmos números, sem reajustar nada) e simula uma carteira que divide
o dinheiro igual entre elas. Compara com deixar tudo na melhor sobrevivente e com só segurar as
mesmas moedas. Tudo no período guardado.

Como rodar:
    python etapa4.py              atualiza os dados e monta a carteira
    python etapa4.py --offline    usa só os dados já baixados (sem internet)
    python etapa4.py --nao-abrir  não abre o relatório no navegador no final
"""

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

import etapa3  # noqa: E402
from robo import carteira, funil, navegador  # noqa: E402
from robo import relatorio_etapa4 as relatorio  # noqa: E402
from robo.formato import data_br, moeda, num, pct  # noqa: E402

ARQUIVO_SOBREVIVENTES = Path("resultados") / "sobreviventes_etapa3.json"


def validar(cfg):
    erros = []
    limite = getattr(cfg, "CORRELACAO_MESMA_IDEIA", 0.70)
    if isinstance(limite, bool) or not isinstance(limite, (int, float)) or not 0 < limite <= 1:
        erros.append("CORRELACAO_MESMA_IDEIA precisa ficar entre 0 e 1 (0.70 = correlação de 0,70 ou mais; 1 = sempre juntas)")
    pares = getattr(cfg, "PARES_DA_CARTEIRA", None) or getattr(cfg, "PARES", None)
    if not isinstance(pares, (list, tuple)) or not pares or not all(isinstance(p, str) and "/" in p for p in pares):
        erros.append('PARES_DA_CARTEIRA precisa ser uma lista de pares, ex.: ["BTC/USDT", "ETH/USDT"]')
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    return float(limite), list(dict.fromkeys(pares))


def imprimir_ideias(ideias):
    for k, ideia in enumerate(ideias, 1):
        s = ideia["lider"]["sobrevivente"]
        print(f"    Ideia {k}: {s['par']} {s['timeframe']} · {s['descricao']}")
        for item, corr in ideia["juntas"]:
            j = item["sobrevivente"]
            print(f"             junto com {j['par']} · {j['descricao']} (correlação {num(corr, 2, menos='-')})")


def imprimir_resumo(ideias, por_ideia, cart, so, nome_so):
    for k, (ideia, resultados) in enumerate(zip(ideias, por_ideia), 1):
        titulo = f"A ideia {k}" if len(ideias) > 1 else "A ideia"
        print(f"\n{titulo} em cada moeda (período guardado, mesmos números em todas):")
        print(f"  {'Par':<11}{'Treino':>10}{'Guardado':>10}{'B&H':>9}{'Queda':>9}{'Acaso':>7}  Funil da etapa 3")
        for r in resultados:
            m, t = r["m"], r["candidata"].get("treino") or {}
            funil_txt = "passaria" if r["sobreviveu"] else "reprovada: " + ", ".join(funil.motivos(r))
            aqui = "  (escolhida aqui)" if r["propria"] else ""
            print(f"  {r['par']:<11}{pct(t.get('retorno'), menos='-'):>10}{pct(m['retorno'], menos='-'):>10}"
                  f"{pct(m['retorno_bh'], menos='-'):>9}{pct(m['queda_maxima'], menos='-'):>9}"
                  f"{pct(r['acaso'], 0, sinal=False):>7}  {funil_txt}{aqui}")
    c, bh = cart["resumo"], cart["resumo_bh"]
    print(f"\nCarteira: {cart['fatias']} fatias de {moeda(cart['capital_por_fatia'], 0)} USDT "
          "(cada ideia em cada moeda, sem rebalancear)")
    linhas = [("Carteira", c), (nome_so, so), ("Buy & hold das mesmas moedas", bh)]
    largura = max(len(nome) for nome, _ in linhas) + 2
    print(f"  {'':<{largura}}{'Resultado':>10}{'Queda máx.':>12}{'Nota':>8}")
    for nome, r in linhas:
        print(f"  {nome:<{largura}}{pct(r['retorno'], menos='-'):>10}{pct(r['queda_maxima'], menos='-'):>12}"
              f"{num(r['nota'], 2, menos='-'):>8}")


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None):
    pasta_base = Path(pasta_base)
    limite, pares = validar(cfg)
    arquivo = pasta_base / ARQUIVO_SOBREVIVENTES
    if not arquivo.exists():
        # a etapa 4 depende das sobreviventes da etapa 3: se ainda não existem, roda a etapa 3 antes
        print("Ainda não tenho as sobreviventes da etapa 3 nesta pasta. Vou rodar a etapa 3 primeiro...\n")
        etapa3.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora)
        print()
    meta, sobreviventes = carteira.carregar_sobreviventes(arquivo)
    if not sobreviventes:
        raise SystemExit("A etapa 3 não deixou nenhuma sobrevivente, então não há carteira para montar.\n"
                         "Isso também é um resultado: nenhuma estratégia passou no teste com dados que ela nunca viu.")
    inicio = funil.inicio_do_guardado(meta["fim_do_treino"])
    capital, taxa, slippage = meta["capital_inicial"], meta["taxa"], meta["slippage"]
    regras = meta.get("funil") or etapa3.validar(cfg)
    robos = meta.get("robos_aleatorios") or cfg.ROBOS_ALEATORIOS

    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 4: montar a carteira")
    print(f" (tudo no período guardado, a partir de {inicio.strftime('%d/%m/%Y')})")
    print("=" * 64)

    timeframes = list(dict.fromkeys(s["timeframe"] for s in sobreviventes))
    todos_os_pares = list(dict.fromkeys([s["par"] for s in sobreviventes] + pares))
    pedidos = [(p, t) for t in timeframes for p in todos_os_pares]
    velas = etapa3.obter_velas(cfg, meta, pedidos, pasta_base / "dados", offline, criar_corretora,
                               titulo="1/4  Atualizando os preços até hoje (dados públicos, sem chave de API)...")

    print("\n2/4  Juntando as sobreviventes que são a mesma ideia...")
    itens = []
    for s in sobreviventes:
        v = velas.get((s["par"], s["timeframe"]))
        if v is None:
            print(f"  - {s['par']} {s['timeframe']}: sem dados, pulando.")
            continue
        try:
            _, _, _, res, m = funil.testar_no_guardado(v, s, inicio, capital, taxa, slippage)
        except ValueError as erro:
            print(f"  - {s['par']} {s['timeframe']}: {erro}, pulando.")
            continue
        itens.append({"sobrevivente": s, "res": res, "m": m,
                      "diario": carteira.retornos_diarios(res.timestamps, res.patrimonio)})
    if not itens:
        raise SystemExit("Faltam os dados do período guardado das sobreviventes. Rode sem --offline para baixar.")
    ideias = carteira.juntar_em_ideias(itens, limite)
    print(f"  {len(itens)} {'sobrevivente' if len(itens) == 1 else 'sobreviventes'} → "
          f"{len(ideias)} {'ideia' if len(ideias) == 1 else 'ideias'}")
    imprimir_ideias(ideias)

    print(f"\n3/4  Testando cada ideia em {len(pares)} moedas, com os mesmos números "
          f"({robos} robôs aleatórios por moeda)...")
    por_ideia = []
    for ideia in ideias:
        resultados, pulados = carteira.testar_em_cada_moeda(
            ideia["lider"]["sobrevivente"], velas, pares, inicio, meta["fim_do_treino"],
            capital, taxa, slippage, regras, robos)
        for par, motivo in pulados:
            print(f"  - {par}: {motivo}, pulando.")
        por_ideia.append(resultados)
    vazias = [k for k, rs in enumerate(por_ideia) if not rs]
    if vazias:
        # uma ideia sem nenhuma moeda testável não entra na carteira
        ideias = [i for k, i in enumerate(ideias) if k not in vazias]
        por_ideia = [rs for rs in por_ideia if rs]
    if not ideias:
        raise SystemExit("Nenhuma moeda tinha dados do período guardado. Rode sem --offline para baixar.")
    fatias = [r for rs in por_ideia for r in rs]

    print("4/4  Montando a carteira e o relatório...")
    cart = carteira.montar_carteira(fatias, capital)
    melhor = ideias[0]["lider"]
    res_so = melhor["res"]
    so = carteira.resumir(res_so.timestamps, res_so.patrimonio, capital, res_so.patrimonio * res_so.posicionado)
    nome_so = f"Tudo na melhor sobrevivente ({melhor['sobrevivente']['par']})"
    so_na_linha = carteira.no_mesmo_tempo(res_so.timestamps, res_so.patrimonio, cart["timestamps"], capital)
    matriz, media = carteira.matriz_de_correlacao(fatias, "patrimonio")
    _, media_bh = carteira.matriz_de_correlacao(fatias, "buy_hold")
    obs = carteira.observacoes(cart, so, por_ideia, ideias, media)

    pasta_res = pasta_base / "resultados"
    fim = int(cart["timestamps"][-1])
    meta_saida = {**meta, "fim_do_guardado": datetime.fromtimestamp(fim / 1000, tz=timezone.utc).strftime("%Y-%m-%d"),
                  "correlacao_mesma_ideia": limite, "pares_da_carteira": pares,
                  "gerado_em": datetime.now().isoformat(timespec="seconds")}
    arquivo_carteira = carteira.salvar_carteira(pasta_res / "carteira_etapa4.json", meta_saida, ideias, por_ideia, cart, so)

    c = cart["resumo"]
    n_moedas = len(dict.fromkeys(r["par"] for r in fatias))
    plural_ideia = "ideia" if len(ideias) == 1 else "ideias"
    info = {
        "titulo": f"Carteira: {pct(c['retorno'])} no período guardado",
        "subtitulo": (f"{len(ideias)} {plural_ideia} em {n_moedas} moedas = {cart['fatias']} fatias de "
                      f"{moeda(cart['capital_por_fatia'], 0)} USDT, com os mesmos números em todas. "
                      f"Tudo na melhor sobrevivente: {pct(so['retorno'])}. "
                      f"Só segurar as mesmas moedas: {pct(cart['resumo_bh']['retorno'])}."),
        "aviso": ("A etapa 3 usou este mesmo período para escolher as sobreviventes, então ele já não é uma prova "
                  f"surpresa para a {melhor['sobrevivente']['par']}: o resultado dela aqui é otimista. Nas outras moedas, "
                  "a regra ainda está sendo testada pela primeira vez. A prova de verdade é a etapa 5: paper trading, "
                  "com dados que ainda nem existem e dinheiro de mentira."),
        "nome_sozinha": nome_so,
        "sozinha_na_linha": so_na_linha,
        "limite": limite,
        "resumo_config": [
            ("Período guardado", f"{data_br(int(cart['timestamps'][0]))} a {data_br(fim)}"),
            ("Corretora", meta["corretora"]),
            ("Custos por ordem", f"taxa {pct(taxa, 2, sinal=False)} + slippage {pct(slippage, 2, sinal=False)}"),
            ("Carteira", f"{moeda(capital, 0)} USDT em {cart['fatias']} fatias iguais"),
            ("Mesma ideia", f"correlação de {num(limite, 2)} ou mais"),
            ("Robôs aleatórios", f"{robos} por moeda"),
        ],
        "rodape": (f"Gerado em {datetime.now().strftime('%d/%m/%Y às %H:%M')} · dados públicos da {meta['corretora']} · "
                   "horários em UTC · resultado passado não garante resultado futuro"),
    }
    caminho = relatorio.gerar_relatorio(info, ideias, por_ideia, cart, so, obs, (matriz, media, media_bh), regras,
                                        pasta_res / "relatorio_etapa4.html")

    imprimir_resumo(ideias, por_ideia, cart, so, nome_so)
    print(f"\nRelatório: {caminho}")
    print(f"Carteira (para a etapa 5): {arquivo_carteira}")
    if abrir:
        navegador.abrir(caminho)
    return {"ideias": ideias, "por_ideia": por_ideia, "carteira": cart, "so_a_melhor": so, "caminho": caminho,
            "correlacao": (matriz, media, media_bh), "observacoes": obs}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 4: monta a carteira com as sobreviventes da etapa 3.")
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
