"""
Relatório da etapa 2 (mineração) em HTML: um arquivo só, abre em qualquer navegador.
"""

import html
import json

from .formato import data_br, num, pct
from .relatorio import CSS, SELOS

e = html.escape


def _selo(tipo, rotulo):
    icone = SELOS[tipo][0]
    return (f'<span class="selo selo-{tipo}"><span class="icone" aria-hidden="true">{icone}</span>'
            f"{e(rotulo)}</span>")


def _tabela(cabecalho, linhas, classe=""):
    """linhas: listas de células já em HTML."""
    cab = "".join(f'<th scope="col">{e(c)}</th>' for c in cabecalho)
    corpo = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in linha) + "</tr>" for linha in linhas)
    return f'<div class="rolagem"><table class="{classe}"><thead><tr>{cab}</tr></thead><tbody>{corpo}</tbody></table></div>'


def _nota(x):
    return e(num(x, 2))


# ---------------------------------------------------------------- seções

def _secao_resumo(tabela, resumo):
    validas = tabela[~tabela["poucas_operacoes"]]
    acima = int(resumo["acima_do_bh"].sum())
    linhas = []
    for _, r in resumo.iterrows():
        linhas.append([
            e(r["par"]), e(r["timeframe"]), str(r["combinacoes"]), str(r["poucas_operacoes"]),
            str(r["lucraram"]), str(r["acima_do_bh"]), _nota(r["melhor_nota"]), _nota(r["nota_bh"]),
            e(pct(r["retorno_bh"])),
        ])
    cab = ["Par", "Velas", "Testadas", "Poucas operações", "Lucraram", "Nota acima do buy & hold",
           "Melhor nota", "Nota do buy & hold", "Buy & hold no treino"]
    return f"""
<section class="cartao" id="resumo" aria-labelledby="t-resumo">
  <h2 id="t-resumo">Resumo</h2>
  <div class="heroi">
    <div class="heroi-rotulo">Combinações com nota melhor que a do buy &amp; hold no treino</div>
    <div class="heroi-valor">{num(acima, 0)} de {num(len(validas), 0)}</div>
    <div class="heroi-detalhe">{e(pct(acima / len(validas) if len(validas) else 0, sinal=False))} das combinações com
      operações suficientes · {num(int((validas["retorno"] > 0).sum()), 0)} lucraram ·
      {num(int(tabela["poucas_operacoes"].sum()), 0)} descartadas por terem poucas operações</div>
  </div>
  {_tabela(cab, linhas, "conjuntos")}
</section>"""


def _secao_candidatas(candidatas, arquivo):
    linhas = []
    for k, (_, r) in enumerate(candidatas.iterrows(), 1):
        linhas.append([
            str(k), e(r["par"]), e(r["timeframe"]), f'<span class="texto">{e(r["descricao"])}</span>',
            f"<b>{_nota(r['nota_robusta'])}</b>", _nota(r["nota"]), _nota(r["nota_bh"]),
            e(pct(r["retorno"])), e(pct(r["retorno_bh"])), e(pct(r["queda_maxima"])), str(int(r["operacoes"])),
        ])
    cab = ["Nº", "Par", "Velas", "Estratégia", "Nota robusta", "Nota", "Nota do buy & hold",
           "Resultado", "Buy & hold", "Queda máx.", "Operações"]
    corpo = _tabela(cab, linhas, "candidatas") if linhas else (
        '<p class="nota">Nenhuma combinação teve nota robusta positiva. Isso também é um resultado: '
        "nenhuma das estratégias testadas mostrou uma vantagem consistente no treino.</p>")
    return f"""
<section class="cartao" id="candidatas" aria-labelledby="t-candidatas">
  <h2 id="t-candidatas">Candidatas para a etapa 3</h2>
  <p class="nota">As {len(candidatas)} melhores pela <b>nota robusta</b> (a nota da combinação junto com a das vizinhas),
    com no máximo 3 de um mesmo par e 2 do mesmo tipo de estratégia. Elas ficam salvas em <code>{e(arquivo)}</code>, e a etapa 3 vai testá-las no período guardado.</p>
  {corpo}
</section>"""


def _secao_ranking(tabela, quantas=20):
    top = tabela[~tabela["poucas_operacoes"]].sort_values("nota", ascending=False).head(quantas)
    linhas = []
    for k, (_, r) in enumerate(top.iterrows(), 1):
        alerta = _selo("atencao", "Pico isolado") if r["pico_isolado"] else _selo("bom", "Vizinhas boas")
        linhas.append([
            str(k), e(r["par"]), e(r["timeframe"]), f'<span class="texto">{e(r["descricao"])}</span>',
            f"<b>{_nota(r['nota'])}</b>", _nota(r["nota_robusta"]), alerta,
            e(pct(r["retorno"])), e(pct(r["queda_maxima"])), str(int(r["operacoes"])),
        ])
    cab = ["Nº", "Par", "Velas", "Estratégia", "Nota", "Nota robusta", "Vizinhas", "Resultado",
           "Queda máx.", "Operações"]
    return f"""
<section class="cartao" id="ranking" aria-labelledby="t-ranking">
  <h2 id="t-ranking">As {len(top)} maiores notas, sem filtro nenhum</h2>
  <p class="nota">É aqui que mora a armadilha: as maiores notas muitas vezes são <b>picos isolados</b>, combinações boas
    cercadas de vizinhas ruins. É bem provável que isso tenha sido sorte, e por isso elas não viram candidatas.</p>
  {_tabela(cab, linhas, "ranking")}
</section>"""


def _celula_mapa(linha, nota_bh, destaque):
    if linha is None:
        return '<td class="vazio"></td>'
    classe_extra = " escolhida" if destaque else ""
    if linha["poucas_operacoes"]:
        return f'<td class="vazio{classe_extra}">poucas</td>'
    valor = linha["nota"]
    diferenca = valor - (nota_bh or 0)
    if abs(diferenca) < 0.05:
        return f'<td class="zero{classe_extra}">{_nota(valor)}</td>'
    alfa = min(abs(diferenca) / 1.0, 1) * 0.5 + 0.12
    classe = "pos" if diferenca > 0 else "neg"
    return f'<td class="{classe}{classe_extra}" style="--a:{alfa:.2f}">{_nota(valor)}</td>'


def _mapa_do_par(tabela, par, busca):
    """Mapa de calor das médias (rápida × lenta) no melhor filtro/stop/vela do par."""
    grade = busca.get("cruzamento_medias")
    medias = tabela[(tabela["par"] == par) & (tabela["familia"] == "cruzamento_medias")]
    if grade is None or medias.empty:
        return ""
    validas = medias[~medias["poucas_operacoes"]]
    # a vela com mais combinações válidas mostra melhor o "terreno"; dentro dela, a melhor combinação
    contagem = validas["timeframe"].value_counts()
    timeframe = contagem.idxmax() if len(contagem) else medias["timeframe"].iloc[0]
    base = validas[validas["timeframe"] == timeframe]
    base = base if len(base) else medias[medias["timeframe"] == timeframe]
    melhor = base.sort_values(["nota_robusta", "nota"], ascending=False, na_position="last").iloc[0]
    params_melhor = json.loads(melhor["parametros"])
    fixos = {k: v for k, v in params_melhor.items() if k not in ("media_rapida", "media_lenta")}
    recorte = medias[medias["timeframe"] == timeframe]
    por_posicao = {}
    for _, linha in recorte.iterrows():
        p = json.loads(linha["parametros"])
        if all(p.get(k) == v for k, v in fixos.items()):
            por_posicao[(p["media_rapida"], p["media_lenta"])] = linha
    nota_bh = recorte["nota_bh"].iloc[0]
    cab = "".join(f'<th scope="col">{v}</th>' for v in grade["media_lenta"])
    corpo = []
    for rapida in grade["media_rapida"]:
        celulas = "".join(
            _celula_mapa(por_posicao.get((rapida, lenta)), nota_bh,
                         (rapida, lenta) == (params_melhor["media_rapida"], params_melhor["media_lenta"]))
            for lenta in grade["media_lenta"])
        corpo.append(f'<tr><th scope="row">{rapida}</th>{celulas}</tr>')
    filtro = fixos.get("filtro_tendencia") or 0
    stop = fixos.get("stop_loss") or 0
    detalhe = (f"velas de {melhor['timeframe']} · {'filtro de tendência ' + str(filtro) if filtro else 'sem filtro'} · "
               f"{'stop ' + pct(stop, 0, sinal=False) if stop else 'sem stop'} · nota do buy &amp; hold: {num(nota_bh, 2)}")
    return f"""
  <figure class="mapa">
    <figcaption><h3>{e(par)}</h3><p>{detalhe}. A célula com borda é a melhor combinação de médias desse par.</p></figcaption>
    <div class="rolagem"><table class="calor mapa-tabela">
      <thead><tr><th scope="col">rápida ↓ · lenta →</th>{cab}</tr></thead>
      <tbody>{"".join(corpo)}</tbody>
    </table></div>
  </figure>"""


def _secao_mapas(tabela, busca, pares):
    mapas = "".join(_mapa_do_par(tabela, par, busca) for par in pares)
    if not mapas:
        return ""
    return f"""
<section class="cartao" id="mapas" aria-labelledby="t-mapas">
  <h2 id="t-mapas">Mapas das médias: o terreno em volta das melhores</h2>
  <p class="nota">Cada quadrado é uma combinação de média rápida (linha) e média lenta (coluna), com a nota no treino.
    Azul = nota melhor que a do buy &amp; hold; vermelho = pior; quanto mais forte, maior a diferença.
    Uma <b>região azul inteira</b> é bom sinal. Um <b>quadrado azul sozinho</b> no meio do vermelho é pico isolado.
    "poucas" = menos operações que o mínimo.</p>
  {mapas}
</section>"""


