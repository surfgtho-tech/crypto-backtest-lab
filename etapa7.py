"""
ETAPA 7 — MAIS DADOS E IDEIAS: a cesta de moedas (sem dinheiro de verdade)

A etapa 6 mostrou o que faltava: com milhares de variações testadas em 5 moedas, nada passou da sorte.
Aqui o caminho é o contrário: POUCAS ideias com base em pesquisa, em MAIS moedas e MAIS anos de dados.

  1. O universo: as 20 moedas com mais volume na corretora onde o robô vai operar (OKX da Europa).
  2. Os dados: velas diárias desde 2021 e o contexto (VIX, dólar e funding do bitcoin).
  3. As ideias: força relativa entre moedas e explosão (volume + rompimento), com e sem freios de contexto.
  4. A auditoria da etapa 6, igualzinha: sorte ou vantagem, walk-forward e Monte Carlo.

Como rodar:
    python etapa7.py              escolhe o universo, atualiza os dados e refaz tudo
    python etapa7.py --offline    usa o universo e os dados já salvos (sem internet)
    python etapa7.py --nao-abrir  não abre o relatório no navegador no final
"""

import argparse
import html
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

import etapa2  # noqa: E402
import etapa6  # noqa: E402
from robo import contexto, dados, estatistica, funil, mineracao, navegador, rotacao, universo, walkforward  # noqa: E402
from robo import matriz as mtz  # noqa: E402
from robo import relatorio_etapa6 as relatorio  # noqa: E402
from robo.formato import data_br, milhar, moeda, pct  # noqa: E402

ARQUIVO_UNIVERSO = Path("resultados") / "universo_etapa7.json"
ARQUIVO_SAIDA = Path("resultados") / "estrategias_etapa7.json"
ARQUIVO_ETAPA6 = Path("resultados") / "estatistica_etapa6.json"
SEMENTE = etapa6.SEMENTE + 7


def validar(cfg):
    p = etapa6.validar(cfg)
    erros = []
    tamanho = getattr(cfg, "TAMANHO_DO_UNIVERSO", 20)
    if not (isinstance(tamanho, int) and not isinstance(tamanho, bool) and 3 <= tamanho <= 60):
        erros.append("TAMANHO_DO_UNIVERSO precisa ser um número inteiro entre 3 e 60 (ex.: 20)")
    minimo = getattr(cfg, "MINIMO_DIAS_DE_HISTORICO", 365)
    if not (isinstance(minimo, int) and not isinstance(minimo, bool) and 60 <= minimo <= 3000):
        erros.append("MINIMO_DIAS_DE_HISTORICO precisa ser um número inteiro entre 60 e 3000 (ex.: 365)")
    slip = getattr(cfg, "SLIPPAGE_ETAPA7", 0.002)
    if not (isinstance(slip, (int, float)) and 0 <= slip < 0.05):
        erros.append("SLIPPAGE_ETAPA7 precisa ficar entre 0 e 0.05 (0.002 = 0,2%)")
    try:
        pd.Timestamp(getattr(cfg, "DATA_INICIAL_ETAPA7", "2021-01-01"))
    except ValueError:
        erros.append("DATA_INICIAL_ETAPA7 precisa ser uma data no formato ano-mês-dia (ex.: 2021-01-01)")
    try:
        lista = list(rotacao.combinacoes(cfg.BUSCA_ETAPA7))
        if not lista:
            erros.append("BUSCA_ETAPA7 não tem nenhuma combinação")
    except (AttributeError, TypeError, KeyError):
        erros.append("BUSCA_ETAPA7 precisa listar as estratégias da cesta, como no config.py original")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    p.update(tamanho=tamanho, minimo_dias=minimo, slippage=float(slip),
             inicio=str(getattr(cfg, "DATA_INICIAL_ETAPA7", "2021-01-01")),
             candidatas=int(getattr(cfg, "CANDIDATAS_ETAPA7", 4)))
    return p


def _dias_de(velas):
    return len(velas) if velas is not None else 0


