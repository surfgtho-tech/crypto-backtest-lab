"""
Relatório da etapa 1 em HTML: um arquivo só, abre em qualquer navegador e funciona sem internet.
"""

import html
import json

import numpy as np
import pandas as pd

from .backtest import queda_do_topo
from .formato import data_br, data_hora_br, duracao, moeda, num, pct, preco

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]
VELAS_NO_GRAFICO_DE_PRECO = 200
CORES_INDICADORES = ["--serie-2", "--serie-3", "--serie-4"]
SELOS = {"bom": ("✔", "Ponto forte"), "ruim": ("✖", "Ponto fraco"), "atencao": ("⚠", "Atenção")}
MOTIVOS = {"sinal": "Sinal de venda", "stop": "Stop", "fim do teste": "Fim do teste"}

e = html.escape


# ---------------------------------------------------------------- dados dos gráficos

def _indices_reduzidos(n, series, baldes=400):
    """Escolhe até ~4 pontos por trecho (mínimo e máximo de cada série) sem perder topos e fundos."""
    if n <= baldes * 2:
        return np.arange(n)
    limites = np.linspace(0, n, baldes + 1).astype(int)
    escolhidos = {0, n - 1}
    for a, b in zip(limites[:-1], limites[1:]):
        if b <= a:
            continue
        for s in series:
            trecho = s[a:b]
            escolhidos.add(a + int(np.argmin(trecho)))
            escolhidos.add(a + int(np.argmax(trecho)))
    return np.array(sorted(escolhidos))


def _lista(valores):
    """Números com 6 algarismos significativos; valores que não existem (NaN) viram null no JSON."""
    return [None if v != v else float(f"{float(v):.6g}") for v in (float(x) for x in valores)]


def _tempos(ts):
    """Horários compactos: o primeiro em ms e os demais em minutos depois dele."""
    ts = np.asarray(ts, dtype=np.int64)
    return {"t0": int(ts[0]), "m": [int(x) for x in (ts - ts[0]) // 60_000]}


def _dados_curvas(ts, eq, bh):
    ts, eq, bh = np.asarray(ts), np.asarray(eq, dtype=float), np.asarray(bh, dtype=float)
    q, qbh = queda_do_topo(eq), queda_do_topo(bh)
    i1 = _indices_reduzidos(len(ts), [eq, bh])
    i2 = _indices_reduzidos(len(ts), [q, qbh])
    return {
        "pat": {**_tempos(ts[i1]), "e": _lista(eq[i1]), "b": _lista(bh[i1])},
        "queda": {**_tempos(ts[i2]), "e": _lista(q[i2]), "b": _lista(qbh[i2])},
    }


def _dados_linhas(ts, series, formato="moeda", topo_zero=False, altura=None, faixa=None):
    """Várias linhas no mesmo gráfico. series: [(nome, cor, valores, com_area)], na ordem de desenho
    (a última fica por cima e aparece primeiro na dica). faixa=(mínimo, máximo) fixa o eixo vertical."""
    ts = np.asarray(ts)
    valores = [np.asarray(v, dtype=float) for _, _, v, _ in series]
    i = _indices_reduzidos(len(ts), valores)
    return {**_tempos(ts[i]), "formato": formato, "topoZero": bool(topo_zero), "altura": altura,
            "faixa": list(faixa) if faixa else None,
            "s": [{"n": nome, "c": cor, "v": _lista(v[i]), "area": bool(area)}
                  for (nome, cor, _, area), v in zip(series, valores)]}


def _janela_preco(r):
    """Últimas velas, médias e as operações que aparecem nesse trecho."""
    velas = r["velas"].iloc[-VELAS_NO_GRAFICO_DE_PRECO:]
    inicio = len(r["velas"]) - len(velas)
    ts = velas["timestamp"].to_numpy(dtype=np.int64)
    posicao = {int(t): k for k, t in enumerate(ts)}
    marcas = []
    for op in r["res"].operacoes:
        if op.entrada_ts in posicao:
            marcas.append({"i": posicao[op.entrada_ts], "tipo": "compra", "p": float(f"{op.preco_entrada:.6g}")})
        if op.saida_ts in posicao:
            tipo = {"sinal": "venda", "stop": "stop"}.get(op.motivo, "fim")
            marcas.append({"i": posicao[op.saida_ts], "tipo": tipo, "p": float(f"{op.preco_saida:.6g}")})
    indicadores = [{"n": nome, "v": _lista(serie.iloc[inicio:].to_numpy(dtype=float))}
                   for nome, serie in list(r["indicadores"].items())[: len(CORES_INDICADORES)]]
    return velas, indicadores, marcas, {
        **_tempos(ts),
        "p": _lista(velas["close"].to_numpy(dtype=float)),
        "ind": indicadores,
        "marcas": marcas,
    }


# ---------------------------------------------------------------- pedaços de HTML

def _kpi(rotulo, valor, detalhe=""):
    return (f'<div class="kpi"><div class="rotulo">{e(rotulo)}</div>'
            f'<div class="valor">{e(valor)}</div><div class="detalhe">{e(detalhe)}</div></div>')


def _ao_ano(x):
    return f" · {pct(x)} ao ano" if x is not None else ""


def _kpis(m):
    tem_ops = m["operacoes"] > 0
    blocos = [
        _kpi("Resultado da estratégia", pct(m["retorno"]), f"{moeda(m['lucro'], sinal=True)} USDT{_ao_ano(m['retorno_ano'])}"),
        _kpi("Buy & hold", pct(m["retorno_bh"]), f"só comprar e segurar{_ao_ano(m['retorno_ano_bh'])}"),
        _kpi("Operações", num(m["operacoes"], 0),
             f"{m['stops']} no stop · duração média {duracao(m['duracao_media_h'])}" if tem_ops else "nenhuma"),
        _kpi("Taxa de acerto", pct(m["acerto"], 0, sinal=False),
             f"{m['vencedoras']} ganharam, {m['perdedoras']} perderam" if tem_ops else ""),
        _kpi("Payoff", num(m["payoff"], 2), "ganho médio ÷ perda média"),
        _kpi("Fator de lucro", num(m["fator_lucro"], 2), "acima de 1 = lucrou"),
        _kpi("Queda máxima", pct(m["queda_maxima"]), f"buy & hold: {pct(m['queda_maxima_bh'])}"),
        _kpi("Taxas pagas", f"{moeda(m['taxas'])} USDT", f"{pct(m['taxas'] / m['capital_inicial'], sinal=False)} do capital inicial"),
    ]
    return f'<div class="kpis">{"".join(blocos)}</div>'


def _selo(tipo, rotulo=None):
    icone, padrao = SELOS[tipo]
    return (f'<span class="selo selo-{tipo}"><span class="icone" aria-hidden="true">{icone}</span>'
            f'{e(rotulo or padrao)}</span>')


def _observacoes(obs):
    itens = "".join(f"<li>{_selo(tipo)}<span>{e(texto)}</span></li>" for tipo, texto in obs)
    return f'<ul class="obs">{itens}</ul>'


def _legenda(itens):
    partes = []
    for cor, nome, forma in itens:
        if forma == "linha":
            marca = f'<span class="chave" style="background:var({cor})" aria-hidden="true"></span>'
        else:
            marca = f'<span class="tri" style="color:var({cor})" aria-hidden="true">{forma}</span>'
        partes.append(f"<span>{marca}{e(nome)}</span>")
    return f'<div class="legenda">{"".join(partes)}</div>'


def _tabela(cabecalho, linhas, classe=""):
    cab = "".join(f'<th scope="col">{e(c)}</th>' for c in cabecalho)
    corpo = "".join("<tr>" + "".join(f"<td>{e(str(c))}</td>" for c in linha) + "</tr>" for linha in linhas)
    return f'<div class="rolagem"><table class="{classe}"><thead><tr>{cab}</tr></thead><tbody>{corpo}</tbody></table></div>'


def _celula_calor(v, forte=False):
    if v is None:
        return '<td class="vazio">—</td>'
    extra = " forte" if forte else ""
    if abs(v) < 0.005:
        return f'<td class="zero{extra}">{e(pct(v))}</td>'
    alfa = min(abs(v) / 0.25, 1) * 0.5 + 0.12
    classe = "pos" if v > 0 else "neg"
    return f'<td class="{classe}{extra}" style="--a:{alfa:.2f}">{e(pct(v))}</td>'


def _tabela_mensal(mensal, anual, anual_bh):
    linhas = []
    for ano in sorted(anual):
        celulas = [_celula_calor(mensal.get((ano, mes))) for mes in range(1, 13)]
        celulas.append(_celula_calor(anual.get(ano), forte=True))
        celulas.append(f'<td class="neutro">{e(pct(anual_bh.get(ano)))}</td>')
        linhas.append(f'<tr><th scope="row">{ano}</th>{"".join(celulas)}</tr>')
    cab = "".join(f'<th scope="col">{m}</th>' for m in MESES)
    cab += '<th scope="col">Ano</th><th scope="col">Buy &amp; hold</th>'
    return (f'<div class="rolagem"><table class="calor"><thead><tr><th></th>{cab}</tr></thead>'
            f'<tbody>{"".join(linhas)}</tbody></table></div>')


def _tabela_curvas(ts, eq, bh):
    quadro = pd.DataFrame(
        {"e": eq, "b": bh, "qe": queda_do_topo(eq), "qb": queda_do_topo(bh)},
        index=pd.to_datetime(np.asarray(ts), unit="ms", utc=True),
    )
    fim = quadro.groupby([quadro.index.year, quadro.index.month]).last()
    linhas = [[f"{MESES[m - 1]}/{a}", moeda(v.e), moeda(v.b), pct(v.qe), pct(v.qb)]
              for (a, m), v in fim.iterrows()]
    return _tabela(["Fim do mês", "Estratégia (USDT)", "Buy & hold (USDT)",
                    "Queda da estratégia", "Queda do buy & hold"], linhas)


def _tabela_operacoes(ops):
    linhas = [[k, data_hora_br(op.entrada_ts), data_hora_br(op.saida_ts), preco(op.preco_entrada),
               preco(op.preco_saida), pct(op.retorno, 2), moeda(op.lucro, sinal=True),
               duracao((op.saida_ts - op.entrada_ts) / 3_600_000), MOTIVOS.get(op.motivo, op.motivo)]
              for k, op in enumerate(ops, 1)]
    return _tabela(["Nº", "Compra (UTC)", "Venda (UTC)", "Preço de compra", "Preço de venda",
                    "Resultado", "Lucro (USDT)", "Duração", "Motivo da venda"], linhas, "operacoes")


def _tabela_precos(velas, indicadores, marcas, intradiario):
    acoes = {}
    nomes = {"compra": "Compra", "venda": "Venda (sinal)", "stop": "Venda (stop)", "fim": "Venda (fim do teste)"}
    for mk in marcas:
        acoes.setdefault(mk["i"], []).append(f"{nomes[mk['tipo']]} a {preco(mk['p'])}")
    quando = data_hora_br if intradiario else data_br
    linhas = []
    for k, (ts, fecha) in enumerate(zip(velas["timestamp"], velas["close"])):
        linha = [quando(int(ts)), preco(float(fecha))]
        linha += [preco(ind["v"][k]) for ind in indicadores]
        linha.append(" · ".join(acoes.get(k, [])) or "—")
        linhas.append(linha)
    cab = ["Vela (UTC)" if intradiario else "Dia", "Fechamento"] + [i["n"] for i in indicadores] + ["O que o robô fez"]
    return _tabela(cab, linhas)


# ---------------------------------------------------------------- seções

def _figura(tipo, par_id, titulo, subtitulo, legenda, tabela=None, resumo_tabela="Ver como tabela", parte=None):
    detalhes = f"<details><summary>{e(resumo_tabela)}</summary>{tabela}</details>" if tabela else ""
    extra = f' data-parte="{e(parte)}"' if parte else ""
    return (f'<figure class="grafico" data-grafico="{tipo}" data-par="{e(par_id)}"{extra}>'
            f"<figcaption><h3>{e(titulo)}</h3><p>{e(subtitulo)}</p></figcaption>"
            f'{legenda}<div class="area-grafico"></div>{detalhes}</figure>')


def _secao_par(r, info, janela):
    m, pid = r["m"], r["id"]
    velas_janela, indicadores, marcas, _ = janela
    leg_curvas = _legenda([("--serie-1", "Estratégia", "linha"), ("--serie-neutra", "Buy & hold", "linha")])
    leg_preco = _legenda(
        [("--serie-neutra", "Preço (fechamento)", "linha")]
        + [(CORES_INDICADORES[k], ind["n"], "linha") for k, ind in enumerate(indicadores)]
        + [("--serie-1", "Compra", "▲"), ("--serie-1", "Venda (sinal ou stop)", "▼")]
    )
    curvas = _figura("patrimonio", pid, "Quanto a conta valeria",
                     f"Começando com {moeda(m['capital_inicial'], 0)} USDT de mentira. Valores em USDT.", leg_curvas)
    queda = _figura("queda", pid, "Queda a partir do topo",
                    "Quanto a conta estava abaixo do maior valor que já tinha atingido.", leg_curvas,
                    _tabela_curvas(r["res"].timestamps, r["res"].patrimonio, r["res"].buy_hold),
                    "Ver os dois gráficos acima como tabela (fim de cada mês)")
    precos = _figura("preco", pid, f"Últimas {len(velas_janela)} velas: preço, médias e operações",
                     "Para ver o robô trabalhando: onde ele comprou e onde vendeu.", leg_preco,
                     _tabela_precos(velas_janela, indicadores, marcas, info["intradiario"]))
    n_ops = m["operacoes"]
    operacoes = (f'<details class="lista-operacoes"><summary>Ver todas as operações ({n_ops})</summary>'
                 f'{_tabela_operacoes(r["res"].operacoes)}</details>') if n_ops else ""
    return f"""
<section class="cartao par" id="{e(pid)}" aria-labelledby="t-{e(pid)}">
  <div class="cabeca-par">
    <h2 id="t-{e(pid)}">{e(r["par"])}</h2>
    <span class="etiqueta">{e(info["corretora"])} · velas de {e(info["timeframe"])} · {data_br(m["inicio"])} a {data_br(m["fim"])}</span>
  </div>
  {_kpis(m)}
  {_observacoes(r["obs"])}
  {curvas}
  {queda}
  {precos}
  <h3 class="titulo-tabela">Resultado de cada mês</h3>
  <p class="nota">Azul = mês positivo, vermelho = mês negativo; quanto mais forte a cor, maior o movimento.
    A última coluna é o buy &amp; hold no mesmo ano, para comparar.</p>
  {_tabela_mensal(r["mensal"], r["anual"], r["anual_bh"])}
  {operacoes}
</section>"""


def _secao_resumo(resultados, total):
    linhas = []
    for r in resultados:
        m = r["m"]
        ganhou = m["retorno"] > m["retorno_bh"]
        linhas.append(
            "<tr>"
            f'<td><a href="#{e(r["id"])}">{e(r["par"])}</a></td>'
            f"<td>{e(pct(m['retorno']))}</td><td>{e(pct(m['retorno_bh']))}</td>"
            f"<td>{_selo('bom', 'Sim') if ganhou else _selo('ruim', 'Não')}</td>"
            f"<td>{m['operacoes']}</td><td>{e(pct(m['acerto'], 0, sinal=False))}</td>"
            f"<td>{e(num(m['fator_lucro'], 2))}</td><td>{e(pct(m['queda_maxima']))}</td>"
            f"<td>{e(moeda(m['taxas']))}</td>"
            "</tr>"
        )
    t = total
    ganhou_total = t["retorno"] > t["retorno_bh"]
    linhas.append(
        '<tr class="total">'
        f"<td>Todos juntos</td><td>{e(pct(t['retorno']))}</td><td>{e(pct(t['retorno_bh']))}</td>"
        f"<td>{_selo('bom', 'Sim') if ganhou_total else _selo('ruim', 'Não')}</td>"
        f"<td>{t['operacoes']}</td><td>{e(pct(t['acerto'], 0, sinal=False))}</td>"
        f"<td>{e(num(t['fator_lucro'], 2))}</td><td>{e(pct(t['queda_maxima']))}</td>"
        f"<td>{e(moeda(t['taxas']))}</td></tr>"
    )
    cab = ["Par", "Estratégia", "Buy & hold", "Ganhou do buy & hold?", "Operações", "Acerto",
           "Fator de lucro", "Queda máxima", "Taxas (USDT)"]
    tabela = ('<div class="rolagem"><table class="resumo"><thead><tr>'
              + "".join(f'<th scope="col">{e(c)}</th>' for c in cab)
              + f'</tr></thead><tbody>{"".join(linhas)}</tbody></table></div>')
    leg = _legenda([("--serie-1", "Estratégia", "linha"), ("--serie-neutra", "Buy & hold", "linha")])
    grafico = _figura("patrimonio", "TOTAL", "Todos os pares juntos: quanto a conta valeria",
                      f"Soma das {t['pares']} contas, começando com {moeda(t['capital_inicial'], 0)} USDT.", leg,
                      _tabela_curvas(t["timestamps"], t["patrimonio"], t["buy_hold"]),
                      "Ver como tabela (fim de cada mês)")
    return f"""
<section class="cartao" id="resumo" aria-labelledby="t-resumo">
  <h2 id="t-resumo">Resumo</h2>
  <div class="heroi">
    <div>
      <div class="heroi-rotulo">Resultado da estratégia, todos os pares juntos</div>
      <div class="heroi-valor">{e(pct(t["retorno"]))}</div>
      <div class="heroi-detalhe">{e(moeda(t["lucro"], sinal=True))} USDT · buy &amp; hold no mesmo período: {e(pct(t["retorno_bh"]))} ·
        {t["pares_que_ganharam_do_bh"]} de {t["pares"]} pares ganharam do buy &amp; hold</div>
    </div>
  </div>
  {tabela}
  {grafico}
</section>"""


GLOSSARIO = [
    ("Buy & hold", "Comprar no primeiro dia e não mexer mais. É a régua: se o robô não ganha disso, não vale a pena usar."),
    ("Operação", "Uma compra seguida de uma venda."),
    ("Taxa de acerto", "Quantas operações deram lucro. Dá para lucrar acertando pouco, se os ganhos forem bem maiores que as perdas."),
    ("Payoff", "Ganho médio ÷ perda média. Payoff 2 quer dizer: quando ganha, ganha o dobro do que perde quando perde."),
    ("Fator de lucro", "Soma de todos os ganhos ÷ soma de todas as perdas. Acima de 1 lucrou; abaixo de 1 perdeu."),
    ("Queda máxima (drawdown)", "O maior tombo da conta a partir de um topo. Mede o estômago que a estratégia exige."),
    ("Taxa e slippage", "O custo de cada ordem. A taxa vai para a corretora; o slippage é a diferença entre o preço que você queria e o que conseguiu."),
    ("Stop loss", "Venda automática se o preço cair uma certa % abaixo da compra, para limitar o prejuízo."),
    ("Vela (candle)", "Cada vela resume um período (ex.: 4 horas): preço de abertura, máxima, mínima e fechamento."),
    ("Média móvel", "A média dos últimos preços. A usada aqui (exponencial) dá mais peso aos preços mais recentes."),
]


def gerar_relatorio(resultados, total, info, caminho):
    """Monta o HTML completo e grava em `caminho`. Devolve o caminho."""
    dados = {"_meta": {"intradiario": info["intradiario"]}}
    secoes = []
    for r in resultados:
        janela = _janela_preco(r)
        dados[r["id"]] = {**_dados_curvas(r["res"].timestamps, r["res"].patrimonio, r["res"].buy_hold),
                          "preco": janela[3]}
        secoes.append(_secao_par(r, info, janela))
    dados["TOTAL"] = _dados_curvas(total["timestamps"], total["patrimonio"], total["buy_hold"])

    nav = "".join(f'<a href="#{e(r["id"])}">{e(r["par"])}</a>' for r in resultados)
    config = "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in info["resumo_config"])
    glossario = "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in GLOSSARIO)
    json_dados = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    pagina = (MODELO
              .replace("__TITULO__", e(info["titulo"]))
              .replace("__CONFIG__", config)
              .replace("__NAV__", nav)
              .replace("__RESUMO__", _secao_resumo(resultados, total))
              .replace("__SECOES__", "".join(secoes))
              .replace("__GLOSSARIO__", glossario)
              .replace("__RODAPE__", e(f"Gerado em {info['gerado_em']} · dados públicos da {info['corretora']} · "
                                       "horários em UTC · resultado passado não garante resultado futuro"))
              .replace("__CSS__", CSS)
              .replace("__JS__", JS)
              .replace("__DADOS__", json_dados))
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho


MODELO = """<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITULO__</title>
<style>__CSS__</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">Robô cripto · Etapa 1 · baixar dados + testar estratégia</p>
    <h1>__TITULO__</h1>
    <p class="subtitulo">Simulação com preços reais do passado. Nenhum dinheiro de verdade foi usado.</p>
    <dl class="config">__CONFIG__</dl>
  </div>
</header>
<nav class="pares" aria-label="Pares testados"><div class="conteudo"><a href="#resumo">Resumo</a>__NAV__<a href="#glossario">Como ler</a></div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    <span class="selo selo-atencao"><span class="icone" aria-hidden="true">⚠</span>Atenção</span>
    <p>Isto é um teste com o passado. Um resultado bonito aqui ainda não prova nada: muitas estratégias que vão bem
    no backtest falham ao vivo. As próximas etapas existem justamente para separar estratégia boa de sorte.</p>
  </section>
  __RESUMO__
  __SECOES__
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como ler este relatório</h2>
    <dl class="glossario">__GLOSSARIO__</dl>
  </section>
</main>
<footer class="conteudo rodape">__RODAPE__</footer>
<script type="application/json" id="dados-graficos">__DADOS__</script>
<script>__JS__</script>
</body>
</html>
"""

CSS = """
:root {
  color-scheme: light;
  --plano: #f9f9f9; --superficie: #ffffff; --texto: #191919; --texto-2: #666666;
  --grade: #e7e7e7; --eixo: #c2c2c2; --borda: rgba(11, 11, 11, 0.10);
  --serie-1: #257de0; --serie-2: #f47230; --serie-3: #00b894; --serie-4: #f2a600; --serie-neutra: #949494;
  --bom: #0aac23; --atencao: #fbb315; --ruim: #dc3c3d;
  --pos-rgb: 37 125 224; --neg-rgb: 236 70 71; --zero: #efefef;
  --sombra: 0 6px 20px rgba(0, 0, 0, 0.12);
}
@media (prefers-color-scheme: dark) {
  :root {
    color-scheme: dark;
    --plano: #0b0b0b; --superficie: #191919; --texto: #efefef; --texto-2: #9c9c9c;
    --grade: #303030; --eixo: #474747; --borda: rgba(255, 255, 255, 0.10);
    --serie-1: #338ced; --serie-2: #e76624; --serie-3: #00a888; --serie-4: #d28e05; --serie-neutra: #858585;
    --pos-rgb: 51 140 237; --neg-rgb: 235 98 99; --zero: #383838;
    --sombra: 0 6px 20px rgba(0, 0, 0, 0.5);
  }
}
* { box-sizing: border-box; }
html { scroll-padding-top: 56px; }
body { margin: 0; background: var(--plano); color: var(--texto);
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
a { color: inherit; }
.conteudo { max-width: 1080px; margin: 0 auto; padding: 0 20px; }
.topo { background: var(--superficie); }
.topo .conteudo { padding-top: 28px; padding-bottom: 18px; }
.sobretitulo { margin: 0; color: var(--texto-2); font-size: 13px; }
h1 { margin: 4px 0; font-size: 26px; line-height: 1.25; font-weight: 650; }
.subtitulo { margin: 0 0 14px; color: var(--texto-2); }
.config { display: flex; flex-wrap: wrap; gap: 8px; margin: 0; }
.config div { border: 1px solid var(--borda); border-radius: 999px; padding: 3px 11px; font-size: 13px; }
.config dt { display: inline; color: var(--texto-2); }
.config dd { display: inline; margin: 0 0 0 5px; }
nav.pares { position: sticky; top: 0; z-index: 10; background: var(--superficie);
  border-top: 1px solid var(--borda); border-bottom: 1px solid var(--borda); }
nav.pares .conteudo { display: flex; gap: 4px; overflow-x: auto; padding-top: 8px; padding-bottom: 8px; }
nav.pares a { text-decoration: none; font-size: 14px; padding: 4px 10px; border-radius: 8px; white-space: nowrap; }
nav.pares a:hover, nav.pares a:focus-visible { background: var(--grade); }
main { padding-top: 20px; padding-bottom: 24px; }
.cartao { background: var(--superficie); border: 1px solid var(--borda); border-radius: 14px; padding: 20px; margin: 0 0 16px; }
h2 { font-size: 20px; line-height: 1.3; margin: 0 0 12px; font-weight: 650; }
h3 { font-size: 15px; line-height: 1.35; margin: 0; font-weight: 600; }
.aviso { display: flex; gap: 12px; align-items: flex-start; }
.aviso p { margin: 0; }
.cabeca-par { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; margin-bottom: 12px; }
.cabeca-par h2 { margin: 0; }
.etiqueta { color: var(--texto-2); font-size: 13px; }
.heroi { margin: 4px 0 16px; }
.heroi-rotulo { color: var(--texto-2); font-size: 13px; }
.heroi-valor { font-size: 48px; line-height: 1.1; font-weight: 650; margin: 2px 0 4px; }
.heroi-detalhe { color: var(--texto-2); font-size: 14px; }
.kpis { display: grid; grid-template-columns: repeat(auto-fill, minmax(160px, 1fr)); gap: 10px; margin: 0 0 16px; }
.kpi { border: 1px solid var(--borda); border-radius: 10px; padding: 10px 12px; }
.kpi .rotulo { color: var(--texto-2); font-size: 13px; }
.kpi .valor { font-size: 22px; line-height: 1.3; font-weight: 600; }
.kpi .detalhe { color: var(--texto-2); font-size: 12.5px; line-height: 1.35; margin-top: 2px; }
.obs { list-style: none; padding: 0; margin: 0 0 8px; display: grid; gap: 8px; }
.obs li { display: flex; gap: 10px; align-items: baseline; }
.selo { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; font-size: 12px; font-weight: 600;
  padding: 1px 9px 1px 7px; border-radius: 999px; border: 1px solid var(--borda); }
.selo .icone { font-size: 12px; }
.selo-bom .icone { color: var(--bom); }
.selo-ruim .icone { color: var(--ruim); }
.selo-atencao .icone { color: var(--atencao); }
figure.grafico { margin: 22px 0 0; }
figcaption p { margin: 2px 0 0; color: var(--texto-2); font-size: 13px; }
.legenda { display: flex; flex-wrap: wrap; gap: 6px 16px; margin: 10px 0 6px; font-size: 13px; color: var(--texto-2); }
.legenda .chave { display: inline-block; width: 16px; height: 2px; border-radius: 2px; vertical-align: middle; margin-right: 6px; }
.legenda .tri { margin-right: 4px; font-size: 11px; }
.area-grafico { position: relative; width: 100%; min-height: 200px; }
.area-grafico svg { display: block; touch-action: pan-y; }
.area-grafico svg:focus-visible { outline: 2px solid var(--serie-1); outline-offset: 2px; border-radius: 4px; }
.area-grafico text { fill: var(--texto-2); font-size: 12px; font-variant-numeric: tabular-nums; }
.dica { position: absolute; top: 0; left: 0; display: none; pointer-events: none; z-index: 5;
  background: var(--superficie); border: 1px solid var(--borda); border-radius: 8px; box-shadow: var(--sombra);
  padding: 8px 10px; font-size: 13px; min-width: 160px; }
.dica .quando { color: var(--texto-2); font-size: 12px; margin-bottom: 4px; }
.dica .linha { display: flex; align-items: center; gap: 8px; white-space: nowrap; line-height: 1.6; }
.dica .chave { display: inline-block; width: 12px; height: 2px; border-radius: 2px; flex: none; }
.dica .tri { font-size: 10px; width: 12px; text-align: center; flex: none; }
.dica b { font-weight: 600; font-variant-numeric: tabular-nums; }
.dica .nome { color: var(--texto-2); }
details { margin-top: 10px; }
summary { cursor: pointer; color: var(--texto-2); font-size: 13px; }
summary:hover { color: var(--texto); }
details[open] summary { margin-bottom: 8px; }
.rolagem { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; font-size: 13.5px; }
th, td { padding: 7px 10px; text-align: right; white-space: nowrap; border-bottom: 1px solid var(--grade); }
th:first-child, td:first-child { text-align: left; }
thead th { color: var(--texto-2); font-weight: 500; font-size: 12.5px; }
td { font-variant-numeric: tabular-nums; }
tr.total td { font-weight: 600; border-bottom: none; border-top: 1px solid var(--eixo); }
table.resumo td:nth-child(4) { text-align: left; }
table.operacoes td:last-child { text-align: left; }
.titulo-tabela { margin-top: 26px; }
.nota { margin: 2px 0 8px; color: var(--texto-2); font-size: 13px; }
table.calor { border-collapse: separate; border-spacing: 2px; }
table.calor th, table.calor td { border: none; padding: 6px 5px; border-radius: 4px; text-align: center; font-size: 12px; }
table.calor th[scope="row"] { text-align: left; color: var(--texto-2); font-weight: 500; }
table.calor td.pos { background: rgb(var(--pos-rgb) / var(--a)); }
table.calor td.neg { background: rgb(var(--neg-rgb) / var(--a)); }
table.calor td.zero { background: var(--zero); }
table.calor td.vazio, table.calor td.neutro { color: var(--texto-2); }
table.calor td.forte { font-weight: 600; }
.glossario { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px 24px; margin: 0; }
.glossario dt { font-weight: 600; }
.glossario dd { margin: 2px 0 0; color: var(--texto-2); font-size: 14px; }
.rodape { color: var(--texto-2); font-size: 12.5px; padding-bottom: 40px; }
@media (max-width: 560px) {
  .cartao { padding: 16px 14px; border-radius: 12px; }
  .conteudo { padding: 0 12px; }
  h1 { font-size: 22px; }
  .heroi-valor { font-size: 40px; }
  .obs li { flex-direction: column; gap: 2px; }
}
@media print {
  nav.pares { display: none; }
  .cartao { break-inside: avoid-page; }
}
"""

JS = r"""
(() => {
  "use strict";
  const DADOS = JSON.parse(document.getElementById("dados-graficos").textContent);
  const NS = "http://www.w3.org/2000/svg";
  const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
  const DIA = 86400000;
  const cor = (nome) => getComputedStyle(document.documentElement).getPropertyValue(nome).trim();

  // ---------- números e datas (jeito brasileiro)
  const cacheNF = {};
  const nf = (casas) => cacheNF[casas] || (cacheNF[casas] = new Intl.NumberFormat("pt-BR",
    { minimumFractionDigits: casas, maximumFractionDigits: casas }));
  const compacto = new Intl.NumberFormat("pt-BR", { notation: "compact", maximumFractionDigits: 1 });
  function comSinal(v, texto, zero, mais) {
    if (texto === zero) return texto;
    if (v < 0) return "\u2212" + texto;
    return (mais && v > 0 ? "+" : "") + texto;
  }
  const casasPreco = (v) => { const a = Math.abs(v); return a >= 1000 ? 0 : a >= 100 ? 1 : a >= 10 ? 2 : a >= 1 ? 3 : a >= 0.1 ? 4 : 6; };
  const fmt = {
    moeda: (v) => comSinal(v, nf(2).format(Math.abs(v)), nf(2).format(0), false) + " USDT",
    pct: (v) => comSinal(v, nf(1).format(Math.abs(v * 100)), nf(1).format(0), true) + "%",
    preco: (v) => { const c = casasPreco(v); return comSinal(v, nf(c).format(Math.abs(v)), nf(c).format(0), false); },
    eixoMoeda: (maior) => (v) => maior >= 10000
      ? comSinal(v, compacto.format(Math.abs(v)), compacto.format(0), false)
      : comSinal(v, nf(0).format(Math.abs(v)), nf(0).format(0), false),
    eixoPct: (v) => comSinal(v, nf(0).format(Math.abs(v * 100)), nf(0).format(0), false) + "%",
    eixoPreco: (passo) => { const c = Math.max(0, Math.min(8, -Math.floor(Math.log10(passo) + 1e-9)));
      return (v) => comSinal(v, nf(c).format(Math.abs(v)), nf(c).format(0), false); },
  };
  const dois = (n) => String(n).padStart(2, "0");
  const dataBR = (t) => { const d = new Date(t); return `${dois(d.getUTCDate())}/${dois(d.getUTCMonth() + 1)}/${d.getUTCFullYear()}`; };
  const dataHoraBR = (t) => { const d = new Date(t); return `${dataBR(t)} ${dois(d.getUTCHours())}:${dois(d.getUTCMinutes())} UTC`; };
  const dataHoraPC = (t) => { const d = new Date(t); return `${dois(d.getDate())}/${dois(d.getMonth() + 1)}/${d.getFullYear()} ${dois(d.getHours())}:${dois(d.getMinutes())}`; };

  // ---------- escalas
  function ticksY(min, max, alvo) {
    if (!(max > min)) { const folga = Math.abs(min) * 0.05 || 1; min -= folga; max += folga; }
    const mag = Math.pow(10, Math.floor(Math.log10((max - min) / alvo)));
    let passo = mag;
    for (const m of [1, 2, 2.5, 5, 10]) { passo = m * mag; if ((max - min) / passo <= alvo) break; }
    const ini = Math.floor(min / passo + 1e-9) * passo, fim = Math.ceil(max / passo - 1e-9) * passo;
    const ticks = [];
    for (let k = 0; k < 60; k++) { const v = ini + k * passo; if (v > fim + passo * 1e-6) break; ticks.push(Number(v.toPrecision(12))); }
    return { ticks, passo };
  }
  function ticksDias(t0, t1, passo) {
    const out = [];
    for (let t = Math.ceil(t0 / (passo * DIA)) * passo * DIA; t <= t1; t += passo * DIA) {
      const d = new Date(t); out.push({ t, txt: `${d.getUTCDate()} ${MESES[d.getUTCMonth()]}` });
    }
    return out;
  }
  function ticksMeses(t0, t1, passo) {
    const out = [], d0 = new Date(t0);
    let ano = d0.getUTCFullYear(), mes = Math.ceil(d0.getUTCMonth() / passo) * passo;
    if (passo >= 12) { mes = 0; ano = Math.ceil(ano / (passo / 12)) * (passo / 12); }
    for (let k = 0; k < 400; k++) {
      while (mes >= 12) { mes -= 12; ano += 1; }
      const t = Date.UTC(ano, mes, 1);
      if (t > t1) break;
      if (t >= t0) out.push({ t, txt: passo >= 12 ? String(ano) : `${MESES[mes]}/${String(ano).slice(2)}` });
      mes += passo;
    }
    return out;
  }
  function ticksX(t0, t1, largura) {
    // tenta passos cada vez maiores até caber; se sobrar só 1 rótulo, volta um passo
    const maximo = Math.max(2, Math.floor(largura / 80));
    const candidatos = t1 - t0 <= 75 * DIA
      ? [1, 2, 3, 5, 7, 14, 28].map((p) => () => ticksDias(t0, t1, p))
      : [1, 2, 3, 6, 12, 24, 60].map((p) => () => ticksMeses(t0, t1, p));
    let anterior = null;
    for (const gerar of candidatos) {
      const ticks = gerar();
      if (ticks.length <= maximo) return ticks.length < 2 && anterior && anterior.length <= maximo + 1 ? anterior : ticks;
      anterior = ticks;
    }
    return anterior || [];
  }

  // ---------- desenho
  function el(tag, attrs, pai) {
    const n = document.createElementNS(NS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (pai) pai.appendChild(n);
    return n;
  }
  function texto(pai, x, y, conteudo, ancora) {
    const n = el("text", { x, y, "text-anchor": ancora }, pai);
    n.textContent = conteudo;
    return n;
  }

  function desenhar(alvo, cfg) {
    alvo.textContent = "";
    const W = Math.max(300, Math.round(alvo.clientWidth || 640));
    const H = cfg.altura || 260;
    const t = cfg.t, n = t.length;
    if (n < 2) return;
    let min = Infinity, max = -Infinity;
    for (const s of cfg.series) for (const v of s.v) { if (v == null) continue; if (v < min) min = v; if (v > max) max = v; }
    for (const mk of cfg.marcas || []) { if (mk.p < min) min = mk.p; if (mk.p > max) max = mk.p; }
    if (cfg.faixa) { min = cfg.faixa[0]; max = cfg.faixa[1]; }
    else if (cfg.topoZero) { max = 0; min = Math.min(min, -0.01); min -= (max - min) * 0.04; }
    else { const folga = (max - min) * 0.06 || Math.abs(max) * 0.05 || 1; min -= folga; max += folga; }
    const { ticks, passo } = ticksY(min, max, H < 230 ? 4 : 5);
    min = ticks[0]; max = ticks[ticks.length - 1];
    const fmtEixo = cfg.eixo(passo, Math.max(Math.abs(min), Math.abs(max)));
    const rotulos = ticks.map(fmtEixo);
    const ml = 14 + Math.max(...rotulos.map((s) => s.length)) * 7.2, mr = 16, mt = 12, mb = 28;
    const pw = W - ml - mr, ph = H - mt - mb;
    const t0 = t[0], t1 = t[n - 1];
    const X = (v) => ml + ((v - t0) / (t1 - t0)) * pw;
    const Y = (v) => mt + (1 - (v - min) / (max - min)) * ph;

    const svg = el("svg", { viewBox: `0 0 ${W} ${H}`, width: W, height: H, role: "img", tabindex: "0", "aria-label": cfg.rotulo });
    alvo.appendChild(svg);
    const cGrade = cor("--grade"), cEixo = cor("--eixo"), cTexto2 = cor("--texto-2"), cSup = cor("--superficie");

    ticks.forEach((v, k) => {
      el("line", { x1: ml, x2: W - mr, y1: Y(v), y2: Y(v), stroke: cGrade, "stroke-width": 1, "shape-rendering": "crispEdges" }, svg);
      texto(svg, ml - 8, Y(v) + 4, rotulos[k], "end");
    });
    const base = cfg.topoZero ? 0 : min;
    el("line", { x1: ml, x2: W - mr, y1: Y(base), y2: Y(base), stroke: cEixo, "stroke-width": 1, "shape-rendering": "crispEdges" }, svg);
    for (const tk of ticksX(t0, t1, pw)) {
      const px = X(tk.t);
      texto(svg, px, H - 8, tk.txt, px < ml + 24 ? "start" : px > W - mr - 24 ? "end" : "middle");
    }
    for (const s of cfg.series) {
      const c = cor(s.cor);
      let d = "", novoTrecho = true;
      for (let i = 0; i < n; i++) {
        if (s.v[i] == null) { novoTrecho = true; continue; }  // falta de dado: a linha dá um pulo
        d += (novoTrecho ? "M" : "L") + X(t[i]).toFixed(1) + "," + Y(s.v[i]).toFixed(1);
        novoTrecho = false;
      }
      if (!d) continue;
      if (s.area) {
        const yb = Y(base).toFixed(1);
        el("path", { d: `${d}L${X(t[n - 1]).toFixed(1)},${yb}L${X(t[0]).toFixed(1)},${yb}Z`, fill: c, "fill-opacity": 0.1, stroke: "none" }, svg);
      }
      el("path", { d, fill: "none", stroke: c, "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round" }, svg);
    }
    const porIndice = new Map();
    for (const mk of cfg.marcas || []) {
      if (!porIndice.has(mk.i)) porIndice.set(mk.i, []);
      porIndice.get(mk.i).push(mk);
      const cx = X(t[mk.i]), cy = Y(mk.p), r = 6, sobe = mk.tipo === "compra";
      const pts = sobe ? [[cx, cy - r], [cx - r, cy + r * 0.8], [cx + r, cy + r * 0.8]]
                       : [[cx, cy + r], [cx - r, cy - r * 0.8], [cx + r, cy - r * 0.8]];
      el("polygon", { points: pts.map((p) => p.map((q) => q.toFixed(1)).join(",")).join(" "), fill: cor("--serie-1"),
        stroke: cSup, "stroke-width": 2, "paint-order": "stroke", "stroke-linejoin": "round" }, svg);
    }

    // ---------- mira + dica (hover, toque e teclado)
    const mira = el("line", { y1: mt, y2: mt + ph, stroke: cTexto2, "stroke-width": 1, visibility: "hidden", "shape-rendering": "crispEdges" }, svg);
    const pontos = cfg.series.map((s) => el("circle", { r: 4, fill: cor(s.cor), stroke: cSup, "stroke-width": 2, visibility: "hidden" }, svg));
    el("rect", { x: ml, y: mt, width: pw, height: ph, fill: "transparent" }, svg);
    const dica = document.createElement("div");
    dica.className = "dica";
    alvo.appendChild(dica);
    const NOMES = { compra: ["▲", "Compra"], venda: ["▼", "Venda (sinal)"], stop: ["▼", "Venda (stop)"], fim: ["▼", "Venda (fim do teste)"] };
    function linha(corVar, valor, nome, simbolo) {
      const l = document.createElement("div"); l.className = "linha";
      const k = document.createElement("span");
      if (simbolo) { k.className = "tri"; k.textContent = simbolo; k.style.color = cor(corVar); }
      else { k.className = "chave"; k.style.background = cor(corVar); }
      const b = document.createElement("b"); b.textContent = valor;
      const s = document.createElement("span"); s.className = "nome"; s.textContent = nome;
      l.append(k, b, s);
      return l;
    }
    let atual = -1;
    function mostrar(i) {
      atual = i;
      const cx = X(t[i]);
      mira.setAttribute("x1", cx); mira.setAttribute("x2", cx); mira.setAttribute("visibility", "visible");
      cfg.series.forEach((s, k) => {
        if (s.v[i] == null) { pontos[k].setAttribute("visibility", "hidden"); return; }
        pontos[k].setAttribute("cx", cx); pontos[k].setAttribute("cy", Y(s.v[i])); pontos[k].setAttribute("visibility", "visible");
      });
      dica.textContent = "";
      const q = document.createElement("div"); q.className = "quando"; q.textContent = cfg.dataFmt(t[i]);
      dica.appendChild(q);
      for (const k of cfg.ordemDica) {
        const s = cfg.series[k];
        if (s.v[i] != null) dica.appendChild(linha(s.cor, s.fmt(s.v[i]), s.nome));
      }
      for (const mk of porIndice.get(i) || []) { const [sim, nome] = NOMES[mk.tipo]; dica.appendChild(linha("--serie-1", fmt.preco(mk.p), nome, sim)); }
      dica.style.display = "block";
      const largura = dica.offsetWidth;
      let esquerda = cx + 14;
      if (esquerda + largura > W) esquerda = cx - 14 - largura;
      dica.style.left = Math.max(0, esquerda) + "px";
      dica.style.top = mt + 4 + "px";
    }
    function esconder() {
      atual = -1;
      mira.setAttribute("visibility", "hidden");
      pontos.forEach((p) => p.setAttribute("visibility", "hidden"));
      dica.style.display = "none";
    }
    function maisPerto(px) {
      const alvoT = t0 + ((px - ml) / pw) * (t1 - t0);
      let lo = 0, hi = n - 1;
      while (hi - lo > 1) { const meio = (lo + hi) >> 1; if (t[meio] < alvoT) lo = meio; else hi = meio; }
      return alvoT - t[lo] <= t[hi] - alvoT ? lo : hi;
    }
    svg.addEventListener("pointermove", (ev) => {
      const r = svg.getBoundingClientRect();
      const px = (ev.clientX - r.left) * (W / r.width);
      if (px < ml - 12 || px > W - mr + 12) { esconder(); return; }
      mostrar(maisPerto(Math.min(Math.max(px, ml), ml + pw)));
    });
    svg.addEventListener("pointerleave", esconder);
    svg.addEventListener("focus", () => mostrar(n - 1));
    svg.addEventListener("blur", esconder);
    svg.addEventListener("keydown", (ev) => {
      const pulo = Math.max(1, Math.round(n / 60)), i = atual < 0 ? n - 1 : atual;
      const mapa = { ArrowLeft: Math.max(0, i - pulo), ArrowRight: Math.min(n - 1, i + pulo), Home: 0, End: n - 1 };
      if (ev.key in mapa) { mostrar(mapa[ev.key]); ev.preventDefault(); }
      else if (ev.key === "Escape") esconder();
    });
  }

  // ---------- monta cada gráfico da página
  const tempos = (o) => o.m.map((m) => o.t0 + m * 60000);
  for (const chave in DADOS) {
    const d = DADOS[chave];
    for (const parte in d) if (d[parte] && d[parte].t0 !== undefined && d[parte].m) d[parte].t = tempos(d[parte]);
  }
  const desenhos = [];
  for (const fig of document.querySelectorAll("figure[data-grafico]")) {
    const d = DADOS[fig.dataset.par], alvo = fig.querySelector(".area-grafico");
    if (!d || !alvo) continue;
    const titulo = fig.querySelector("h3").textContent;
    let cfg = null;
    if (fig.dataset.grafico === "patrimonio") {
      cfg = { t: d.pat.t, dataFmt: dataBR, eixo: (passo, maior) => fmt.eixoMoeda(maior), ordemDica: [1, 0],
        series: [{ v: d.pat.b, cor: "--serie-neutra", nome: "Buy & hold", fmt: fmt.moeda },
                 { v: d.pat.e, cor: "--serie-1", nome: "Estratégia", fmt: fmt.moeda }] };
    } else if (fig.dataset.grafico === "queda") {
      cfg = { t: d.queda.t, dataFmt: dataBR, eixo: () => fmt.eixoPct, ordemDica: [1, 0], topoZero: true, altura: 210,
        series: [{ v: d.queda.b, cor: "--serie-neutra", nome: "Buy & hold", fmt: fmt.pct },
                 { v: d.queda.e, cor: "--serie-1", nome: "Estratégia", fmt: fmt.pct, area: true }] };
    } else if (fig.dataset.grafico === "preco") {
      const p = d.preco;
      const cores = ["--serie-2", "--serie-3", "--serie-4"];
      const series = [{ v: p.p, cor: "--serie-neutra", nome: "Preço (fechamento)", fmt: fmt.preco }]
        .concat(p.ind.map((ind, k) => ({ v: ind.v, cor: cores[k], nome: ind.n, fmt: fmt.preco })));
      cfg = { t: p.t, dataFmt: DADOS._meta.intradiario ? dataHoraBR : dataBR, eixo: (passo) => fmt.eixoPreco(passo),
        ordemDica: series.map((_, k) => k), series, marcas: p.marcas, altura: 280 };
    } else if (fig.dataset.grafico === "linhas") {
      const L = d[fig.dataset.parte];
      if (!L) continue;
      const emPct = L.formato === "pct";
      const fmtDica = emPct ? fmt.pct : L.formato === "numero" ? fmt.preco : fmt.moeda;
      cfg = { t: L.t, dataFmt: L.horaLocal ? dataHoraPC : dataBR, eixo: emPct ? () => fmt.eixoPct : (passo, maior) => fmt.eixoMoeda(maior),
        ordemDica: L.s.map((_, k) => L.s.length - 1 - k), topoZero: !!L.topoZero, altura: L.altura || undefined,
        faixa: L.faixa || undefined,
        series: L.s.map((s) => ({ v: s.v, cor: s.c, nome: s.n, fmt: fmtDica, area: !!s.area })) };
    }
    if (!cfg) continue;
    cfg.rotulo = titulo + ". Passe o mouse ou use as setas do teclado para ver os valores. Os mesmos dados estão na opção Ver como tabela.";
    desenhos.push(() => desenhar(alvo, cfg));
  }
  const tudo = () => desenhos.forEach((f) => f());
  tudo();
  let espera;
  window.addEventListener("resize", () => { clearTimeout(espera); espera = setTimeout(tudo, 150); });
  const escuro = window.matchMedia("(prefers-color-scheme: dark)");
  if (escuro.addEventListener) escuro.addEventListener("change", tudo);
})();
"""
