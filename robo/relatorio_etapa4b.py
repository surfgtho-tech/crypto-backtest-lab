"""
Relatório da etapa 4b (filtros de sentimento e macro) em HTML: um arquivo só, abre em qualquer navegador.
"""

import html
import json

import numpy as np
import pandas as pd

from .carteira import no_mesmo_tempo
from .contexto import FONTES, em_ms
from .filtros import CRITERIOS, motivos
from .formato import data_br, moeda, num, pct
from .relatorio import CSS, JS, MESES, SELOS, _dados_linhas, _figura, _legenda, _tabela
from .relatorio_etapa4 import _kpi, _selo

e = html.escape

# a cor segue o filtro, não a posição: se um filtro ficar de fora, os outros não mudam de cor
CORES = {"ganancia": "--serie-1", "medo": "--serie-2", "btc": "--serie-3", "nasdaq": "--serie-4"}
COR_SEM_FILTRO = "--serie-neutra"
NOMES_SERIES = {"medo_ganancia": "Medo e Ganância", "btc": "Bitcoin (USDT)", "nasdaq": "Nasdaq"}


def _veredito(t, com_motivo=False):
    if t["passou"]:
        return _selo("bom", "Passou")
    motivo = '<div class="motivo">' + e(", ".join(motivos(t))) + "</div>" if com_motivo else ""
    return _selo("ruim", "Reprovado") + motivo


def _de_para(a, b, casas=2):
    return f"{num(a, casas)} → {num(b, casas)}"


def _explicacao(chave, t, base, limite, quantos):
    if chave == "ajuda_no_treino":
        a, b = base["treino"]["resumo"]["nota"], t["treino"]["resumo"]["nota"]
        if t["sinais_cancelados"]["treino"] == 0:
            return f"No treino, ele não cancelou nenhuma compra: a nota ficou igual ({num(a, 2)})."
        return f"No treino, a nota da carteira foi de {num(a, 2)} para {num(b, 2)}."
    if chave == "ajuda_no_guardado":
        a, b = base["guardado"]["resumo"]["nota"], t["guardado"]["resumo"]["nota"]
        if t["sinais_cancelados"]["guardado"] == 0:
            return f"No período guardado, ele não cancelou nenhuma compra: a nota ficou igual ({num(a, 2)})."
        return f"No período guardado, a nota da carteira foi de {num(a, 2)} para {num(b, 2)}."
    if t["acaso"] is None:
        return "Não deu para comparar com os filtros de mentira (poucos dias no período guardado)."
    return (f"Ganhou de {pct(t['acaso'], 0, sinal=False)} dos {len(t['mentiras'])} filtros de mentira "
            f"(o mesmo filtro deslocado no tempo); precisava de {pct(limite, 0, sinal=False)}.")


def observacoes(base, testados, limite):
    obs = []
    for t in testados:
        nome = t["filtro"]["nome"]
        c = t["checks"]
        if t["passou"]:
            obs.append(("bom", f"{nome}: melhorou a carteira no treino e no período guardado, e ganhou de "
                               f"{pct(t['acaso'], 0, sinal=False)} dos filtros de mentira."))
        elif t["sinais_cancelados"]["guardado"] == 0 and t["sinais_cancelados"]["treino"] == 0:
            obs.append(("atencao", f"{nome}: não cancelou nenhuma compra, então não mudou nada."))
        elif c["ajuda_no_treino"] and c["ajuda_no_guardado"]:
            obs.append(("atencao", f"{nome}: melhorou no treino e no guardado, mas só ganhou de "
                                   f"{pct(t['acaso'], 0, sinal=False)} dos filtros de mentira (precisava de "
                                   f"{pct(limite, 0, sinal=False)}). A melhora pode ter sido sorte de calendário."))
        elif c["ajuda_no_treino"] and not c["ajuda_no_guardado"]:
            obs.append(("ruim", f"{nome}: ajudou no treino, mas piorou no período guardado. É o retrato de um filtro "
                                "que só parece bom olhando para trás."))
        else:
            obs.append(("ruim", f"{nome}: {', '.join(motivos(t))}."))
    if any(t["passou"] for t in testados) and len(testados) > 1:
        obs.append(("atencao", f"Com {len(testados)} filtros testados, um pode passar por sorte. Por isso a etapa 5 "
                               "confere de novo, com dados que ainda não existem."))
    return obs


def _tabela_fim_de_mes(ts, series):
    """Valor de cada linha no fim de cada mês. series: [(nome, valores)]."""
    indice = pd.to_datetime(np.asarray(ts, dtype=np.int64), unit="ms", utc=True)
    quadro = pd.DataFrame({k: np.asarray(v, dtype=float) for k, (_, v) in enumerate(series)}, index=indice)
    fim = quadro.groupby([quadro.index.year, quadro.index.month]).last()
    linhas = [[f"{MESES[m - 1]}/{a}"] + [moeda(v) for v in valores] for (a, m), valores in fim.iterrows()]
    return _tabela(["Fim do mês"] + [f"{nome} (USDT)" for nome, _ in series], linhas)


def _curvas(periodo, base, testados):
    """Dados, legenda e tabela de 'quanto a carteira valeria' com cada filtro, num período."""
    ts = base[periodo]["timestamps"]
    series = [("Sem filtro", COR_SEM_FILTRO, base[periodo]["patrimonio"], False)]
    for t in testados:
        # na mesma linha do tempo da carteira sem filtro
        valores = no_mesmo_tempo(t[periodo]["timestamps"], t[periodo]["patrimonio"], ts,
                                 base[periodo]["resumo"]["capital_inicial"])
        series.append((t["filtro"]["nome"], CORES[t["filtro"]["id"]], valores, False))
    dados = _dados_linhas(ts, series, "moeda")
    leg = _legenda([(cor, nome, "linha") for nome, cor, _, _ in series])  # na ordem da tabela do resumo
    tabela = _tabela_fim_de_mes(ts, [(nome, v) for nome, _, v, _ in series])
    return dados, leg, tabela


def _linha_resumo(nome, cor, dias, treino, guardado, acaso, veredito, destaque=False):
    chave = f'<span class="chave" style="background:var({cor})" aria-hidden="true"></span>'
    celulas = [dias, num(treino["nota"], 2), num(guardado["nota"], 2), pct(guardado["retorno"]),
               pct(guardado["queda_maxima"]), acaso]
    classe = ' class="destaque"' if destaque else ""
    return (f"<tr{classe}><td>{chave}{e(nome)}</td>" + "".join(f"<td>{e(c)}</td>" for c in celulas)
            + f"<td>{veredito}</td></tr>")


def _secao_resumo(info, base, testados, escolhido, curvas):
    linhas = _linha_resumo("Sem filtro", COR_SEM_FILTRO, "—", base["treino"]["resumo"], base["guardado"]["resumo"],
                           "—", '<span class="motivo">referência</span>')
    for t in testados:
        linhas += _linha_resumo(t["filtro"]["nome"], CORES[t["filtro"]["id"]], pct(t["dias_bloqueados"], 0, sinal=False),
                                t["treino"]["resumo"], t["guardado"]["resumo"], pct(t["acaso"], 0, sinal=False),
                                _veredito(t, com_motivo=True), destaque=escolhido is t)
    cab = ["", "Dias sem poder comprar", "Nota no treino", "Nota no guardado", "Resultado no guardado",
           "Queda máx. no guardado", "Filtros de mentira", "Veredito"]
    tabela = ('<div class="rolagem"><table class="filtros"><thead><tr>'
              + "".join(f'<th scope="col">{e(x)}</th>' for x in cab) + f"</tr></thead><tbody>{linhas}</tbody></table></div>")
    itens = "".join(f"<li>{_selo(tipo, SELOS[tipo][1])}<span>{e(texto)}</span></li>"
                    for tipo, texto in observacoes(base, testados, info["limite"]))
    _, leg, tab_g = curvas["guardado"]
    _, _, tab_t = curvas["treino"]
    capital = moeda(base["guardado"]["resumo"]["capital_inicial"], 0)
    fig_g = _figura("linhas", "CARTEIRA", "A carteira no período guardado, com cada filtro",
                    f"Começando com {capital} USDT. O período que a etapa 3 usou para filtrar as candidatas.", leg,
                    tab_g, "Ver como tabela (fim de cada mês)", parte="guardado")
    fig_t = _figura("linhas", "CARTEIRA", "A carteira no treino, com cada filtro",
                    f"Começando com {capital} USDT. O período em que a etapa 2 escolheu os números da regra.", leg,
                    tab_t, "Ver como tabela (fim de cada mês)", parte="treino")
    if escolhido:
        heroi = f"""<div class="heroi-rotulo">Filtro escolhido para a etapa 5</div>
    <div class="heroi-valor heroi-texto">{e(escolhido["filtro"]["nome"])}</div>
    <div class="heroi-detalhe">{e(escolhido["filtro"]["regra"])}</div>"""
    else:
        heroi = """<div class="heroi-rotulo">Filtro escolhido para a etapa 5</div>
    <div class="heroi-valor heroi-texto">Nenhum</div>
    <div class="heroi-detalhe">Nenhum filtro passou nos três testes. A etapa 5 vai rodar a regra sem filtro.</div>"""
    return f"""
<section class="cartao" id="resumo" aria-labelledby="t-resumo">
  <h2 id="t-resumo">Resumo</h2>
  <div class="heroi">{heroi}</div>
  {tabela}
  <p class="nota"><b>Nota</b> = resultado por ano ÷ queda máxima da carteira, como nas outras etapas.
    <b>Dias sem poder comprar</b> = quantos dias do período guardado o filtro bloqueou.
    Para passar, o filtro precisa melhorar a nota no treino <b>e</b> no guardado, e ganhar de
    {e(pct(info["limite"], 0, sinal=False))} dos filtros de mentira.</p>
  <ul class="obs">{itens}</ul>
  {fig_g}
  {fig_t}
</section>"""


def _tabela_moedas(t, base_fatias):
    varias_ideias = len({r["cand"].get("ideia") for r in base_fatias}) > 1
    linhas = []
    for sem, com in zip(base_fatias, t["por_fatia_guardado"]):
        ms, mc = sem["m"], com["m"]
        nome = com["cand"]["par"] + (f" · ideia {com['cand'].get('ideia')}" if varias_ideias else "")
        linhas.append([nome, f"{pct(ms['retorno'])} → {pct(mc['retorno'])}",
                       f"{pct(ms['queda_maxima'])} → {pct(mc['queda_maxima'])}",
                       f"{ms['operacoes']} → {mc['operacoes']}"])
    return _tabela(["Par", "Resultado (sem → com filtro)", "Queda máx. (sem → com)", "Operações (sem → com)"], linhas,
                   "moedas-filtro")


def _secao_filtro(fid, t, base, base_fatias, info):
    f = t["filtro"]
    checks = "".join(
        f'<li>{_selo("bom" if ok else "ruim", rotulo)}<span>{e(_explicacao(chave, t, base, info["limite"], info["quantos"]))}'
        "</span></li>" for chave, rotulo in CRITERIOS for ok in [t["checks"][chave]])
    g, b = t["guardado"]["resumo"], base["guardado"]["resumo"]
    kpis = "".join([
        _kpi("Dias sem poder comprar", pct(t["dias_bloqueados"], 0, sinal=False), "no período guardado"),
        _kpi("Sinais de compra cancelados", f"{t['sinais_cancelados']['guardado']} no guardado",
             f"{t['sinais_cancelados']['treino']} no treino"),
        _kpi("Resultado no guardado", pct(g["retorno"]), f"sem filtro: {pct(b['retorno'])}"),
        _kpi("Queda máxima no guardado", pct(g["queda_maxima"]), f"sem filtro: {pct(b['queda_maxima'])}"),
    ])
    p = t["permissao"]
    serie = f["serie"]
    if "media" in f:
        referencia = f"Média de {f['media']} {'pregões' if serie == 'nasdaq' else 'dias'}"
    else:
        referencia = f"Limite ({num(f.get('acima_de', f.get('abaixo_de')), 0)})"
    leg = _legenda([("--serie-1", NOMES_SERIES[serie], "linha"), (COR_SEM_FILTRO, referencia, "linha")])
    fonte = {"medo_ganancia": FONTES["medo_ganancia"][0], "nasdaq": FONTES["nasdaq"][0]}.get(serie, "corretora")
    figura = _figura("linhas", fid, f"Como o filtro via o mercado: {NOMES_SERIES[serie]}",
                     f"Um valor por dia (fonte: {fonte}). O valor de um dia só vale a partir da meia-noite (UTC) do dia "
                     "seguinte, para o robô não usar nada que ainda não existia.", leg, parte="contexto")
    return f"""
<section class="cartao par" id="{fid}" aria-labelledby="t-{fid}">
  <div class="cabeca-par">
    <h2 id="t-{fid}">{e(f["nome"])}</h2>
    {_veredito(t)}
  </div>
  <p>{e(f["regra"])} A venda continua igual: o filtro só pode cancelar uma compra, nunca criar uma.</p>
  <ul class="obs">{checks}</ul>
  <div class="kpis">{kpis}</div>
  <h3 class="titulo-tabela">Cada moeda no período guardado</h3>
  {_tabela_moedas(t, base_fatias)}
  {figura}
  <p class="nota">{e(_resumo_dias(p))}</p>
</section>"""


def _resumo_dias(p):
    ativos = p["ativo"].to_numpy(dtype=bool)
    if not ativos.any():
        return "O filtro ainda não tinha dias suficientes para funcionar."
    primeiro = p["data"][ativos].iloc[0]
    return (f"Dados de {data_br(int(em_ms([p['data'].iloc[0]])[0]))} a {data_br(int(em_ms([p['data'].iloc[-1]])[0]))}; "
            f"o filtro funciona a partir de {data_br(int(em_ms([primeiro])[0]))}.")


GLOSSARIO = [
    ("Filtro", "Um freio que pode cancelar uma compra quando o mercado lá fora não ajuda. Nunca cria uma compra "
               "e não mexe na venda."),
    ("Medo e Ganância", "Índice diário de 0 a 100 da alternative.me, feito com volatilidade, volume, redes sociais e "
                        "outras medidas do mercado cripto. Perto de 0 = medo; perto de 100 = ganância."),
    ("Nasdaq", "A bolsa americana de tecnologia. O fechamento de cada pregão vem do FRED, a base de dados do "
               "Federal Reserve de St. Louis."),
    ("Média de 200 dias", "A média dos últimos 200 fechamentos. Acima dela, o mercado é considerado em alta."),
    ("Sem olhar o futuro", "O valor de um dia só vale a partir da meia-noite (UTC) do dia seguinte. A Nasdaq fecha à "
                           "noite e o índice de Medo e Ganância sai uma vez por dia, então o robô sempre usa o dia anterior."),
    ("Filtro de mentira", "O mesmo filtro deslocado no tempo dentro do período guardado: bloqueia a mesma quantidade de "
                          "dias, só que nos dias errados. Se o filtro de verdade não ganha deles, foi sorte de calendário."),
    ("Nota", "Resultado por ano ÷ queda máxima da carteira, igual às outras etapas."),
    ("Sinais de compra cancelados", "Quantas vezes a regra quis comprar num dia bloqueado. Nem todo sinal viraria "
                                    "compra: às vezes o robô já estava comprado."),
]

CSS_EXTRA = """
table.filtros :is(th, td):first-child, table.filtros :is(th, td):last-child { text-align: left; }
table.filtros th { white-space: normal; vertical-align: bottom; }
table.filtros td:first-child { white-space: normal; min-width: 180px; }
table.filtros .chave { display: inline-block; width: 14px; height: 2px; border-radius: 2px; vertical-align: middle; margin-right: 8px; }
table.filtros tr.destaque td:first-child { font-weight: 600; }
table.moedas-filtro :is(th, td):first-child { text-align: left; }
.motivo { color: var(--texto-2); font-size: 12px; margin-top: 3px; white-space: normal; min-width: 120px; }
.heroi-texto { font-size: clamp(26px, 4vw, 40px); line-height: 1.15; }
.cabeca-par .selo { align-self: center; }
"""


def gerar_relatorio(info, base, testados, escolhido, fatias, series, caminho):
    curvas = {periodo: _curvas(periodo, base, testados) for periodo in ("guardado", "treino")}
    dados = {"_meta": {"intradiario": True}, "CARTEIRA": {periodo: c[0] for periodo, c in curvas.items()}}
    secoes, nav = [], []
    base_fatias = base["por_fatia"]["guardado"]
    for k, t in enumerate(testados, 1):
        fid = f"F{k}"
        p = t["permissao"]
        ts = em_ms(p["data"])
        dados[fid] = {"contexto": _dados_linhas(ts, [("Referência", COR_SEM_FILTRO, p["referencia"].to_numpy(dtype=float), False),
                                                     (NOMES_SERIES[t["filtro"]["serie"]], "--serie-1",
                                                      p["valor"].to_numpy(dtype=float), False)], "numero", altura=220,
                                               faixa=(0, 100) if t["filtro"]["serie"] == "medo_ganancia" else None)}
        secoes.append(_secao_filtro(fid, t, base, base_fatias, info))
        nav.append(f'<a href="#{fid}">{e(t["filtro"]["nome"])}</a>')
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
    <p class="sobretitulo">Robô cripto · Etapa 4b · filtros de sentimento e macro</p>
    <h1>{e(info["titulo"])}</h1>
    <p class="subtitulo">{e(info["subtitulo"])}</p>
    <dl class="config">{config}</dl>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo"><a href="#resumo">Resumo</a>{"".join(nav)}<a href="#glossario">Como ler</a></div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    {_selo("atencao", "Atenção")}
    <p>{e(info["aviso"])}</p>
  </section>
  {_secao_resumo(info, base, testados, escolhido, curvas)}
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