def montar_universo(cfg, p, pasta_base, offline, criar_corretora):
    """Escolhe as moedas (ou lê as já escolhidas) e devolve ({moeda: velas diárias}, universo salvo)."""
    arquivo = pasta_base / ARQUIVO_UNIVERSO
    pasta_dados = pasta_base / "dados"
    if offline:
        salvo = universo.carregar(arquivo)
        if not salvo:
            raise SystemExit("Ainda não escolhi as moedas da etapa 7 nesta pasta. Rode uma vez sem --offline.")
        corretoras = [salvo.get("corretora_de_pesquisa")] + [c for c in cfg.CORRETORAS if c != salvo.get("corretora_de_pesquisa")]
        velas = {}
        for m in salvo["moedas"]:
            _, v = dados.ler_salvo([c for c in corretoras if c], m["par_pesquisa"], "1d", p["inicio"], pasta_dados)
            if v is None:
                print(f"  - {m['moeda']}: não achei dados salvos, fica de fora.")
                continue
            velas[m["moeda"]] = v
        return velas, salvo

    print(f"1/5  Escolhendo as {p['tamanho']} moedas com mais volume na {cfg.CORRETORA_DE_OPERACAO}...")
    criar = criar_corretora or dados.criar_corretora
    ranking, fonte = universo.escolher(cfg, criar)
    candidatas = ranking[: max(3 * p["tamanho"], p["tamanho"] + 20)]
    pares = [f"{m}/USDT" for m, _ in candidatas]
    extra = {"criar": criar_corretora} if criar_corretora else {}
    ex, disponiveis = dados.conectar(cfg.CORRETORAS, pares, "1d", **extra)
    velas, escolhidas = {}, []
    for moeda_base, volume in candidatas:
        par = f"{moeda_base}/USDT"
        if par not in disponiveis:
            continue
        v = dados.data_download(ex, par, "1d", p["inicio"], pasta_dados, mostrar=False)
        if _dias_de(v) < p["minimo_dias"]:
            print(f"  - {moeda_base}: só {_dias_de(v)} dias de histórico, fica de fora.")
            continue
        velas[moeda_base] = v
        escolhidas.append({"moeda": moeda_base, "par_operacao": f"{moeda_base}/{cfg.MOEDA_DE_COTACAO}",
                           "par_pesquisa": par, "volume_24h": volume, "dias": _dias_de(v),
                           "primeiro_dia": data_br(int(v["timestamp"].iloc[0]))})
        if len(escolhidas) >= p["tamanho"]:
            break
    if len(escolhidas) < 3:
        raise SystemExit("Não achei moedas suficientes com histórico para montar a cesta.")
    universo.salvar(arquivo, escolhidas, fonte)
    salvo = universo.carregar(arquivo)
    salvo["corretora_de_pesquisa"] = ex.id
    arquivo.write_text(json.dumps(salvo, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"  {len(escolhidas)} moedas, volume pela {fonte}, histórico pela {ex.id}: "
          + ", ".join(m["moeda"] for m in escolhidas))
    return velas, salvo


def obter_contexto(cfg, p, pasta_dados, offline, baixar, criar_derivativos):
    print("\n2/5  " + ("Lendo o contexto já salvo..." if offline
                       else "Baixando o contexto: VIX e dólar (FRED) e funding do bitcoin (dados públicos)..."))
    ano = int(p["inicio"][:4])
    series = {}
    for nome in ("vix", "dolar"):
        df, como = contexto.obter(nome, pasta_dados, offline, baixar, desde=f"{ano - 1}-01-01")
        print(f"  {contexto.FONTES[nome][2]}: {como}")
        series[nome] = df
    df, como = contexto.obter_funding(pasta_dados, offline, criar_derivativos, desde=p["inicio"])
    print(f"  {contexto.FONTES['funding'][2]}: {como}")
    series["funding"] = df
    return series


def candidatas_do_treino(m, cfg, p, inicio_treino):
    """As melhores pela nota robusta no treino, com as mesmas regras de escolha da etapa 2."""
    a, b = m.periodo(etapa6._ms(inicio_treino), etapa6._ms(cfg.FIM_DO_TREINO) + mtz.DIA)
    tabela = mineracao.nota_robusta(mtz.medir(m, a, b, cfg.MINIMO_OPERACOES), cfg.BUSCA_ETAPA7)
    escolhidas = mineracao.escolher_candidatas(tabela, p["candidatas"], p["candidatas"], por_estrategia=2)
    return [{"par": r["par"], "timeframe": r["timeframe"], "familia": r["familia"],
             "parametros": json.loads(r["parametros"]), "descricao": r["descricao"], "coluna": int(i)}
            for i, r in escolhidas.iterrows()]


def no_guardado(m, candidatas, inicio_guardado_ms):
    """Cada candidata contra a cesta no período guardado (depois do treino)."""
    a, b = m.periodo(inicio_guardado_ms, int(m.dias[-1]) + mtz.DIA)
    if b - a < 30:
        return [], None
    cesta = walkforward._metricas(m.dias[a:b], np.cumprod(1 + m.mercado["CESTA"][a:b]))
    tabela = mtz.medir(m, a, b, 1)
    passaram = []
    for c in candidatas:
        linha = tabela.loc[c["coluna"]]
        c["guardado"] = {"retorno": float(linha["retorno"]), "queda_maxima": float(linha["queda_maxima"]),
                         "nota": None if pd.isna(linha["nota"]) else float(linha["nota"])}
        ganhou = (c["guardado"]["nota"] is not None and cesta["nota"] is not None
                  and c["guardado"]["nota"] > cesta["nota"])
        if ganhou:
            passaram.append(c)
    return passaram, cesta


def secao_universo(salvo, cesta_guardado, faltando):
    e = html.escape
    linhas = "".join(f"<tr><td>{e(m['moeda'])}</td><td>{e(m['par_operacao'])}</td><td>{e(m['par_pesquisa'])}</td>"
                     f"<td>{e(moeda(m['volume_24h'], 0))}</td><td>{e(m['primeiro_dia'])}</td></tr>"
                     for m in salvo["moedas"])
    aviso = (f" Ficaram de fora os freios sem dados: {e(', '.join(faltando))}." if faltando else "")
    guardado = (f" No período guardado, a cesta das moedas em partes iguais fez {e(pct(cesta_guardado['retorno']))}."
                if cesta_guardado else "")
    return f"""
<section class="cartao" id="universo" aria-labelledby="t-universo">
  <h2 id="t-universo">O universo: {len(salvo['moedas'])} moedas</h2>
  <p>As moedas com mais volume em {e(salvo['fonte'])}, sem stablecoins e moedas embrulhadas. O histórico vem dos
    pares em USDT, que andam junto com os de USDC.{guardado}{aviso}</p>
  <p class="nota">Escolher pelas maiores de hoje favorece o passado: quem quebrou no caminho não está aqui. Por isso
    a comparação justa é com a cesta dessas mesmas moedas, que tem o mesmo viés.</p>
  <div class="rolagem"><table class="t7-universo"><thead><tr><th>Moeda</th><th>Par para operar</th>
    <th>Par para estudar</th><th>Volume em 24 horas</th><th>Primeiro dia</th></tr></thead><tbody>{linhas}</tbody></table></div>
</section>"""


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None, baixar=None,
             criar_derivativos=None):
    pasta_base = Path(pasta_base)
    p = validar(cfg)
    pasta_dados = pasta_base / "dados"
    rng = np.random.default_rng(SEMENTE)
    limite_queda = abs(cfg.FUNIL.get("queda_maxima") or 0.35)
    taxa, slippage, capital = cfg.TAXA, p["slippage"], cfg.CAPITAL_INICIAL

    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 7: mais dados e ideias (a cesta de moedas)")
    print(" (força relativa e explosão, auditadas como na etapa 6; nada aqui usa dinheiro de verdade)")
    print("=" * 64)
    if offline:
        print("Modo offline: usando o universo e os dados que já estão salvos")
    velas, salvo = montar_universo(cfg, p, pasta_base, offline, criar_corretora)
    if len(velas) < 3:
        raise SystemExit("Faltam os dados das moedas. Rode sem --offline para baixar.")
    series = obter_contexto(cfg, p, pasta_dados, offline, baixar, criar_derivativos)

    cesta = rotacao.montar_cesta(velas)
    freios = rotacao.freios(cesta, series, cfg.VIX_ALTO, cfg.DOLAR_SUBINDO, cfg.FUNDING_ALTO)
    n = sum(1 for _ in rotacao.combinacoes(cfg.BUSCA_ETAPA7))
    print(f"\n3/5  Rodando as {n} combinações nas {len(cesta.moedas)} moedas, dia a dia, de "
          f"{data_br(int(cesta.dias[0]))} a {data_br(int(cesta.dias[-1]))}...")
    inicio = time.perf_counter()
    m, faltando = rotacao.matriz_da_cesta(cesta, cfg.BUSCA_ETAPA7, freios, capital, taxa, slippage,
                                          avisar=etapa2._progresso())
    for nome in faltando:
        print(f"  - freio {nome}: sem dados, as combinações com ele ficaram de fora.")
    print(f"  {len(m.combos)} combinações em {time.perf_counter() - inicio:.0f} s")

    print(f"\n4/5  Sorte ou vantagem e walk-forward ({milhar(p['amostras'])} históricos alternativos, "
          f"{p['sorteios']} escolhas no sorteio)...")
    candidatas = candidatas_do_treino(m, cfg, p, p["inicio"])
    inicio_guardado = int(funil.inicio_do_guardado(cfg.FIM_DO_TREINO).value // 1_000_000)
    passaram, cesta_guardado = no_guardado(m, candidatas, inicio_guardado)
    meta = {"data_inicial": p["inicio"], "fim_do_treino": cfg.FIM_DO_TREINO}
    sv = etapa6.sorte_ou_vantagem(m, meta, candidatas, passaram, cfg, p, rng)
    for c in sv["candidatas"]:  # junta o resultado do período guardado de cada uma
        de = next(x for x in candidatas if x["descricao"] == c["descricao"])
        c["guardado"] = de.get("guardado")
    wf = walkforward.rodar(m, cfg.BUSCA_ETAPA7, p["treino_meses"], p["teste_meses"], p["minimo_operacoes"],
                           p["candidatas"], p["candidatas"], taxa, slippage, sorteios=p["sorteios"], semente=SEMENTE)
    fim = pd.Timestamp(int(m.dias[-1]) + mtz.DIA, unit="ms", tz="UTC")  # o que o robô escolheria hoje
    agora = {"treino": (walkforward._ms(fim - pd.DateOffset(months=p["treino_meses"])), walkforward._ms(fim))}
    escolhidas_agora, tabela_agora = walkforward.escolher(m, agora, cfg.BUSCA_ETAPA7, p["candidatas"],
                                                          p["candidatas"], p["minimo_operacoes"])

    print(f"\n5/5  Monte Carlo: {milhar(p['caminhos'])} anos possíveis...")
    fonte_mc = "do método do walk-forward (o robô escolhendo sozinho), nos dados novos"
    mc = estatistica.monte_carlo(wf["retornos"], dias=365, caminhos=p["caminhos"], bloco_medio=p["bloco"], rng=rng)

    itens = etapa6.montar_checklist(sv, wf, mc, fonte_mc, p, limite_queda)
    texto_final = etapa6.conclusao(itens, proximo=(
        "Mais moedas e anos já entraram aqui; o que falta agora é tempo: o robô aprendendo com os dados que chegam "
        "(etapa 9) e o paper trading por meses. Nada vai para dinheiro de verdade enquanto isso não mudar."))
    pasta_res = pasta_base / "resultados"
    meta_saida = {"corretora": salvo.get("corretora_de_pesquisa", "?"), "data_inicial": p["inicio"],
                  "fim_do_treino": cfg.FIM_DO_TREINO, "moedas": cesta.moedas, "taxa": taxa, "slippage": slippage,
                  "corretora_de_operacao": cfg.CORRETORA_DE_OPERACAO, "moeda_de_cotacao": cfg.MOEDA_DE_COTACAO,
                  "freios_sem_dados": faltando}
    agora_lista = [{"familia": tabela_agora.loc[k, "familia"], "parametros": json.loads(tabela_agora.loc[k, "parametros"]),
                    "descricao": tabela_agora.loc[k, "descricao"]} for k in escolhidas_agora]
    arquivo = etapa6.salvar(pasta_res / ARQUIVO_SAIDA.name, meta_saida, sv, wf, mc, fonte_mc, itens, limite_queda, p)
    salvo_json = json.loads(arquivo.read_text(encoding="utf-8"))
    salvo_json["universo"] = salvo["moedas"]
    salvo_json["escolhidas_agora"] = agora_lista
    salvo_json["cesta_no_guardado"] = cesta_guardado
    arquivo.write_text(json.dumps(etapa6._para_json(salvo_json), ensure_ascii=False, indent=2), encoding="utf-8")

    info = {"meta": meta_saida, "sv": sv, "wf": wf, "mc": mc, "fonte_mc": fonte_mc, "checklist": itens,
            "conclusao": texto_final, "parametros": p, "limite_queda": limite_queda, "filtro": None,
            "arquivo": "resultados/" + arquivo.name,
            "origem": "A etapa 7", "nome_candidatas": "As melhores ideias da etapa 7",
            "rotulos_sobrevivente": ("No período guardado", "ganhou da cesta", "perdeu da cesta"),
            "nome_bh": "Cesta das moedas em partes iguais", "titulo_base": "A cesta de moedas",
            "sobretitulo": "Robô cripto · Etapa 7 · mais dados e ideias", "nome_treino": "Treino da etapa 7",
            "subtitulo": (f"Força relativa e explosão em {len(cesta.moedas)} moedas, de {data_br(int(cesta.dias[0]))} "
                          f"a {data_br(int(cesta.dias[-1]))}: {len(m.combos)} combinações, walk-forward em "
                          f"{len(wf['janelas'])} janelas e {milhar(mc['caminhos'])} anos simulados."),
            "secao_extra": secao_universo(salvo, cesta_guardado, faltando),
            "nav_extra": '<a href="#universo">Universo</a>'}
    caminho = relatorio.gerar_relatorio(info, pasta_res / "relatorio_etapa7.html")

    etapa6.imprimir_resumo(sv, wf, mc, fonte_mc, itens, origem="no treino da etapa 7",
                           nome_bh="cesta das moedas")
    anterior = pasta_base / ARQUIVO_ETAPA6
    if anterior.exists():
        e6 = json.loads(anterior.read_text(encoding="utf-8"))
        print(f"  (na etapa 6, com as 5 moedas e {milhar(e6['sorte_ou_vantagem']['testadas'])} combinações: "
              f"{e6['confianca']} de {len(e6['checklist'])})")
    if agora_lista:
        print("\nSe o robô escolhesse hoje, com os últimos 12 meses: " + "; ".join(x["descricao"] for x in agora_lista))
    print(f"\n{texto_final}")
    print(f"\nRelatório: {caminho}")
    if abrir:
        navegador.abrir(caminho)
    return info, caminho


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 7: mais dados e ideias (sem dinheiro de verdade)")
    parser.add_argument("--offline", action="store_true", help="usar só o universo e os dados já salvos")
    parser.add_argument("--nao-abrir", action="store_true", help="não abrir o relatório no navegador no final")
    args = parser.parse_args(argv)
    import config
    try:
        executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir)
    except KeyboardInterrupt:
        print("\nParado.")


if __name__ == "__main__":
    main()
