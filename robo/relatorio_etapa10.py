"""Relatório dos disjuntores (etapa 10) em HTML: um arquivo só, abre em qualquer navegador."""

import html
import json
from datetime import datetime

import numpy as np

from .disjuntores import frase
from .formato import data_br, data_hora_pc, moeda, pct
from .relatorio import CSS, JS, _dados_linhas, _figura, _kpi, _legenda, _selo, _tabela

e = html.escape

CSS_EXTRA = """
table.t10-limites th:nth-child(1), table.t10-limites td:nth-child(1), table.t10-limites th:nth-child(4),
table.t10-limites td:nth-child(4), table.t10-eventos th, table.t10-eventos td, table.t10-historico th,
table.t10-historico td { text-align: left; white-space: normal; }
table.t10-comparacao td:nth-child(1), table.t10-comparacao th:nth-child(1),
table.t10-tamanhos td:nth-child(1), table.t10-tamanhos th:nth-child(1) { text-align: left; }
"""

GLOSSARIO = [
    ("Quando eles olham", "No fechamento de cada dia (00:00 UTC), como as estratégias da cesta. O que acontece no meio "
                          "do dia fica com os stops de cada estratégia."),
    ("Sem compras novas", "Nenhuma estratégia que está fora entra. Quem já está comprado segue com os stops e as saídas de "
                          "sempre, e pode trocar de moeda com o mesmo dinheiro: não entra dinheiro novo no mercado."),
    ("Perda do dia", "O dia fechou perdendo mais que o limite: sem compras novas no dia seguinte."),
    ("Perda da semana e do mês", "A semana (segunda a domingo) ou o mês já perde mais que o limite: sem compras novas "
                                 "até o fim dele, e pelo menos no dia seguinte."),
    ("Parada pela queda", "A conta caiu, desde o topo, mais que a queda de 1 em 20 anos do Monte Carlo (ou que o limite "
                          "da carteira, o que vier primeiro). Vende tudo e para. Só volta quando você religa (opção 10r)."),
    ("PARAR.txt", "A opção 10p cria esse arquivo na pasta do paper: tudo para na hora, até você religar."),
    ("Tamanho pela volatilidade", "Cada moeda vale o tamanho normal vezes o multiplicador: a volatilidade alvo dividida "
                                  "pela dos últimos 30 dias dela, entre o tamanho mínimo e 100%."),
]


def _situacao_card(estado):
    if estado is None:
        return (_selo("atencao", "Sem conta de mentira"), "Rode a etapa 5 (opção 5) para os disjuntores terem uma conta "
                                                          "para vigiar. O teste no histórico, abaixo, roda mesmo assim.")
    tipo = {"normal": "bom", "pausado": "atencao", "parado": "ruim"}[estado["situacao"]]
    rotulo = {"normal": "Normal", "pausado": "Sem compras novas", "parado": "Parado"}[estado["situacao"]]
    return _selo(tipo, rotulo), frase(estado)


def _secao_agora(estado):
    if estado is None or not estado.get("medidas"):
        return '<p class="nota">Ainda sem fechamento da conta de mentira para medir.</p>'
    med, lim = estado["medidas"], estado["limites"]
    kpis = "".join([
        _kpi("Fechamento", data_br(med["fechamento"]), f"conta: {moeda(med['valor'])} USDT"),
        _kpi("Dia", pct(med["dia"]), f"limite {pct(-lim['dia'])}"),
        _kpi("Semana", pct(med["semana"]), f"limite {pct(-lim['semana'])}"),
        _kpi("Mês", pct(med["mes"]), f"limite {pct(-lim['mes'])}"),
        _kpi("Queda desde o topo", pct(med["queda"]), f"para em {pct(-lim['queda'])}"),
    ])
    linhas = [[nome, pct(-lim[chave]), pct(med[chave]), "disparou" if med[chave] <= -lim[chave] else "ok"]
              for nome, chave in (("Perda do dia", "dia"), ("Perda da semana", "semana"), ("Perda do mês", "mes"),
                                  ("Queda desde o topo", "queda"))]
    tabela = _tabela(["Disjuntor", "Limite", "No último fechamento", "Situação"], linhas, "t10-limites")
    nota = f'<p class="nota">A queda que para tudo vem de: {e(estado["limite_de_onde"])}.</p>'
    historico = [[data_hora_pc(h["ms"]), h["texto"]] for h in reversed(estado.get("historico", [])[-15:])]
    hist = _tabela(["Quando", "O que mudou"], historico, "t10-historico") if historico else \
        '<p class="nota">Nenhum disjuntor disparou ainda.</p>'
    return f'<div class="kpis">{kpis}</div>{tabela}{nota}<h3>O que já mudou</h3>{hist}'


NOMES_CURVAS = ("Sem disjuntores", "Só pausas e tamanho", "Com tudo, e a parada")


def _secao_historico(sim, dados):
    sem, meio, com = sim["metricas_sem"], sim["metricas_sem_parada"], sim["metricas_com"]
    dias = sim["dias"]
    curvas = [sim["sem"], sim["sem_parada"], sim["com"]]
    iguais = bool(np.allclose(curvas[0], curvas[1], rtol=1e-12, atol=1e-12))  # uma linha esconderia a outra
    series = [(NOMES_CURVAS[0], "--serie-neutra", curvas[0] * 1000, False)]
    series += [] if iguais else [(NOMES_CURVAS[1], "--serie-2", curvas[1] * 1000, False)]
    series += [(NOMES_CURVAS[2], "--serie-1", curvas[2] * 1000, False)]
    if len(dias) >= 2:
        dados["DJ"] = {"sim": _dados_linhas(dias, series, "moeda")}
    leg = _legenda([(cor, nome, "linha") for nome, cor, _, _ in reversed(series)])
    passo = max(1, len(dias) // 60)
    linhas = [[data_br(int(t)), moeda(c * 1000), moeda(b * 1000), moeda(a * 1000)] for t, a, b, c in
              list(zip(dias, *curvas))[::passo]]
    tabela = _tabela(["Dia", f"{NOMES_CURVAS[2]} (USDT)", f"{NOMES_CURVAS[1]} (USDT)", f"{NOMES_CURVAS[0]} (USDT)"], linhas)
    figura = _figura("linhas", "DJ", "Quanto 1.000 USDT virariam, com e sem disjuntores",
                     f"{sim['de_quem'].capitalize()}, em partes iguais, com taxa e slippage.", leg, tabela,
                     "Ver como tabela", parte="sim") if len(dias) >= 2 else ""

    def linha(nome, f):
        return [nome, f(sem), f(meio), f(com)]

    comparacao = _tabela(["", *NOMES_CURVAS], [
        linha("Resultado", lambda x: pct(x["retorno"])),
        linha("Ao ano", lambda x: pct(x["retorno_ano"]) if x["retorno_ano"] is not None else "—"),
        linha("Queda máxima", lambda x: pct(x["queda_maxima"])),
        linha("Pior mês", lambda x: pct(x["pior_mes"]) if x["pior_mes"] is not None else "—"),
        ["Dias sem compras novas", "—", str(sim["dias_pausados_sem_parada"]), str(sim["dias_pausados"])],
        ["Parada pela queda", "—", "—", data_br(sim["parado_em"]) if sim["parado_em"] else "nenhuma"],
    ], "t10-comparacao")
    notas = [f"Neste histórico, “{NOMES_CURVAS[1]}” ficou igual a “{NOMES_CURVAS[0]}”: por isso o gráfico mostra só "
             "duas linhas."] if iguais else []
    if sim["tempo_comprado"] >= 0.9:
        notas.append(f"Estas estratégias ficam compradas em {pct(sim['tempo_comprado'], 0, sinal=False)} dos dias: as "
                     "pausas quase não mudam nada nelas, porque a pausa só barra a estratégia que está fora e ia entrar.")
    if sim["dias_menores"] == 0:
        notas.append("A volatilidade ficou abaixo do alvo o tempo todo: o tamanho pela volatilidade não precisou "
                     "diminuir nenhuma compra.")
    else:
        notas.append(f"O tamanho pela volatilidade diminuiu as compras em {sim['dias_menores']} dias (em média, "
                     f"{pct(sim['tamanho_medio'], 0, sinal=False)} do tamanho normal).")
    parada = "".join(f'<p class="nota">{e(x)}</p>' for x in notas)
    if sim["parado_em"]:
        parada += (f'<p class="nota">A parada pela queda teria desligado o robô em {e(data_br(sim["parado_em"]))}. Dali em '
                   "diante, a simulação fica parada, como o robô ficaria até você conferir o que aconteceu e religar. "
                   "Ela protege de uma vantagem que acabou; o preço é ficar de fora se o mercado voltar.</p>")
    eventos = [[data_br(x["dia"]), x["texto"]] for x in sim["eventos"][-40:]]
    lista = _tabela(["Dia", "O que aconteceu"], eventos, "t10-eventos") if eventos else \
        '<p class="nota">Nenhum disjuntor teria disparado nesse histórico.</p>'
    nomes = "; ".join(x["descricao"] for x in sim["estrategias"]) or "nenhuma (em caixa)"
    aviso = ('<p class="nota">As regras da campeã foram escolhidas olhando parte deste período: o teste mostra como os '
             'disjuntores agem, não prova lucro. Na simulação, o tamanho pela volatilidade vale para a carteira inteira, '
             'todo dia; ao vivo (etapa 11), cada moeda tem o próprio, conferido a cada fechamento.</p>')
    limites = sim["limites"]
    regra = (f"Limites: dia {pct(-limites['dia'])}, semana {pct(-limites['semana'])}, mês {pct(-limites['mes'])}, "
             f"parada em {pct(-limites['queda'])} ({sim['limite_de_onde']}).")
    return (f'<p>Estratégias: {e(nomes)}.</p><p class="nota">{e(regra)}</p>{figura}{comparacao}{parada}{aviso}'
            f"<h3>Os disparos</h3>{lista}")


def _secao_tamanhos(linhas, p):
    corpo = [[x["moeda"], pct(x["volatilidade"], 0, sinal=False) if x["volatilidade"] is not None else "sem dados",
              pct(x["multiplicador"], 0, sinal=False)] for x in linhas]
    regra = (f"Volatilidade alvo {pct(p['alvo'], 0, sinal=False)} ao ano, medida nos últimos {p['janela']} dias; "
             f"a compra nunca fica abaixo de {pct(p['minimo'], 0, sinal=False)} do tamanho normal.")
    return (f'<p class="nota">{e(regra)}</p>' +
            _tabela(["Moeda", "Volatilidade (ao ano)", "Tamanho de uma compra nova hoje"], corpo, "t10-tamanhos"))


def gerar_relatorio(info, caminho):
    estado, sim, p = info["estado"], info["simulacao"], info["parametros"]
    dados = {"_meta": {}}
    selo, texto = _situacao_card(estado)
    historico = _secao_historico(sim, dados)
    titulo = {"normal": "Disjuntores: normal", "pausado": "Disjuntores: sem compras novas",
              "parado": "Disjuntores: PARADO"}[estado["situacao"]] if estado else "Disjuntores"
    json_dados = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Disjuntores · robô cripto</title>
<style>{CSS}{CSS_EXTRA}</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">Robô cripto · Etapa 10 · disjuntores</p>
    <h1>{e(titulo)}</h1>
    <p class="subtitulo">Limites de perda por dia, semana e mês, a parada pela queda e o tamanho das compras pela
      volatilidade. Conferido em {e(data_hora_pc(info["agora_ms"]))}.</p>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo"><a href="#agora">Agora</a><a href="#historico">No histórico</a>
  <a href="#tamanhos">Tamanho das compras</a><a href="#glossario">Como funciona</a></div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Situação">
    {selo}
    <p>{e(texto)} Nada aqui usa dinheiro de verdade: na conta de mentira, os disjuntores mostram o que fariam. A conta
      demo (etapa 11) vai obedecer a eles.</p>
  </section>
  <section class="cartao" id="agora" aria-labelledby="t-agora">
    <h2 id="t-agora">Agora, na conta de mentira</h2>
    {_secao_agora(estado)}
  </section>
  <section class="cartao" id="historico" aria-labelledby="t-historico">
    <h2 id="t-historico">No histórico da cesta</h2>
    {historico}
  </section>
  <section class="cartao" id="tamanhos" aria-labelledby="t-tamanhos">
    <h2 id="t-tamanhos">Tamanho das compras</h2>
    {_secao_tamanhos(info["tamanhos"], p)}
  </section>
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como funciona</h2>
    <dl class="glossario">{"".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in GLOSSARIO)}</dl>
  </section>
</main>
<footer class="conteudo rodape">Gerado em {e(datetime.now().strftime("%d/%m/%Y às %H:%M"))} · horários do seu PC ·
  a situação fica em {e(info["pasta_paper"])} · estatística, não recomendação de investimento</footer>
<script type="application/json" id="dados-graficos">{json_dados}</script>
<script>{JS}</script>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho

