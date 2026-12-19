"""
Relatório da etapa 3 (o funil) em HTML: um arquivo só, abre em qualquer navegador.
"""

import html
import json

from .formato import data_br, num, pct
from .funil import CRITERIOS, motivos
from .relatorio import CSS, JS, SELOS, _dados_curvas, _figura, _legenda, _tabela_curvas, _tabela_operacoes

e = html.escape


def _selo(tipo, rotulo):
    return (f'<span class="selo selo-{tipo}"><span class="icone" aria-hidden="true">{SELOS[tipo][0]}</span>'
            f"{e(rotulo)}</span>")


def _veredito(r, com_motivo=False):
    if r["sobreviveu"]:
        return _selo("bom", "Sobreviveu")
    motivo = f'<div class="motivo">{e(", ".join(motivos(r)))}</div>' if com_motivo else ""
    return _selo("ruim", "Reprovada") + motivo


def _kpi(rotulo, valor, detalhe=""):
    return (f'<div class="kpi"><div class="rotulo">{e(rotulo)}</div>'
            f'<div class="valor">{e(valor)}</div><div class="detalhe">{e(detalhe)}</div></div>')


def _explicacao(chave, r, regras):
    m = r["m"]
    if chave == "lucrar":
        return f"Resultado no período guardado: {pct(m['retorno'])}."
    if chave == "ganhar_do_buy_hold":
        return f"Nota {num(r['nota'], 2)} contra {num(r['nota_bh'], 2)} do buy & hold ({pct(m['retorno_bh'])} no período)."
    if chave == "queda_maxima":
        return f"Queda máxima de {pct(m['queda_maxima'])}; o limite é {pct(-abs(regras['queda_maxima']), 0)}."
    if chave == "minimo_operacoes":
        return f"{m['operacoes']} operações; o mínimo é {regras['minimo_operacoes']}."
    if chave == "melhor_que_acaso":
        if r["acaso"] is None:
            return "Sem operações suficientes para comparar com robôs aleatórios."
        mediana = float(sorted(r["aleatorios"])[len(r["aleatorios"]) // 2])
        return (f"Ganhou de {pct(r['acaso'], 0, sinal=False)} dos {len(r['aleatorios'])} robôs aleatórios "
                f"(o robô aleatório típico fez {pct(mediana)}); o mínimo é {pct(regras['melhor_que_acaso'], 0, sinal=False)}.")
    return ""


def _secao_funil(etapas):
    total = etapas[0][1] or 1
    linhas = []
    for k, (nome, n) in enumerate(etapas):
        largura = max(n / total * 100, 0.8)
        prefixo = "" if k == 0 else "passaram em: "
        linhas.append(
            f'<div class="degrau"><div class="degrau-nome">{e(prefixo + nome.lower() if k else nome)}</div>'
            f'<div class="degrau-barra"><span style="width:{largura:.1f}%"></span></div>'
            f'<div class="degrau-n">{n}</div></div>')
    return f"""
<section class="cartao" id="funil" aria-labelledby="t-funil">
  <h2 id="t-funil">O funil</h2>
  <p class="nota">Os critérios são aplicados em ordem; cada linha mostra quantas candidatas continuam depois dele.</p>
  <div class="funil">{"".join(linhas)}</div>
</section>"""


def _secao_comparacao(resultados):
    linhas = []
    for k, r in enumerate(resultados, 1):
        c, m = r["candidata"], r["m"]
        linhas.append("<tr>" + "".join(f"<td>{x}</td>" for x in [
            f'<a href="#C{k}">{k}</a>', e(c["par"]), e(c["timeframe"]), e(c["descricao"]),
            e(num(r["nota_treino"], 2)), f"<b>{e(num(r['nota'], 2))}</b>",
            e(pct(r["nota_mantida"], 0, sinal=False) if r["nota_mantida"] is not None and r["nota_mantida"] >= 0 else "—"),
            e(pct(m["retorno"])), e(pct(m["retorno_bh"])), e(pct(m["queda_maxima"])), str(m["operacoes"]),
            e(pct(r["acaso"], 0, sinal=False)), _veredito(r, com_motivo=True),
        ]) + "</tr>")
    cab = ["Nº", "Par", "Velas", "Estratégia", "Nota no treino", "Nota no guardado", "Nota mantida",
           "Resultado", "Buy & hold", "Queda máx.", "Operações", "Acaso", "Veredito"]
    cabecalho = "".join(f'<th scope="col">{e(x)}</th>' for x in cab)
    return f"""
<section class="cartao" id="comparacao" aria-labelledby="t-comparacao">
  <h2 id="t-comparacao">Treino contra período guardado</h2>
  <p class="nota"><b>Nota mantida</b> = quanto da nota do treino sobrou nos dados novos (100% = igual ao treino).
    <b>Acaso</b> = de quantos robôs aleatórios ela ganhou. Resultado, buy &amp; hold, queda e operações são do período guardado.</p>
  <div class="rolagem"><table class="comparacao"><thead><tr>{cabecalho}</tr></thead><tbody>{"".join(linhas)}</tbody></table></div>
</section>"""


def _secao_candidata(k, r, regras):
    c, m = r["candidata"], r["m"]
    pid = f"C{k}"
    checks = "".join(
        f'<li>{_selo("bom" if ok else "ruim", nome)}<span>{e(_explicacao(chave, r, regras))}</span></li>'
        for chave, nome in CRITERIOS if chave in r["checks"] for ok in [r["checks"][chave]])
    kpis = "".join([
        _kpi("Resultado no guardado", pct(m["retorno"]), f"buy & hold: {pct(m['retorno_bh'])}"),
        _kpi("Nota no guardado", num(r["nota"], 2), f"no treino era {num(r['nota_treino'], 2)}"),
        _kpi("Queda máxima", pct(m["queda_maxima"]), f"buy & hold: {pct(m['queda_maxima_bh'])}"),
        _kpi("Operações", str(m["operacoes"]),
             f"acerto de {pct(m['acerto'], 0, sinal=False)}" if m["operacoes"] else "nenhuma"),
        _kpi("Robôs aleatórios", pct(r["acaso"], 0, sinal=False) if r["acaso"] is not None else "—",
             "de quantos ela ganhou"),
        _kpi("No treino", pct(c["treino"]["retorno"]), f"buy & hold: {pct(c['treino']['retorno_bh'])}"),
    ])
    leg = _legenda([("--serie-1", "Estratégia", "linha"), ("--serie-neutra", "Buy & hold", "linha")])
    capital = m["capital_inicial"]
    curva = _figura("patrimonio", pid, "Quanto a conta valeria no período guardado",
                    f"Começando com {num(capital, 0)} USDT na primeira vela que a estratégia nunca viu.", leg)
    queda = _figura("queda", pid, "Queda a partir do topo", "Quanto a conta estava abaixo do maior valor já atingido.", leg,
                    _tabela_curvas(r["res"].timestamps, r["res"].patrimonio, r["res"].buy_hold),
                    "Ver os dois gráficos acima como tabela (fim de cada mês)")
    operacoes = (f'<details class="lista-operacoes"><summary>Ver as operações no período guardado ({m["operacoes"]})</summary>'
                 f'{_tabela_operacoes(r["res"].operacoes)}</details>') if m["operacoes"] else ""
    return f"""
<section class="cartao par" id="{pid}" aria-labelledby="t-{pid}">
  <div class="cabeca-par">
    <h2 id="t-{pid}">#{k} {e(c["par"])} · {e(c["timeframe"])}</h2>
    {_veredito(r)}
    <span class="etiqueta">{e(c["descricao"])}</span>
  </div>
  <ul class="obs">{checks}</ul>
  <div class="kpis">{kpis}</div>
  {curva}
  {queda}
  {operacoes}
</section>"""


GLOSSARIO = [
    ("Período guardado", "Os dados depois do fim do treino. Nenhuma candidata foi escolhida olhando para eles, "
                         "então funcionam como uma prova surpresa."),
    ("Começar zerado", "A conta começa sem nenhuma posição na primeira vela do período guardado, como um robô ligado naquele dia."),
    ("Nota", "Retorno por ano ÷ queda máxima, igual à da etapa 2."),
    ("Nota mantida", "Nota no guardado ÷ nota no treino. Estratégia com vantagem de verdade mantém boa parte; "
                     "sorte costuma derreter."),
    ("Robôs aleatórios", "Robôs que fazem o mesmo número de operações, seguram o mesmo tempo e usam o mesmo stop, "
                         "mas compram em velas sorteadas. Servem para separar habilidade de mercado favorável."),
    ("Acaso", "De quantos robôs aleatórios a candidata ganhou. 50% = igual a comprar no chute."),
    ("Funil", "Os critérios em sequência: lucrar, ganhar do buy & hold, não cair demais, operar o suficiente e ganhar do acaso."),
    ("Sobrevivente", "Candidata que passou em todos os critérios. Vai para a etapa 4 (carteira), não para dinheiro de verdade."),
]

CSS_EXTRA = """
.funil { display: grid; gap: 8px; margin-top: 6px; }
.degrau { display: grid; grid-template-columns: minmax(150px, 280px) 1fr 40px; gap: 12px; align-items: center; }
.degrau-nome { font-size: 14px; }
.degrau-barra { height: 14px; background: var(--zero); border-radius: 4px; overflow: hidden; }
.degrau-barra span { display: block; height: 100%; background: var(--serie-1); border-radius: 4px; }
.degrau-n { font-weight: 600; font-variant-numeric: tabular-nums; text-align: right; }
table.comparacao th, table.comparacao td { padding: 7px 7px; }
table.comparacao th { white-space: normal; vertical-align: bottom; }
table.comparacao :is(th, td):nth-child(-n+4), table.comparacao :is(th, td):nth-child(13) { text-align: left; }
table.comparacao td:nth-child(4) { white-space: normal; min-width: 180px; }
.cabeca-par .selo { align-self: center; }
.motivo { color: var(--texto-2); font-size: 12px; margin-top: 3px; white-space: normal; min-width: 120px; }
@media (max-width: 560px) { .degrau { grid-template-columns: 1fr 34px; } .degrau-barra { grid-column: 1 / -1; grid-row: 2; } }
"""


def gerar_relatorio(resultados, etapas, info, regras, caminho):
    dados = {"_meta": {"intradiario": True}}
    for k, r in enumerate(resultados, 1):
        dados[f"C{k}"] = _dados_curvas(r["res"].timestamps, r["res"].patrimonio, r["res"].buy_hold)
    sobreviventes = sum(r["sobreviveu"] for r in resultados)
    if sobreviventes:
        aviso = ("Sobreviver ao funil é um bom sinal, não uma garantia. O próximo passo é a etapa 4 (carteira) e depois "
                 "o paper trading, com dinheiro de mentira, antes de qualquer centavo de verdade.")
    else:
        aviso = ("Nenhuma candidata passou no funil. Isso também é um resultado, e dos importantes: a vantagem que "
                 "elas mostraram no treino não se repetiu nos dados novos. Melhor não arriscar dinheiro nelas.")
    config = "".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in info["resumo_config"])
    nav = ('<a href="#funil">Funil</a><a href="#comparacao">Comparação</a>'
           + "".join(f'<a href="#C{k}">#{k} {e(r["candidata"]["par"].split("/")[0])}</a>'
                     for k, r in enumerate(resultados, 1))
           + '<a href="#glossario">Como ler</a>')
    secoes = "".join(_secao_candidata(k, r, regras) for k, r in enumerate(resultados, 1))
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
    <p class="sobretitulo">Robô cripto · Etapa 3 · re-testar no período guardado</p>
    <h1>{e(info["titulo"])}</h1>
    <p class="subtitulo">{e(info["subtitulo"])}</p>
    <dl class="config">{config}</dl>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo">{nav}</div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    {_selo("atencao", "Atenção")}
    <p>{e(aviso)}</p>
  </section>
  {_secao_funil(etapas)}
  {_secao_comparacao(resultados)}
  {secoes}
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


def periodo_texto(inicio_ms, fim_ms):
    return f"{data_br(inicio_ms)} a {data_br(fim_ms)}"
