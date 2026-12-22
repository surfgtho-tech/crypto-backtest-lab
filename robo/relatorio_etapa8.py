"""Relatório do radar (etapa 8) em HTML: um arquivo só, abre em qualquer navegador."""

import html
from datetime import datetime

from .formato import data_br, data_hora_pc, pct
from .radar import descrever, passou_em_tudo
from .relatorio import CSS, _kpi, _selo, _tabela

e = html.escape

CSS_EXTRA = """
.mensagem { white-space: pre-wrap; overflow-wrap: anywhere; margin: 0; background: var(--plano);
  border: 1px solid var(--borda); border-radius: 10px; padding: 14px; line-height: 1.5; font-size: 14px;
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
table.t8-sinais th, table.t8-sinais td { text-align: left; white-space: normal; }
table.t8-sinais td:nth-child(4), table.t8-sinais th:nth-child(4) { text-align: right; white-space: nowrap; }
@media (max-width: 640px) {
  /* no celular, cada sinal vira um cartão: a estratégia em cima, o resto embaixo */
  table.t8-sinais thead { position: absolute; width: 1px; height: 1px; overflow: hidden; clip-path: inset(50%); }
  table.t8-sinais, table.t8-sinais tbody { display: block; }
  table.t8-sinais tr { display: flex; flex-direction: column; gap: 3px; padding: 12px 0; border-bottom: 1px solid var(--grade); }
  table.t8-sinais td { display: block; border: 0; padding: 0; text-align: left !important; white-space: normal !important; }
  table.t8-sinais td:nth-child(1) { order: 2; color: var(--texto-2); font-size: 13px; }
  table.t8-sinais td:nth-child(2) { order: 1; font-weight: 600; }
  table.t8-sinais td:nth-child(3) { order: 3; }
  table.t8-sinais td:nth-child(4) { order: 4; color: var(--texto-2); font-size: 13px; }
  table.t8-sinais td:nth-child(4)::before { content: "Chance de ser real: "; }
}
table.t8-historico th, table.t8-historico td { text-align: left; white-space: normal; }
"""

GLOSSARIO = [
    ("Radar", "Mostra o que cada estratégia em observação faz agora. Descreve a regra testada; não é uma ordem para você."),
    ("Na abertura de", "As regras decidem no fechamento da vela diária (00:00 UTC) e o teste compra ou vende no preço de "
                       "abertura do dia seguinte."),
    ("Chance de ser real", "O Sharpe deflacionado da etapa 6 ou 7: quanto sobra de confiança depois de descontar a "
                           "sorte de ter testado milhares de combinações. \"Não medida\" quer dizer que essa estratégia "
                           "não estava entre as auditadas uma por uma."),
    ("Em observação", "A auditoria ainda não passou em todos os itens. O radar serve para acompanhar o robô, não para seguir."),
    ("Freio ligado", "O contexto (VIX alto, dólar subindo ou funding alto) bloqueia compras novas dessa estratégia."),
    ("Próxima revisão", "A força relativa só troca de moedas no fechamento de domingo."),
    ("Avisos", "O Telegram recebe uma mensagem quando algo muda e um resumo por dia. De madrugada, chega sem som."),
]


def _tabela_sinais(linhas):
    """Como a _tabela das outras etapas, com os papéis escritos: no celular as linhas viram cartões."""
    cab = "".join(f'<th scope="col" role="columnheader">{e(c)}</th>'
                  for c in ["De onde", "Estratégia", "O que faz agora", "Chance de ser real"])
    corpo = "".join('<tr role="row">' + "".join(f'<td role="cell">{e(str(c))}</td>' for c in linha) + "</tr>"
                    for linha in linhas)
    return (f'<div class="rolagem"><table class="t8-sinais" role="table"><thead role="rowgroup"><tr role="row">{cab}</tr>'
            f'</thead><tbody role="rowgroup">{corpo}</tbody></table></div>')


def _linhas_sinais(sinais):
    linhas = []
    for s in sinais:
        chance = pct(s["chance"], 0, sinal=False) if s.get("chance") is not None else "não medida"
        linhas.append(["Cesta" if s["origem"] == "cesta" else "Paper trading (etapa 5)", s["estrategia"],
                       descrever(s), chance])
    return linhas


def gerar_relatorio(info, caminho):
    conf = info["confiancas"]
    passou = passou_em_tudo(conf)
    kpis = [_kpi(f"Auditoria da etapa {etapa}", f"{ok} de {total}", "itens que passaram")
            for etapa, (ok, total) in sorted(conf.items())]
    kpis.append(_kpi("Telegram", "pronto" if info["telegram_ok"] else "não configurado",
                     "avisa quando algo muda e uma vez por dia" if info["telegram_ok"] else (info["problema_telegram"] or "")))
    kpis.append(_kpi("Velas fechadas até", data_br(info["ultimo_dia"]), f"{len(info['moedas'])} moedas da etapa 7"))
    sinais = info["sinais"]
    tabela = _tabela_sinais(_linhas_sinais(sinais)) if sinais else \
        '<p class="nota">Nenhuma estratégia em observação ainda.</p>'
    historico = [[data_hora_pc(h["ms"]), h["motivo"], "enviado" if h["enviou"] else "não enviado", h["frase"]]
                 for h in reversed(info["historico"][-15:])]
    tabela_hist = (_tabela(["Quando", "Por quê", "Telegram", "Detalhe"], historico, "t8-historico")
                   if historico else '<p class="nota">Nenhum aviso ainda.</p>')
    selo = _selo("bom", "Passou em tudo") if passou else _selo("atencao", "Em observação")
    silencio = info.get("silencio")
    regra = (f"Resumo por dia a partir das {info['hora_do_resumo']}h"
             + (f"; das {silencio[0]}h às {silencio[1]}h, sem som." if silencio else "."))
    sem_paper = "" if info.get("tem_paper") else (
        '<p class="nota">Sem conta de paper trading nesta pasta: rode a etapa 5 (opção 5) para incluir a carteira.</p>')
    pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Radar do robô cripto</title>
<style>{CSS}{CSS_EXTRA}</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">Robô cripto · Etapa 8 · radar</p>
    <h1>Radar de {e(data_hora_pc(info["agora_ms"]))}</h1>
    <p class="subtitulo">O que as estratégias em observação estão fazendo agora, com a estatística de cada uma.</p>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo"><a href="#resumo">Resumo</a><a href="#sinais">Sinais</a>
  <a href="#mensagem">Mensagem</a><a href="#avisos">Avisos</a><a href="#glossario">Como ler</a></div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    {selo}
    <p>Estatística, não recomendação de investimento. Enquanto a auditoria das etapas 6 e 7 não passar em todos os
      itens, os sinais servem para acompanhar o robô, não para seguir. Nada aqui usa dinheiro de verdade.</p>
  </section>
  <section class="cartao" id="resumo" aria-labelledby="t-resumo">
    <h2 id="t-resumo">Resumo</h2>
    <div class="kpis">{"".join(kpis)}</div>
  </section>
  <section class="cartao" id="sinais" aria-labelledby="t-sinais">
    <h2 id="t-sinais">Sinais</h2>
    <p class="nota">Estratégias da cesta: {e(info.get("origem_cesta") or "escolhidas pela etapa 7")}.</p>
    {tabela}
    {sem_paper}
  </section>
  <section class="cartao" id="mensagem" aria-labelledby="t-mensagem">
    <h2 id="t-mensagem">A mensagem do Telegram</h2>
    <pre class="mensagem">{e(info["texto"])}</pre>
  </section>
  <section class="cartao" id="avisos" aria-labelledby="t-avisos">
    <h2 id="t-avisos">Avisos</h2>
    <p class="nota">{e(regra)}</p>
    {tabela_hist}
  </section>
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como ler este relatório</h2>
    <dl class="glossario">{"".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in GLOSSARIO)}</dl>
  </section>
</main>
<footer class="conteudo rodape">Gerado em {e(datetime.now().strftime("%d/%m/%Y às %H:%M"))} · horários do seu PC ·
  dados públicos · estatística, não recomendação de investimento</footer>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho
