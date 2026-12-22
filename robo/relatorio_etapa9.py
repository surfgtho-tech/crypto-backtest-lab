"""Relatório da etapa 9 (aprende sozinho) em HTML: um arquivo só, abre em qualquer navegador."""

import html
import json
from datetime import datetime

import numpy as np

from . import aprendizado
from .formato import data_br, data_hora_pc, moeda, pct
from .matriz import DIA, fatores_de_custo
from .relatorio import CSS, JS, _dados_linhas, _figura, _kpi, _legenda, _selo, _tabela

e = html.escape

CSS_EXTRA = """
.estrategias { margin: 6px 0 12px; padding-left: 20px; }
.estrategias li { margin: 2px 0; }
table.t9-desafiantes th, table.t9-desafiantes td, table.t9-encerradas th, table.t9-encerradas td,
table.t9-historico th, table.t9-historico td { white-space: normal; }
table.t9-desafiantes td:nth-child(3), table.t9-desafiantes th:nth-child(3), table.t9-desafiantes td:nth-child(8),
table.t9-desafiantes th:nth-child(8) { text-align: left; }
table.t9-encerradas th, table.t9-encerradas td, table.t9-historico th, table.t9-historico td { text-align: left; }
.eventos { margin: 0; padding-left: 20px; }
.eventos li { margin: 4px 0; }
.eventos .quando { color: var(--texto-2); font-size: 13px; margin-right: 6px; }
"""

GLOSSARIO = [
    ("Campeã", "As estratégias da cesta que o radar acompanha agora. Só troca com prova."),
    ("Desafiante", "A cada 30 dias o robô refaz a escolha da etapa 7 com os 12 meses mais recentes. Se a escolha "
                   "mudou, ela entra em teste no dia seguinte, em dados que nunca viu."),
    ("Dados novos", "Os dias depois de a desafiante ter sido escolhida. Só eles contam no julgamento."),
    ("p", "A chance de a vantagem da desafiante sobre a campeã ser só sorte, pelo bootstrap estacionário da "
          "diferença dia a dia. Quanto menor, mais forte a prova."),
    ("Julgamentos", "Cada desafiante é julgada em marcos fixos: com 90, 120, 150 e 180 dias de dados novos (com os "
                    "valores padrão). Fora dos marcos, ela só é medida."),
    ("Limite do p", "1 − APRENDER_CONFIANCA, dividido pelo número de marcos e pelo número de desafiantes julgadas no "
                    "mesmo dia: olhar mais vezes dá mais chances à sorte, então cada olhada vale menos. Assim, uma "
                    "desafiante sem vantagem passa por sorte em no máximo 1 de cada 20 vezes."),
    ("Descartada", "Não provou dentro do prazo, ficou igual à campeã ou saiu para dar lugar a uma mais nova."),
    ("Voltar", "A opção 9v do rodar_windows.bat (ou etapa9.py --voltar) põe de volta a campeã anterior. A troca fica "
               "no histórico, e usar a 9v de novo desfaz a volta."),
]


def _situacao(d, p):
    x, u = d.get("medida") or {"dias": 0}, d.get("ultimo_julgamento")
    if x["dias"] < 1:
        return "começa a contar amanhã"
    proximo = aprendizado.proximo_marco(x["dias"], p)
    depois = f"; próximo julgamento com {proximo} dias" if proximo else ""
    if not u:
        return f"em teste: primeiro julgamento com {p['dias_minimos']} dias"
    if u["resultado"] <= u["campea"]:
        return f"atrás da campeã no julgamento com {u['dias']} dias{depois}"
    if u["queda"] < -p["limite_queda"]:
        return f"na frente, mas a queda passou do limite{depois}"
    return f"na frente, ainda sem prova no julgamento com {u['dias']} dias{depois}"


def _tabela_desafiantes(estado, p):
    linhas = []
    for d in estado["desafiantes"]:
        x, u = d.get("medida") or {"dias": 0}, d.get("ultimo_julgamento")
        tem = x["dias"] >= 1
        linhas.append([str(d["id"]), data_br(d["desde"]), aprendizado.nomes(d["estrategias"]), str(max(x["dias"], 0)),
                       pct(x["resultado"]) if tem else "—", pct(x["campea"]) if tem else "—",
                       f"{u['p']:.4f} (< {u['limite']:.4f})" if u else "—", _situacao(d, p)])
    if not linhas:
        return '<p class="nota">Nenhuma desafiante em teste agora.</p>'
    return _tabela(["Nº", "Em teste desde", "Estratégias", "Dias", "Resultado", "Campeã no mesmo período",
                    "p no último julgamento (limite)", "Situação"], linhas, "t9-desafiantes")


def _tabela_encerradas(estado):
    linhas = [[str(d["id"]), data_br(d["desde"]), data_br(d["encerrada_em"]), aprendizado.nomes(d["estrategias"]),
               d["situacao"], d["motivo"]] for d in reversed(estado["encerradas"])]
    if not linhas:
        return '<p class="nota">Nenhuma desafiante encerrada ainda.</p>'
    return _tabela(["Nº", "Em teste desde", "Saiu em", "Estratégias", "Situação", "Motivo"], linhas, "t9-encerradas")


def _tabela_historico(estado):
    linhas = [[aprendizado.nomes(c["estrategias"]), data_br(c["desde"]), data_br(c["ate"]), c["motivo"],
               c["motivo_saida"]] for c in reversed(estado["historico"])]
    if not linhas:
        return '<p class="nota">A campeã ainda é a primeira. Toda troca fica registrada aqui.</p>'
    return _tabela(["Campeã", "De", "Até", "Entrou porque", "Saiu porque"], linhas, "t9-historico")


def _secao_campea(info, dados):
    estado, p, m = info["estado"], info["parametros"], info["m"]
    campea = estado["campea"]
    inicio = campea.get("em_teste_desde", campea["desde"])
    fim = int(m.dias[-1]) + DIA
    dias, valores = aprendizado.curva(m, campea["estrategias"], inicio, fim, p["taxa"], p["slippage"])
    lista = "".join(f"<li>{e(x['descricao'])}</li>" for x in campea["estrategias"]) or \
        "<li>nenhuma: o dinheiro fica em caixa</li>"
    partes = [f'<ul class="estrategias">{lista}</ul>', f'<p class="nota">Entrou porque: {e(campea["motivo"])}.</p>']
    if len(valores) >= 2:
        a, b = m.periodo(inicio, fim)
        cesta = np.cumprod(1 + m.mercado["CESTA"][a:b]) * fatores_de_custo(p["taxa"], p["slippage"])[0]
        nome_cesta = "Cesta das moedas em partes iguais"
        dados["APR"] = {"camp": _dados_linhas(dias, [(nome_cesta, "--serie-neutra", cesta * 1000, False),
                                                     ("Campeã", "--serie-1", valores * 1000, False)], "moeda")}
        leg = _legenda([("--serie-1", "Campeã", "linha"), ("--serie-neutra", nome_cesta, "linha")])
        linhas = [[data_br(int(t)), moeda(v * 1000), moeda(c * 1000)] for t, v, c in zip(dias, valores, cesta)]
        if len(linhas) > 60:
            linhas = linhas[:: max(1, len(linhas) // 60)] + [linhas[-1]]
        tabela = _tabela(["Dia", "Campeã (USDT)", "Cesta (USDT)"], linhas)
        partes.append(_figura("linhas", "APR", "Quanto 1.000 USDT virariam com a campeã, só com dados novos",
                              f"Desde {data_br(inicio)}, com taxa, slippage e o custo de entrar.", leg, tabela,
                              "Ver como tabela", parte="camp"))
    else:
        partes.append('<p class="nota">O gráfico aparece quando a campeã tiver pelo menos 2 dias de dados novos.</p>')
    return "".join(partes), (float(valores[-1] - 1) if len(valores) else None), len(valores)


def gerar_relatorio(info, caminho):
    estado, p, m = info["estado"], info["parametros"], info["m"]
    campea = estado["campea"]
    dados = {"_meta": {}}
    corpo_campea, resultado, dias_novos = _secao_campea(info, dados)
    proxima = estado["ultima_escolha"] + p["a_cada_dias"] * DIA
    kpis = "".join([
        _kpi("Campeã desde", data_br(campea["desde"]), "o radar acompanha esta"),
        _kpi("Dias de dados novos", str(dias_novos), "desde que foi escolhida"),
        _kpi("Resultado nesses dias", pct(resultado) if resultado is not None else "—", "com taxa e slippage"),
        _kpi("Desafiantes em teste", str(len(estado["desafiantes"])), f"no máximo {p['maximo_desafiantes']}"),
        _kpi("Próxima escolha", data_br(max(proxima, int(m.dias[-1]) + DIA)), f"a cada {p['a_cada_dias']} dias"),
    ])
    eventos = "".join(f'<li><span class="quando">{e(data_hora_pc(x["ms"]))}</span>{e(x["texto"])}</li>'
                      for x in reversed(estado["eventos"][-15:])) or "<li>Nada ainda.</li>"
    regra = (f"Uma desafiante só vira campeã num julgamento (com {p['dias_minimos']} dias de dados novos e depois a "
             f"cada {p['a_cada_dias']}, até {p['dias_maximos']}), na frente da campeã, com p abaixo de "
             f"{(1 - p['confianca']) / aprendizado.marcos(p):.4f} e queda máxima dentro de "
             f"{pct(p['limite_queda'], 0, sinal=False)}. Quem não provar até o último julgamento sai do teste.")
    json_dados = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Aprende sozinho · robô cripto</title>
<style>{CSS}{CSS_EXTRA}</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">Robô cripto · Etapa 9 · aprende sozinho</p>
    <h1>Campeã desde {e(data_br(campea["desde"]))}</h1>
    <p class="subtitulo">Dados até {e(data_br(int(m.dias[-1])))} · {len(estado["desafiantes"])} desafiante(s) em teste ·
      {len(estado["historico"])} troca(s) de campeã até hoje.</p>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo"><a href="#resumo">Resumo</a><a href="#campea">Campeã</a>
  <a href="#desafiantes">Desafiantes</a><a href="#historico">Histórico</a><a href="#glossario">Como funciona</a></div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    {_selo("atencao", "Atenção")}
    <p>Estatística, não recomendação de investimento. {e(regra)} Nada aqui usa dinheiro de verdade.</p>
  </section>
  <section class="cartao" id="resumo" aria-labelledby="t-resumo">
    <h2 id="t-resumo">Resumo</h2>
    <div class="kpis">{kpis}</div>
    <h3>O que aconteceu</h3>
    <ul class="eventos">{eventos}</ul>
  </section>
  <section class="cartao" id="campea" aria-labelledby="t-campea">
    <h2 id="t-campea">Campeã</h2>
    {corpo_campea}
  </section>
  <section class="cartao" id="desafiantes" aria-labelledby="t-desafiantes">
    <h2 id="t-desafiantes">Desafiantes em teste</h2>
    {_tabela_desafiantes(estado, p)}
    <h3>Encerradas</h3>
    {_tabela_encerradas(estado)}
  </section>
  <section class="cartao" id="historico" aria-labelledby="t-historico">
    <h2 id="t-historico">Histórico de campeãs</h2>
    {_tabela_historico(estado)}
  </section>
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como funciona</h2>
    <dl class="glossario">{"".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in GLOSSARIO)}</dl>
  </section>
</main>
<footer class="conteudo rodape">Gerado em {e(datetime.now().strftime("%d/%m/%Y às %H:%M"))} · horários do seu PC ·
  o estado fica em {e(info["caminho_estado"])} · estatística, não recomendação de investimento</footer>
<script type="application/json" id="dados-graficos">{json_dados}</script>
<script>{JS}</script>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho
