"""Relatório da conta demo (etapa 11) em HTML: um arquivo só, abre em qualquer navegador."""

import html
import json
from datetime import datetime

import numpy as np

from .disjuntores import fechamentos, frase
from .formato import data_br, data_hora_pc, moeda, pct, preco_exato, quantidade
from .relatorio import CSS, JS, _dados_linhas, _figura, _kpi, _legenda, _selo, _tabela

e = html.escape

CSS_EXTRA = """
table.t11-ordens th, table.t11-ordens td { white-space: normal; }
table.t11-ordens td:nth-child(-n+3), table.t11-ordens th:nth-child(-n+3), table.t11-ordens td:last-child,
table.t11-ordens th:last-child, table.t11-posicoes td:first-child, table.t11-posicoes th:first-child { text-align: left; }
.checklist { list-style: none; margin: 0; padding: 0; }
.checklist li { display: flex; gap: 10px; align-items: flex-start; padding: 8px 0; border-bottom: 1px solid var(--grade); }
.checklist .detalhe { color: var(--texto-2); font-size: 13px; }
"""

GLOSSARIO = [
    ("Conta demo", "A conta de simulação da OKX: as ordens passam pela corretora de verdade, mas o dinheiro é de mentira. "
                   "O robô sempre liga o modo demo e confere antes de cada ordem."),
    ("Alvo", "O que a campeã quer ter depois do último fechamento, em partes iguais, com o tamanho pela volatilidade de "
             "cada moeda. As ordens só saem depois de um fechamento novo, num stop ou numa parada."),
    ("Tolerância", "Diferenças menores que 2% da conta não viram ordem: evita pagar taxa por pouco."),
    ("Slippage", "Quanto o preço executado ficou pior que o preço de quando o robô decidiu. O backtest já conta 0,2% por "
                 "ordem; ao vivo, tem que ficar dentro disso."),
    ("Conferência dos saldos", "A cada rodada, o que o robô anotou (caixa e quantidades) é conferido com os saldos da "
                               "corretora. Se a corretora tiver menos, o robô acredita nela e avisa."),
    ("Pronto para dinheiro de verdade?", "A trava da etapa 12. Confere se a máquina funciona do jeito testado; não diz "
                                         "que ela dá lucro."),
]


TEXTOS = {
    "demo": {"sobretitulo": "Robô cripto · Etapa 11 · conta demo da OKX", "nome": "Conta demo",
             "subtitulo": "Ordens de verdade na conta de simulação da OKX, com dinheiro de mentira.",
             "pronto": "Pronto para dinheiro de verdade?",
             "nota_pronto": "Estes itens conferem a máquina, não o lucro. A etapa 12 também exige a auditoria das etapas "
                            "6 e 7 e o checklist do paper trading.",
             "aviso": "Nada aqui usa dinheiro de verdade."},
    "real": {"sobretitulo": "Robô cripto · Etapa 12 · dinheiro de verdade", "nome": "Conta de verdade",
             "subtitulo": "Dinheiro de verdade, com teto de valor, limite por compra e os disjuntores.",
             "pronto": "Travas da etapa 12",
             "nota_pronto": "Todas precisam estar verdes para sair qualquer ordem com dinheiro de verdade. Se uma "
                            "ficar vermelha, o robô para de mandar ordens e avisa.",
             "aviso": "Isto é dinheiro de verdade: a perda pode chegar ao teto. Estatística, não recomendação de "
                      "investimento."},
}


def _selo_item(situacao):
    return {"ok": _selo("bom", "ok"), "falta": _selo("atencao", "ainda não"), "problema": _selo("ruim", "problema")}[situacao]


def _secao_curva(info, dados):
    conta, bt = info["conta"], info["backtest"]
    dias, valores = fechamentos(conta["rodadas"])
    if len(dias) < 2 or not bt:
        return '<p class="nota">O gráfico aparece depois de dois fechamentos com a conta demo rodando.</p>'
    capital = conta["capital"]
    bt_dias = np.asarray(bt["dias"], dtype=np.int64)
    bt_valores = np.asarray(bt["valores"]) * capital
    demo = np.interp(bt_dias, dias, valores, left=capital, right=valores[-1])
    texto = TEXTOS[info.get("tipo", "demo")]
    dados["DEMO"] = {"curva": _dados_linhas(bt_dias, [("Backtest das mesmas estratégias", "--serie-neutra", bt_valores, False),
                                                      (texto["nome"], "--serie-1", demo, False)], "moeda")}
    leg = _legenda([("--serie-1", texto["nome"], "linha"), ("--serie-neutra", "Backtest das mesmas estratégias", "linha")])
    linhas = [[data_br(int(t)), moeda(a), moeda(b)] for t, a, b in zip(bt_dias, demo, bt_valores)][-60:]
    return _figura("linhas", "DEMO", f"A {texto['nome'].lower()} contra o backtest, no mesmo período",
                   "Valor no fim de cada dia (UTC). O backtest usa as estratégias da campeã de agora.", leg,
                   _tabela(["Dia", texto["nome"], "Backtest"], linhas), "Ver como tabela", parte="curva")


def _tabela_posicoes(info):
    conta, precos = info["conta"], info["precos"]
    total = conta["caixa"] + sum(q * precos.get(m, 0.0) for m, q in conta["posicoes"].items())
    stops = {}
    for s in conta["stops"]:
        stops.setdefault(s["moeda"], []).append(s["preco"])
    linhas = []
    for m in sorted(set(conta["posicoes"]) | set(conta["alvo"])):
        q = conta["posicoes"].get(m, 0.0)
        preco = precos.get(m)
        valor = q * preco if preco else None
        linhas.append([m, quantidade(q), preco_exato(preco) if preco else "—", moeda(valor) if valor is not None else "—",
                       pct(valor / total, 1, sinal=False) if valor is not None and total else "—",
                       pct(conta["alvo"].get(m, 0.0), 1, sinal=False),
                       ", ".join(preco_exato(s) for s in stops.get(m, [])) or "—"])
    linhas.append([conta["cotacao"] + " (caixa)", moeda(conta["caixa"]), "1", moeda(conta["caixa"]),
                   pct(conta["caixa"] / total, 1, sinal=False) if total else "—",
                   pct(max(0.0, 1 - sum(conta["alvo"].values())), 1, sinal=False), "—"])
    return _tabela(["Moeda", "Quantidade", "Preço agora", "Valor", "Peso agora", "Peso alvo", "Stop"], linhas,
                   "t11-posicoes")


def _tabela_ordens(conta):
    linhas = []
    for o in reversed(conta["ordens"][-40:]):
        if o["situacao"] == "executada":
            linhas.append([data_hora_pc(o["ms"]), o["lado"], o["moeda"], moeda(o["pedido"]), moeda(o["valor"]),
                           preco_exato(o["preco"]), pct(o["slippage"], 2) if o.get("slippage") is not None else "—",
                           f"{quantidade(o['taxa'], 4)} {o.get('moeda_da_taxa') or ''}".strip(), "executada"])
        else:
            linhas.append([data_hora_pc(o["ms"]), o["lado"], o["moeda"], moeda(o["pedido"]), "—", "—", "—", "—",
                           f"recusada: {o['motivo']}"])
    if not linhas:
        return '<p class="nota">Nenhuma ordem ainda.</p>'
    return _tabela(["Quando", "Lado", "Moeda", "Pedido (USDC)", "Executado (USDC)", "Preço médio", "Slippage", "Taxa",
                    "Situação"], linhas, "t11-ordens")


def gerar_relatorio(info, caminho):
    conta, protecao = info["conta"], info["protecao"]
    texto = TEXTOS[info.get("tipo", "demo")]
    dados = {"_meta": {}}
    total = conta["caixa"] + sum(q * info["precos"].get(m, 0.0) for m, q in conta["posicoes"].items())
    executadas = [o for o in conta["ordens"] if o["situacao"] == "executada"]
    recusadas = [o for o in conta["ordens"] if o["situacao"] == "recusada"]
    slips = [o["slippage"] for o in executadas if o.get("slippage") is not None]
    comp = info["comparacao"]
    kpis = "".join([
        _kpi(texto["nome"], f"{moeda(total)} {conta['cotacao']}", f"começou com {moeda(conta['capital'])}"),
        _kpi("Resultado", pct(total / conta["capital"] - 1), f"desde {data_br(conta['criada_ms'])}"),
        _kpi("Backtest no mesmo período", pct(comp["backtest"]) if comp else "—", "as mesmas estratégias"),
        _kpi("Ordens", f"{len(executadas)} executadas", f"{len(recusadas)} recusadas"),
        _kpi("Slippage médio", pct(float(np.mean(slips)), 2) if slips else "—", "contra o preço da decisão"),
    ])
    ok = sum(1 for x in conta["checklist"] if x["situacao"] == "ok")
    itens = "".join(f'<li>{_selo_item(x["situacao"])}<div><div>{e(x["item"])}</div>'
                    f'<div class="detalhe">{e(x["detalhe"])}</div></div></li>' for x in conta["checklist"])
    avisos = "".join(f"<li>{e(data_hora_pc(a['ms']))}: {e(a['texto'])}</li>" for a in reversed(conta["avisos"][-10:]))
    fora = (f'<p class="nota">Ficaram em caixa (sem par na OKX, sem preço agora ou sem os dados do freio): '
            f'{e(", ".join(info["fora"]))}.</p>') if info["fora"] else ""
    curva = _secao_curva(info, dados)
    json_dados = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(texto["nome"])} · robô cripto</title>
<style>{CSS}{CSS_EXTRA}</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">{e(texto["sobretitulo"])}</p>
    <h1>{e(texto["nome"])}: {e(moeda(total))} {e(conta["cotacao"])} ({e(pct(total / conta["capital"] - 1))})</h1>
    <p class="subtitulo">{e(texto["subtitulo"])} Estratégias: {e(info["origem"])}. Rodada de
      {e(data_hora_pc(info["agora_ms"]))}.</p>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo"><a href="#resumo">Resumo</a><a href="#checklist">Pronto?</a>
  <a href="#posicoes">Posições</a><a href="#ordens">Ordens</a><a href="#glossario">Como ler</a></div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Disjuntores">
    {_selo({"normal": "bom", "pausado": "atencao", "parado": "ruim"}[protecao["situacao"]], "Disjuntores")}
    <p>{e(frase(protecao))} {e(texto["aviso"])}</p>
  </section>
  <section class="cartao" id="resumo" aria-labelledby="t-resumo">
    <h2 id="t-resumo">Resumo</h2>
    <div class="kpis">{kpis}</div>
    {curva}
  </section>
  <section class="cartao" id="checklist" aria-labelledby="t-checklist">
    <h2 id="t-checklist">{e(texto["pronto"])}: {ok} de {len(conta["checklist"])}</h2>
    <ul class="checklist">{itens}</ul>
    <p class="nota">{e(texto["nota_pronto"])}</p>
  </section>
  <section class="cartao" id="posicoes" aria-labelledby="t-posicoes">
    <h2 id="t-posicoes">Posições</h2>
    {_tabela_posicoes(info)}
    {fora}
  </section>
  <section class="cartao" id="ordens" aria-labelledby="t-ordens">
    <h2 id="t-ordens">Ordens</h2>
    {_tabela_ordens(conta)}
    <h3>Conferência dos saldos</h3>
    {f'<ul class="eventos">{avisos}</ul>' if avisos else '<p class="nota">A conta anotada bate com os saldos da corretora.</p>'}
  </section>
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como ler este relatório</h2>
    <dl class="glossario">{"".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in GLOSSARIO)}</dl>
  </section>
</main>
<footer class="conteudo rodape">Gerado em {e(datetime.now().strftime("%d/%m/%Y às %H:%M"))} · horários do seu PC ·
  a conta fica em {e(info["arquivo"])} · estatística, não recomendação de investimento</footer>
<script type="application/json" id="dados-graficos">{json_dados}</script>
<script>{JS}</script>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho
