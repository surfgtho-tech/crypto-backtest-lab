"""
Relatório da etapa 4 (a carteira) em HTML: um arquivo só, abre em qualquer navegador.
"""

import html
import json

import numpy as np
import pandas as pd

from .backtest import queda_do_topo
from .formato import moeda, num, pct
from .funil import CRITERIOS, motivos
from .relatorio import (CSS, JS, MESES, SELOS, _dados_curvas, _dados_linhas, _figura, _legenda, _tabela,
                        _tabela_curvas, _tabela_mensal, _tabela_operacoes)
from .relatorio_etapa3 import _explicacao

e = html.escape

COR_CARTEIRA, COR_SOZINHA, COR_BH = "--serie-1", "--serie-2", "--serie-neutra"


def _selo(tipo, rotulo):
    return (f'<span class="selo selo-{tipo}"><span class="icone" aria-hidden="true">{SELOS[tipo][0]}</span>'
            f"{e(rotulo)}</span>")


def _veredito(r, com_motivo=False):
    if r["sobreviveu"]:
        return _selo("bom", "Passaria")
    motivo = '<div class="motivo">' + e(", ".join(motivos(r))) + "</div>" if com_motivo else ""
    return _selo("ruim", "Reprovada") + motivo


def _kpi(rotulo, valor, detalhe=""):
    return (f'<div class="kpi"><div class="rotulo">{e(rotulo)}</div>'
            f'<div class="valor">{e(valor)}</div><div class="detalhe">{e(detalhe)}</div></div>')


def _moeda(par):
    return par.split("/")[0]


def _nome_fatia(r, varias_ideias, k_ideia):
    return f"{_moeda(r['par'])} · ideia {k_ideia}" if varias_ideias else _moeda(r["par"])


# ---------------------------------------------------------------- resumo

def _linha_comparacao(nome, r, cor, destaque=False):
    chave = f'<span class="chave" style="background:var({cor})" aria-hidden="true"></span>'
    classe = ' class="destaque"' if destaque else ""
    celulas = [pct(r["retorno"]), pct(r["retorno_ano"]), pct(r["queda_maxima"]), num(r["nota"], 2),
               pct(r["pior_mes"]), pct(r["meses_positivos"], 0, sinal=False), pct(r["investido_medio"], 0, sinal=False)]
    return (f"<tr{classe}><td>{chave}{e(nome)}</td>" + "".join(f"<td>{e(c)}</td>" for c in celulas) + "</tr>")


def _tabela_tres_curvas(ts, series):
    """Fim de cada mês: valor e queda de cada linha do gráfico. series: [(nome, valores)]."""
    indice = pd.to_datetime(np.asarray(ts, dtype=np.int64), unit="ms", utc=True)
    quadro = pd.DataFrame({k: np.asarray(v, dtype=float) for k, (_, v) in enumerate(series)}, index=indice)
    quedas = pd.DataFrame({k: queda_do_topo(np.asarray(v, dtype=float)) for k, (_, v) in enumerate(series)}, index=indice)
    fim, fim_q = (q.groupby([q.index.year, q.index.month]).last() for q in (quadro, quedas))
    linhas = []
    for (a, m), valores in fim.iterrows():
        linhas.append([f"{MESES[m - 1]}/{a}"] + [moeda(v) for v in valores] + [pct(v) for v in fim_q.loc[(a, m)]])
    cab = (["Fim do mês"] + [f"{nome} (USDT)" for nome, _ in series] + [f"Queda: {nome}" for nome, _ in series])
    return _tabela(cab, linhas)


def _secao_resumo(info, cart, so, obs):
    c, bh = cart["resumo"], cart["resumo_bh"]
    nome_so = info["nome_sozinha"]
    linhas = (_linha_comparacao("Carteira", c, COR_CARTEIRA, destaque=True)
              + _linha_comparacao(nome_so, so, COR_SOZINHA)
              + _linha_comparacao("Buy & hold das mesmas moedas", bh, COR_BH))
    cab = ["", "Resultado", "Por ano", "Queda máxima", "Nota", "Pior mês", "Meses no positivo", "Dinheiro investido"]
    tabela = ('<div class="rolagem"><table class="tres"><thead><tr>'
              + "".join(f'<th scope="col">{e(x)}</th>' for x in cab)
              + f"</tr></thead><tbody>{linhas}</tbody></table></div>")
    itens = "".join(f"<li>{_selo(tipo, SELOS[tipo][1])}<span>{e(texto)}</span></li>" for tipo, texto in obs)
    leg = _legenda([(COR_CARTEIRA, "Carteira", "linha"), (COR_SOZINHA, nome_so, "linha"),
                    (COR_BH, "Buy & hold das mesmas moedas", "linha")])
    so_v, ts = info["sozinha_na_linha"], cart["timestamps"]
    curva = _figura("linhas", "CARTEIRA", "Quanto a carteira valeria",
                    f"Começando com {moeda(c['capital_inicial'], 0)} USDT na primeira vela do período guardado.", leg,
                    parte="pat")
    queda = _figura("linhas", "CARTEIRA", "Queda a partir do topo", "Quanto cada conta estava abaixo do maior valor já atingido.",
                    leg, _tabela_tres_curvas(ts, [("Carteira", cart["patrimonio"]), (nome_so, so_v),
                                                  ("Buy & hold", cart["buy_hold"])]),
                    "Ver os dois gráficos acima como tabela (fim de cada mês)", parte="queda")
    return f"""
<section class="cartao" id="resumo" aria-labelledby="t-resumo">
  <h2 id="t-resumo">Resumo</h2>
  <div class="heroi">
    <div class="heroi-rotulo">Resultado da carteira no período guardado</div>
    <div class="heroi-valor">{e(pct(c["retorno"]))}</div>
    <div class="heroi-detalhe">{e(moeda(c["lucro"], sinal=True))} USDT · queda máxima de {e(pct(c["queda_maxima"]))} ·
      em média {e(pct(c["investido_medio"], 0, sinal=False))} do dinheiro ficou aplicado em moeda</div>
  </div>
  {tabela}
  <p class="nota"><b>Nota</b> = resultado por ano ÷ queda máxima, como nas etapas 2 e 3.
    <b>Dinheiro investido</b> = quanto da conta estava em moeda, em média; o resto ficou parado em USDT.</p>
  <ul class="obs">{itens}</ul>
  {curva}
  {queda}
</section>"""


# ---------------------------------------------------------------- ideias

def _secao_ideias(ideias, limite):
    linhas = []
    for k, ideia in enumerate(ideias, 1):
        s = ideia["lider"]["sobrevivente"]
        if ideia["juntas"]:
            juntas = "<br>".join(e(f"{i['sobrevivente']['descricao']} ({_moeda(i['sobrevivente']['par'])}, "
                                   f"correlação {num(corr, 2)})") for i, corr in ideia["juntas"])
        else:
            juntas = "—"
        linhas.append(f"<tr><td>{k}</td><td>{e(s['par'])}</td><td>{e(s['timeframe'])}</td><td>{e(s['descricao'])}</td>"
                      f"<td>{e(num(s['treino'].get('nota_robusta'), 2))}</td><td>{juntas}</td></tr>")
    cab = ["Ideia", "Par", "Velas", "Estratégia que fica", "Nota robusta no treino", "Sobreviventes que eram a mesma ideia"]
    total = sum(1 + len(i["juntas"]) for i in ideias)
    frase = (f"{total} sobreviventes viraram {len(ideias)} {'ideia' if len(ideias) == 1 else 'ideias'}."
             if total != len(ideias) else f"As {total} sobreviventes são ideias diferentes: nenhuma andou junto com outra.")
    return f"""
<section class="cartao" id="ideias" aria-labelledby="t-ideias">
  <h2 id="t-ideias">Das sobreviventes às ideias</h2>
  <p>{e(frase)}</p>
  <p class="nota">Duas sobreviventes contam como a mesma ideia quando os resultados de cada dia sobem e descem juntos
    (correlação de {e(num(limite, 2))} ou mais; 1 = sempre juntos, 0 = sem relação). Fica a que tinha a melhor nota
    robusta no treino, para a escolha não depender do período guardado.</p>
  <div class="rolagem"><table class="ideias"><thead><tr>{"".join(f'<th scope="col">{e(x)}</th>' for x in cab)}</tr></thead>
  <tbody>{"".join(linhas)}</tbody></table></div>
</section>"""


# ---------------------------------------------------------------- a ideia em cada moeda

def _barras_contribuicao(nomes, valores):
    maior = max((abs(v) for v in valores), default=0) or 1
    linhas = []
    for nome, v in zip(nomes, valores):
        largura = abs(v) / maior * 50
        classe = "pos" if v >= 0 else "neg"
        linhas.append(f'<div class="barra-linha"><div class="barra-nome">{e(nome)}</div>'
                      f'<div class="barra-trilho"><span class="{classe}" style="width:{largura:.1f}%"></span></div>'
                      f'<div class="barra-valor">{e(moeda(v, sinal=True))} USDT</div></div>')
    return f'<div class="barras" role="list">{"".join(linhas)}</div>'


def _tabela_moedas(resultados, contribuicoes, ids):
    linhas = []
    for r, contrib, pid in zip(resultados, contribuicoes, ids):
        m, treino = r["m"], r["candidata"].get("treino") or {}
        aqui = ' <span class="etiqueta">escolhida aqui</span>' if r["propria"] else ""
        celulas = [pct(treino.get("retorno")), pct(treino.get("retorno_bh")), pct(m["retorno"]), pct(m["retorno_bh"]),
                   pct(m["queda_maxima"]), str(m["operacoes"]), pct(r["acaso"], 0, sinal=False)]
        linhas.append(f'<tr><td><a href="#{pid}">{e(r["par"])}</a>{aqui}</td>'
                      + "".join(f"<td>{e(c)}</td>" for c in celulas)
                      + f"<td>{_veredito(r, com_motivo=True)}</td><td>{e(moeda(contrib, sinal=True))}</td></tr>")
    cab = ["Par", "Treino", "Buy & hold no treino", "Guardado", "Buy & hold no guardado", "Queda máx.",
           "Operações", "Acaso", "Funil da etapa 3", "Na carteira (USDT)"]
    return ('<div class="rolagem"><table class="moedas"><thead><tr>'
            + "".join(f'<th scope="col">{e(x)}</th>' for x in cab)
            + f'</tr></thead><tbody>{"".join(linhas)}</tbody></table></div>')


def _secao_moedas(ideias, por_ideia, cart, ids_por_ideia):
    partes, nomes, k_contrib = [], [], 0
    varias = len(ideias) > 1
    for k, (ideia, resultados, ids) in enumerate(zip(ideias, por_ideia, ids_por_ideia), 1):
        s = ideia["lider"]["sobrevivente"]
        contribs = cart["contribuicoes"][k_contrib:k_contrib + len(resultados)]
        k_contrib += len(resultados)
        titulo = f"Ideia {k}: " if varias else ""
        partes.append(f'<h3 class="titulo-tabela">{e(titulo + s["descricao"])} · velas de {e(s["timeframe"])}</h3>'
                      + _tabela_moedas(resultados, contribs, ids))
        nomes += [_nome_fatia(r, varias, k) for r in resultados]
    barras = _barras_contribuicao(nomes, cart["contribuicoes"])
    return f"""
<section class="cartao" id="moedas" aria-labelledby="t-moedas">
  <h2 id="t-moedas">A ideia em cada moeda</h2>
  <p class="nota">A mesma regra, com os mesmos números, em cada moeda. Nada foi reajustado. <b>Treino</b> e <b>guardado</b>
    são o resultado de {e(moeda(cart["resumo"]["capital_inicial"], 0))} USDT em cada período; <b>acaso</b> = de quantos robôs
    aleatórios ela ganhou; <b>funil da etapa 3</b> = se ela passaria nos mesmos critérios.</p>
  {"".join(partes)}
  <h3 class="titulo-tabela">Quanto cada fatia somou ou tirou da carteira</h3>
  <p class="nota">Cada fatia começou com {e(moeda(cart["capital_por_fatia"], 2))} USDT.</p>
  {barras}
</section>"""


# ---------------------------------------------------------------- meses e correlação

def _secao_meses(cart):
    return f"""
<section class="cartao" id="meses" aria-labelledby="t-meses">
  <h2 id="t-meses">A carteira mês a mês</h2>
  <p class="nota">Azul = mês positivo, vermelho = mês negativo; quanto mais forte a cor, maior o movimento.
    A última coluna é o buy &amp; hold das mesmas moedas no mesmo ano.</p>
  {_tabela_mensal(cart["resumo"]["mensal"], cart["resumo"]["anual"], cart["resumo_bh"]["anual"])}
</section>"""


def _celula_correlacao(v, diagonal=False):
    if diagonal:
        return '<td class="vazio">—</td>'
    if v is None:
        return '<td class="vazio">sem dado</td>'
    alfa = min(abs(v), 1) * 0.55 + 0.08
    classe = "pos" if v >= 0 else "neg"
    return f'<td class="{classe}" style="--a:{alfa:.2f}">{e(num(v, 2))}</td>'


def _secao_correlacao(nomes, matriz, media, media_bh):
    if len(nomes) < 2:
        return ""
    cab = "".join(f'<th scope="col">{e(n)}</th>' for n in nomes)
    linhas = "".join(
        f'<tr><th scope="row">{e(nomes[i])}</th>' + "".join(_celula_correlacao(matriz[i][j], i == j) for j in range(len(nomes)))
        + "</tr>" for i in range(len(nomes)))
    frase = f"Correlação média entre as fatias do robô: {num(media, 2)}."
    if media_bh is not None:
        frase += f" Entre as próprias moedas, só segurando: {num(media_bh, 2)}."
        if media is not None and media < media_bh - 0.05:
            frase += " O robô passa boa parte do tempo parado em USDT, por isso as fatias andam menos juntas que as moedas."
    return f"""
<section class="cartao" id="correlacao" aria-labelledby="t-correlacao">
  <h2 id="t-correlacao">As fatias andam juntas?</h2>
  <p>{e(frase)}</p>
  <p class="nota">Correlação dos resultados de cada dia: perto de 1 = sobem e descem juntas (dividir o dinheiro protege pouco);
    perto de 0 = cada uma vai para um lado (dividir ajuda).</p>
  <div class="rolagem"><table class="calor correlacao"><thead><tr><th></th>{cab}</tr></thead><tbody>{linhas}</tbody></table></div>
</section>"""


# ---------------------------------------------------------------- uma seção por fatia

def _secao_fatia(pid, r, regras, contrib, capital_fatia, nome):
    c, m = r["candidata"], r["m"]
    treino = c.get("treino") or {}
    checks = "".join(
        f'<li>{_selo("bom" if ok else "ruim", rotulo)}<span>{e(_explicacao(chave, r, regras))}</span></li>'
        for chave, rotulo in CRITERIOS if chave in r["checks"] for ok in [r["checks"][chave]])
    kpis = "".join([
        _kpi("Resultado no guardado", pct(m["retorno"]), f"buy & hold: {pct(m['retorno_bh'])}"),
        _kpi("Queda máxima", pct(m["queda_maxima"]), f"buy & hold: {pct(m['queda_maxima_bh'])}"),
        _kpi("Operações", str(m["operacoes"]),
             f"acerto de {pct(m['acerto'], 0, sinal=False)}" if m["operacoes"] else "nenhuma"),
        _kpi("Robôs aleatórios", pct(r["acaso"], 0, sinal=False) if r["acaso"] is not None else "—", "de quantos ela ganhou"),
        _kpi("No treino", pct(treino.get("retorno")), f"buy & hold: {pct(treino.get('retorno_bh'))}"),
        _kpi("Na carteira", f"{moeda(contrib, sinal=True)} USDT", f"a fatia começou com {moeda(capital_fatia, 0)} USDT"),
    ])
    leg = _legenda([("--serie-1", "Estratégia", "linha"), ("--serie-neutra", "Buy & hold", "linha")])
    curva = _figura("patrimonio", pid, f"{nome}: quanto a conta valeria no período guardado",
                    f"Com {moeda(m['capital_inicial'], 0)} USDT só nesta moeda, para comparar com as outras.", leg,
                    _tabela_curvas(r["res"].timestamps, r["res"].patrimonio, r["res"].buy_hold),
                    "Ver como tabela (fim de cada mês, com as quedas)")
    operacoes = (f'<details class="lista-operacoes"><summary>Ver as operações no período guardado ({m["operacoes"]})</summary>'
                 f'{_tabela_operacoes(r["res"].operacoes)}</details>') if m["operacoes"] else ""
    aqui = '<span class="etiqueta">a moeda em que a ideia foi escolhida</span>' if r["propria"] else ""
    return f"""
<section class="cartao par" id="{pid}" aria-labelledby="t-{pid}">
  <div class="cabeca-par">
    <h2 id="t-{pid}">{e(r["par"])} · {e(c["timeframe"])}</h2>
    {_veredito(r)}
    <span class="etiqueta">{e(c["descricao"])}</span>
    {aqui}
  </div>
  <ul class="obs">{checks}</ul>
  <div class="kpis">{kpis}</div>
  {curva}
  {operacoes}
</section>"""


GLOSSARIO = [
    ("Ideia", "Uma regra de compra e venda. Sobreviventes que só mudam um número e sobem e descem juntas contam como uma ideia só."),
    ("Fatia", "Uma ideia numa moeda, com a sua parte do dinheiro. Cada fatia é uma conta separada."),
    ("Dividir igual", "A carteira põe o mesmo dinheiro em cada fatia, sem olhar o resultado. Escolher só as moedas que foram "
                      "bem no período guardado seria escolher a dedo."),
    ("Sem rebalancear", "O dinheiro não muda de fatia no meio do caminho: a fatia que ganha fica maior, a que perde fica menor."),
    ("Buy & hold das mesmas moedas", "O mesmo dinheiro, dividido igual entre as mesmas moedas, comprado no primeiro dia e segurado."),
    ("Correlação", "Quanto os resultados de cada dia sobem e descem juntos: 1 = sempre juntos, 0 = sem relação, "
                   "−1 = sempre ao contrário."),
    ("Dinheiro investido", "Quanto da conta estava em moeda, em média. O resto ficou parado em USDT, esperando sinal."),
    ("Nota", "Resultado por ano ÷ queda máxima, igual à das etapas 2 e 3."),
    ("Acaso", "De quantos robôs aleatórios a fatia ganhou (robôs com o mesmo número de operações, a mesma duração e o mesmo stop)."),
    ("Passaria no funil", "Se a ideia, nesta moeda, passaria nos mesmos critérios da etapa 3."),
]

CSS_EXTRA = """
table.tres td:first-child, table.ideias :is(th, td), table.moedas :is(th, td):first-child { text-align: left; }
table.tres .chave { display: inline-block; width: 14px; height: 2px; border-radius: 2px; vertical-align: middle; margin-right: 8px; }
table.tres tr.destaque td { font-weight: 600; }
table.ideias td { white-space: normal; vertical-align: top; }
table.moedas th { white-space: normal; vertical-align: bottom; }
table.moedas :is(th, td):nth-child(9) { text-align: left; }
table.tres td:first-child { white-space: normal; min-width: 150px; }
table.moedas .etiqueta { display: block; font-size: 12px; }
.motivo { color: var(--texto-2); font-size: 12px; margin-top: 3px; white-space: normal; min-width: 120px; }
.barras { display: grid; gap: 8px; margin-top: 8px; }
.barra-linha { display: grid; grid-template-columns: minmax(70px, 140px) 1fr minmax(110px, auto); gap: 12px; align-items: center; font-size: 14px; }
.barra-trilho { position: relative; height: 14px; }
.barra-trilho::before { content: ""; position: absolute; left: 50%; top: -4px; bottom: -4px; width: 1px; background: var(--eixo); }
.barra-trilho span { position: absolute; top: 0; height: 100%; }
.barra-trilho span.pos { left: 50%; background: rgb(var(--pos-rgb)); border-radius: 0 4px 4px 0; }
.barra-trilho span.neg { right: 50%; background: rgb(var(--neg-rgb)); border-radius: 4px 0 0 4px; }
.barra-valor { text-align: right; font-variant-numeric: tabular-nums; }
table.correlacao td { min-width: 56px; }
.cabeca-par .selo { align-self: center; }
@media (max-width: 560px) { .barra-linha { grid-template-columns: 1fr auto; } .barra-trilho { grid-column: 1 / -1; grid-row: 2; } }
"""


def gerar_relatorio(info, ideias, por_ideia, cart, so, obs, correlacao, regras, caminho):
    """Monta o HTML completo e grava em `caminho`. Devolve o caminho."""
    varias = len(ideias) > 1
    ts = cart["timestamps"]
    so_v = info["sozinha_na_linha"]
    dados = {"_meta": {"intradiario": True}, "CARTEIRA": {
        "pat": _dados_linhas(ts, [("Buy & hold das mesmas moedas", COR_BH, cart["buy_hold"], False),
                                  (info["nome_sozinha"], COR_SOZINHA, so_v, False),
                                  ("Carteira", COR_CARTEIRA, cart["patrimonio"], False)], "moeda"),
        "queda": _dados_linhas(ts, [("Buy & hold das mesmas moedas", COR_BH, queda_do_topo(cart["buy_hold"]), False),
                                    (info["nome_sozinha"], COR_SOZINHA, queda_do_topo(so_v), False),
                                    ("Carteira", COR_CARTEIRA, queda_do_topo(cart["patrimonio"]), True)],
                               "pct", topo_zero=True, altura=210),
    }}
    ids_por_ideia, secoes, nomes, nav_fatias = [], [], [], []
    k_fatia = 0
    for k, resultados in enumerate(por_ideia, 1):
        ids = []
        for r in resultados:
            k_fatia += 1
            pid = f"M{k_fatia}"
            ids.append(pid)
            nome = _nome_fatia(r, varias, k)
            nomes.append(nome)
            dados[pid] = _dados_curvas(r["res"].timestamps, r["res"].patrimonio, r["res"].buy_hold)
            secoes.append(_secao_fatia(pid, r, regras, cart["contribuicoes"][k_fatia - 1], cart["capital_por_fatia"], nome))
            nav_fatias.append(f'<a href="#{pid}">{e(nome)}</a>')
        ids_por_ideia.append(ids)
    matriz, media, media_bh = correlacao
    secao_corr = _secao_correlacao(nomes, matriz, media, media_bh)
    nav = ('<a href="#resumo">Resumo</a><a href="#ideias">Ideias</a><a href="#moedas">Moedas</a><a href="#meses">Meses</a>'
           + ('<a href="#correlacao">Correlação</a>' if secao_corr else "") + "".join(nav_fatias)
           + '<a href="#glossario">Como ler</a>')
    config = "".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in info["resumo_config"])
    glossario = "".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in GLOSSARIO)
    json_dados = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(info["titulo"])}</title>
<style>{CSS}{CSS_EXTRA}</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">Robô cripto · Etapa 4 · montar a carteira</p>
    <h1>{e(info["titulo"])}</h1>
    <p class="subtitulo">{e(info["subtitulo"])}</p>
    <dl class="config">{config}</dl>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo">{nav}</div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    {_selo("atencao", "Atenção")}
    <p>{e(info["aviso"])}</p>
  </section>
  {_secao_resumo(info, cart, so, obs)}
  {_secao_ideias(ideias, info["limite"])}
  {_secao_moedas(ideias, por_ideia, cart, ids_por_ideia)}
  {_secao_meses(cart)}
  {secao_corr}
  {"".join(secoes)}
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como ler este relatório</h2>
    <dl class="glossario">{glossario}</dl>
  </section>
</main>
<footer class="conteudo rodape">{e(info["rodape"])}</footer>
<script type="application/json" id="dados-graficos">{json_dados}</script>
<script>{JS}</script>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho
