"""
ETAPA 4b — filtros de sentimento e macro (sem dinheiro de verdade)

Testa 4 freios na carteira da etapa 4. Cada um pode cancelar uma compra, nunca criar uma:
  1. não compra com ganância extrema (índice de Medo e Ganância alto)
  2. não compra com medo extremo (índice de Medo e Ganância baixo)
  3. só compra com o bitcoin em alta (acima da média de 200 dias)
  4. só compra com a Nasdaq em alta (acima da média de 200 pregões)
Um filtro passa se melhorar a carteira no treino E no período guardado, e ainda ganhar dos filtros
de mentira (o mesmo filtro deslocado no tempo). O que passar, a etapa 5 usa ao vivo.

Como rodar:
    python etapa4b.py              atualiza os dados e testa os filtros
    python etapa4b.py --offline    usa só os dados já baixados (sem internet)
    python etapa4b.py --nao-abrir  não abre o relatório no navegador no final
"""

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

import etapa3  # noqa: E402
import etapa4  # noqa: E402
from robo import carteira, contexto, filtros, funil, navegador  # noqa: E402
from robo import relatorio_etapa4b as relatorio  # noqa: E402
from robo.formato import data_br, moeda, num, pct  # noqa: E402

ARQUIVO_CARTEIRA = Path("resultados") / "carteira_etapa4.json"


def _numero(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _inteiro(x):
    return isinstance(x, int) and not isinstance(x, bool)


def validar(cfg):
    g = getattr(cfg, "GANANCIA_EXTREMA", 75)
    m = getattr(cfg, "MEDO_EXTREMO", 25)
    d = getattr(cfg, "MEDIA_DA_TENDENCIA", 200)
    q = getattr(cfg, "FILTROS_DE_MENTIRA", 200)
    lim = getattr(cfg, "FILTRO_MELHOR_QUE_ACASO", 0.80)
    erros = []
    if not (_numero(g) and 0 < g < 100):
        erros.append("GANANCIA_EXTREMA precisa ficar entre 0 e 100 (ex.: 75)")
    if not (_numero(m) and 0 < m < 100):
        erros.append("MEDO_EXTREMO precisa ficar entre 0 e 100 (ex.: 25)")
    if _numero(g) and _numero(m) and m >= g:
        erros.append("MEDO_EXTREMO precisa ser menor que GANANCIA_EXTREMA")
    if not (_inteiro(d) and 10 <= d <= 400):
        erros.append("MEDIA_DA_TENDENCIA precisa ser um número inteiro de dias, entre 10 e 400 (ex.: 200)")
    if not (_inteiro(q) and 20 <= q <= 2000):
        erros.append("FILTROS_DE_MENTIRA precisa ser um número inteiro entre 20 e 2000 (ex.: 200)")
    if not (_numero(lim) and 0 < lim < 1):
        erros.append("FILTRO_MELHOR_QUE_ACASO precisa ficar entre 0 e 1 (0.80 = ganhar de 80%)")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    return int(q), float(lim)


def _quando(df):
    dias = f"{len(df):,}".replace(",", ".")
    return f"{dias} dias, até {df['data'].iloc[-1].strftime('%d/%m/%Y')}"


def imprimir_resumo(base, testados, escolhido):
    print("\nFiltros na carteira (nota = resultado por ano ÷ queda máxima):")
    print(f"  {'Filtro':<34}{'Bloqueia':>9}  {'Nota no treino':<16}{'Nota no guardado':<18}{'Acaso':>6}  Veredito")
    print(f"  {'Sem filtro':<34}{'—':>9}  {num(base['treino']['resumo']['nota'], 2, menos='-'):<16}"
          f"{num(base['guardado']['resumo']['nota'], 2, menos='-'):<18}{'—':>6}")
    for t in testados:
        nt = f"{num(base['treino']['resumo']['nota'], 2, menos='-')} → {num(t['treino']['resumo']['nota'], 2, menos='-')}"
        ng = (f"{num(base['guardado']['resumo']['nota'], 2, menos='-')} → "
              f"{num(t['guardado']['resumo']['nota'], 2, menos='-')}")
        veredito = "passou" if t["passou"] else "reprovado: " + ", ".join(filtros.motivos(t))
        print(f"  {t['filtro']['nome']:<34}{pct(t['dias_bloqueados'], 0, sinal=False):>9}  {nt:<16}{ng:<18}"
              f"{pct(t['acaso'], 0, sinal=False):>6}  {veredito}")
    if escolhido:
        print(f"\nFiltro escolhido para a etapa 5: {escolhido['filtro']['nome']}")
    else:
        print("\nNenhum filtro passou: a etapa 5 vai rodar sem filtro.")


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None, baixar=None):
    pasta_base = Path(pasta_base)
    quantos, limite = validar(cfg)
    arquivo = pasta_base / ARQUIVO_CARTEIRA
    if not arquivo.exists():
        # a etapa 4b testa os filtros na carteira da etapa 4: se ainda não existe, roda a etapa 4 antes
        print("Ainda não tenho a carteira da etapa 4 nesta pasta. Vou rodar a etapa 4 primeiro...\n")
        etapa4.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora)
        print()
    salvo = json.loads(arquivo.read_text(encoding="utf-8"))
    meta, fatias_json = salvo["meta"], salvo["fatias"]
    if not fatias_json:
        raise SystemExit("A carteira da etapa 4 está vazia: não há onde testar os filtros.")
    inicio = funil.inicio_do_guardado(meta["fim_do_treino"])
    capital, taxa, slippage = meta["capital_inicial"], meta["taxa"], meta["slippage"]
    pasta_dados = pasta_base / "dados"
    ano = int(str(meta["data_inicial"])[:4])

    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 4b: filtros de sentimento e macro")
    print(f" (testados na carteira da etapa 4, no treino e no período guardado, a partir de {inicio.strftime('%d/%m/%Y')})")
    print("=" * 64)

    # o bitcoin diário começa um ano antes, para a média de 200 dias já valer no começo do treino
    pedido_btc = ("BTC/USDT", "1d", f"{ano - 1}-01-01")
    pedidos = list(dict.fromkeys((f["par"], f["timeframe"]) for f in fatias_json)) + [pedido_btc]
    velas = etapa3.obter_velas(cfg, meta, pedidos, pasta_dados, offline, criar_corretora,
                               titulo="1/4  Atualizando os preços até hoje (dados públicos, sem chave de API)...")

    print("\n2/4  " + ("Lendo o sentimento e a Nasdaq já salvos..." if offline
                       else "Baixando o sentimento (Medo e Ganância) e a Nasdaq (dados públicos, sem chave)..."))
    series = {}
    for nome, desde in (("medo_ganancia", None), ("nasdaq", f"{ano - 2}-01-01")):
        df, como = contexto.obter(nome, pasta_dados, offline, baixar, desde=desde)
        print(f"  {contexto.FONTES[nome][2]}: {como}" + (f" ({_quando(df)})" if df is not None else ""))
        if df is not None:
            series[nome] = df
    if pedido_btc in velas:
        series["btc"] = contexto.diario_das_velas(velas[pedido_btc])
        print(f"  Bitcoin diário: {_quando(series['btc'])}")
    else:
        print("  Bitcoin diário: sem dados")

    fatias = []
    for fj in fatias_json:
        v = velas.get((fj["par"], fj["timeframe"]))
        if v is None:
            print(f"  - {fj['par']} {fj['timeframe']}: sem dados, fica de fora.")
            continue
        try:
            fatias.append(filtros.preparar_fatia(v, fj, inicio, meta["fim_do_treino"]))
        except ValueError as erro:
            print(f"  - {fj['par']} {fj['timeframe']}: {erro}, fica de fora.")
    if not fatias:
        raise SystemExit("Faltam os dados das moedas da carteira. Rode sem --offline para baixar.")

    definicoes = filtros.definicoes(cfg)
    print(f"\n3/4  Testando {len(definicoes)} filtros na carteira ({len(fatias)} fatias), "
          f"com {quantos} filtros de mentira cada...")
    sem_filtro = {periodo: [filtros.rodar(f, periodo, capital, taxa, slippage) for f in fatias]
                  for periodo in ("treino", "guardado")}
    base = {periodo: carteira.montar_carteira(r, capital) for periodo, r in sem_filtro.items()}
    base["por_fatia"] = sem_filtro
    inicio_ms = int(contexto.em_ms([inicio])[0])
    fim_ms = int(base["guardado"]["timestamps"][-1])
    testados = []
    for filtro in definicoes:
        serie = series.get(filtro["serie"])
        if serie is None:
            print(f"  - {filtro['nome']}: sem os dados que ele usa, fica de fora.")
            continue
        permissao = filtros.permissao_diaria(filtro, serie)
        testados.append(filtros.testar_filtro(filtro, permissao, fatias, capital, taxa, slippage, base,
                                              inicio_ms, fim_ms, quantos, limite))
    if not testados:
        raise SystemExit("Nenhum filtro tinha dados para ser testado. Rode sem --offline para baixar.")
    escolhido = filtros.escolher(testados)

    print("4/4  Montando o relatório...")
    pasta_res = pasta_base / "resultados"
    meta_saida = {**meta, "gerado_em": datetime.now().isoformat(timespec="seconds"),
                  "filtros_de_mentira": quantos, "filtro_melhor_que_acaso": limite}
    arquivo_json = filtros.salvar(pasta_res / "filtros_etapa4b.json", meta_saida, base, testados, escolhido,
                                  [f["cand"] for f in fatias])
    n_passou, n = sum(t["passou"] for t in testados), len(testados)
    if n_passou == 0:
        titulo = f"Filtros de sentimento e macro: nenhum dos {n} passou"
    elif n_passou == 1:
        titulo = f"Filtros de sentimento e macro: 1 de {n} passou"
    else:
        titulo = f"Filtros de sentimento e macro: {n_passou} de {n} passaram"
    info = {
        "titulo": titulo,
        "subtitulo": (f"Testados na carteira da etapa 4 ({len(fatias)} fatias de {moeda(capital / len(fatias), 0)} USDT), "
                      f"no treino e no período guardado, contra {quantos} filtros de mentira cada. "
                      + (f"Escolhido para a etapa 5: {escolhido['filtro']['nome'].lower()}."
                         if escolhido else "A etapa 5 vai rodar sem filtro.")),
        "aviso": ("O período guardado já foi usado pela etapa 3 para escolher as sobreviventes, então ele não é mais "
                  "uma prova surpresa. Os filtros de mentira ajudam a separar efeito de sorte, mas a prova final "
                  "continua sendo a etapa 5, com dados que ainda nem existem."),
        "limite": limite,
        "quantos": quantos,
        "resumo_config": [
            ("Treino", f"{data_br(int(base['treino']['timestamps'][0]))} a {data_br(int(base['treino']['timestamps'][-1]))}"),
            ("Guardado", f"{data_br(inicio_ms)} a {data_br(fim_ms)}"),
            ("Carteira", f"{moeda(capital, 0)} USDT em {len(fatias)} fatias"),
            ("Filtros de mentira", f"{quantos} por filtro"),
            ("Para passar", f"ganhar de {pct(limite, 0, sinal=False)} deles"),
            ("Fontes", "alternative.me, FRED e " + meta["corretora"]),
        ],
        "rodape": (f"Gerado em {datetime.now().strftime('%d/%m/%Y às %H:%M')} · Medo e Ganância: alternative.me · "
                   "Nasdaq: FRED (Federal Reserve Bank of St. Louis) · horários em UTC · "
                   "resultado passado não garante resultado futuro"),
    }
    caminho = relatorio.gerar_relatorio(info, base, testados, escolhido, fatias, series, pasta_res / "relatorio_etapa4b.html")

    imprimir_resumo(base, testados, escolhido)
    print(f"\nRelatório: {caminho}")
    print(f"Filtros (para a etapa 5): {arquivo_json}")
    if abrir:
        navegador.abrir(caminho)
    return {"base": base, "testados": testados, "escolhido": escolhido, "fatias": fatias, "series": series,
            "caminho": caminho}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 4b: testa filtros de sentimento e macro na carteira da etapa 4.")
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