GLOSSARIO = [
    ("Período de treino", "O trecho do passado em que as combinações são testadas e comparadas."),
    ("Período guardado", "O trecho mais recente, que fica de fora de propósito. A etapa 3 usa ele como prova: "
                         "a estratégia nunca viu esses dados."),
    ("Nota", "Retorno por ano ÷ queda máxima. Nota 1 = rende por ano o mesmo tanto que chegou a cair. "
             "Negativa = perdeu dinheiro."),
    ("Nota do buy & hold", "A mesma conta para quem só comprou e segurou. É a régua para comparar."),
    ("Nota robusta", "A mediana da nota da combinação e das vizinhas (um passo acima ou abaixo em cada parâmetro). "
                     "Estratégia boa de verdade costuma ter vizinhas boas."),
    ("Pico isolado", "Nota alta cercada de notas ruins: quase sempre é sorte, não vantagem."),
    ("Poucas operações", "Menos operações que o mínimo do config.py: amostra pequena demais para confiar."),
    ("Cruzamento de médias", "Compra quando a média rápida cruza a lenta para cima; vende quando cruza para baixo."),
    ("Filtro de tendência", "Só deixa comprar se o preço estiver acima de uma média longa (ex.: 200 velas)."),
    ("Rompimento", "Compra quando o preço fecha acima da máxima das últimas N velas; vende abaixo da mínima de M velas."),
    ("RSI", "Índice de 0 a 100 que mede a força das últimas altas contra as últimas quedas. "
            "A reversão pelo RSI compra quando ele está baixo e vende quando ele volta a subir."),
]

CSS_EXTRA = """
code { font-size: 12.5px; background: var(--zero); padding: 1px 5px; border-radius: 4px; }
table.candidatas th, table.candidatas td, table.ranking th, table.ranking td { padding: 7px 7px; }
table.candidatas th, table.ranking th { white-space: normal; vertical-align: bottom; }
table.candidatas td:nth-child(4), table.ranking td:nth-child(4) { white-space: normal; min-width: 190px; }
table.candidatas :is(th, td):nth-child(-n+4), table.ranking :is(th, td):nth-child(-n+4),
table.ranking :is(th, td):nth-child(7) { text-align: left; }
figure.mapa { margin: 18px 0 0; }
figure.mapa figcaption p { margin: 2px 0 8px; color: var(--texto-2); font-size: 13px; }
table.mapa-tabela { width: auto; }
table.mapa-tabela th[scope="col"] { min-width: 52px; }
table.mapa-tabela thead th:first-child { text-align: left; white-space: nowrap; }
table.calor td.escolhida { outline: 2px solid var(--texto); outline-offset: -2px; font-weight: 600; }
"""


def gerar_relatorio(tabela, resumo, candidatas, info, busca, caminho):
    pares = list(dict.fromkeys(tabela["par"]))
    config = "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in info["resumo_config"])
    glossario = "".join(f"<div><dt>{e(k)}</dt><dd>{e(v)}</dd></div>" for k, v in GLOSSARIO)
    nav = ('<a href="#resumo">Resumo</a><a href="#candidatas">Candidatas</a><a href="#ranking">Ranking</a>'
           + ('<a href="#mapas">Mapas</a>' if "cruzamento_medias" in busca else "")
           + '<a href="#glossario">Como ler</a>')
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
    <p class="sobretitulo">Robô cripto · Etapa 2 · minerar estratégias</p>
    <h1>{e(info["titulo"])}</h1>
    <p class="subtitulo">Só com o período de treino. O período guardado fica para a etapa 3: ninguém olhou para ele ainda.</p>
    <dl class="config">{config}</dl>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo">{nav}</div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    {_selo("atencao", "Atenção")}
    <p>A combinação que foi melhor no passado quase sempre é a que teve mais sorte. Por isso nenhuma daqui deve
    ir para dinheiro de verdade antes de passar na etapa 3, testada no período guardado.</p>
  </section>
  {_secao_resumo(tabela, resumo)}
  {_secao_candidatas(candidatas, info["arquivo_candidatas"])}
  {_secao_ranking(tabela)}
  {_secao_mapas(tabela, busca, pares)}
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como ler este relatório</h2>
    <dl class="glossario">{glossario}</dl>
  </section>
</main>
<footer class="conteudo rodape">{e(info["rodape"])}</footer>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho


def periodo_texto(inicio_ms, fim_ms):
    return f"{data_br(inicio_ms)} a {data_br(fim_ms)}"
