"""
Relatório da etapa 5 (paper trading) em HTML: um arquivo só, abre em qualquer navegador.
"""

import html
import json
from datetime import datetime

import numpy as np

from . import paper
from .carteira import no_mesmo_tempo
from .formato import casas_preco, data_hora_pc, data_pc, moeda, num, pct
from .relatorio import CSS, JS, _dados_linhas, _figura, _legenda, _tabela
from .relatorio_etapa4 import _kpi, _selo

e = html.escape

SITUACAO = {"ok": ("bom", "Ok"), "falta": ("atencao", "Falta"), "problema": ("ruim", "Problema")}
COMO = {"ao vivo": "ao vivo", "recuperada": "recuperada", "stop": "stop", "sinal": "sinal"}


def _preco(x):
    """Preço com 2 casas a mais que o normal, para dar para ver a diferença entre o preço ao vivo e a abertura."""
    return num(x, min(8, casas_preco(x) + 2))


def _passo(v):
    ts = v["timestamp"].to_numpy(dtype=np.int64)
    return int(np.median(np.diff(ts))) if len(ts) > 1 else 0


def preparar(conta, velas, sinais, cfg, agora_ms):
    """Junta tudo o que o relatório e o console mostram. sinais: {índice da fatia: (entrada, saída)}."""
    taxa, slippage = conta["taxa"], conta["slippage"]
    conferencias, ao_vivo, ultimo_preco = [], [], {}
    for k, f in enumerate(conta["fatias"]):
        v = velas.get((f["par"], f["timeframe"]))
        if v is None or k not in sinais:
            conferencias.append({"pronto": False})
            continue
        ultimo_preco[f["par"]] = float(v["close"].iloc[-1])
        conferencias.append(paper.conferir(f, v, sinais[k][0], sinais[k][1], taxa, slippage))
        ao_vivo += [{**x, "par": f["par"]} for x in paper.precos_ao_vivo(f, v)]
    rodadas = conta["rodadas"]
    total = rodadas[-1]["total"] if rodadas else conta["capital"]
    precos_rodada = {}
    if rodadas:
        for f, valor in zip(conta["fatias"], rodadas[-1]["fatias"]):
            precos_rodada[f["par"]] = (valor - f["caixa"]) / f["qtd"] if f["qtd"] else ultimo_preco.get(f["par"])
    prontas = [c for c in conferencias if c.get("pronto")]
    diferencas = sum(len(c["diferencas"]) for c in prontas)
    eventos = sum(c["eventos"] for c in prontas)
    if diferencas:
        frase = f"ATENÇÃO: {diferencas} {'diferença' if diferencas == 1 else 'diferenças'} entre o que o robô fez e o backtest."
    elif eventos:
        frase = f"as {eventos} decisões batem com o backtest." if eventos > 1 else "a decisão bate com o backtest."
    else:
        frase = "ainda sem compras e vendas para comparar."
    return {
        "conta": conta, "velas": velas, "conferencias": conferencias, "ao_vivo": ao_vivo, "agora_ms": agora_ms,
        "total": total, "precos": precos_rodada, "frase_conferencia": frase, "diferencas": diferencas,
        "abertas": sum(1 for f in conta["fatias"] if f["aberta"]),
        "fechadas": sum(len(f["operacoes"]) for f in conta["fatias"]),
        "checklist": paper.checklist(conta, conferencias, ao_vivo, agora_ms, cfg),
    }


# ---------------------------------------------------------------- partes do relatório

def _curvas(info):
    """A conta de mentira (uma marca por rodada), o backtest e o buy & hold nas mesmas velas."""
    conta = info["conta"]
    rodadas = conta["rodadas"]
    if len(rodadas) < 2:
        return None
    capital_fatia = [f["capital"] for f in conta["fatias"]]
    tempos_bt = []
    for c, f in zip(info["conferencias"], conta["fatias"]):
        if c.get("res") is not None:
            v = info["velas"][(f["par"], f["timeframe"])]
            tempos_bt.append(np.asarray(c["res"].timestamps, dtype=np.int64) + _passo(v))
    tempos = np.unique(np.concatenate([np.array([r["ts"] for r in rodadas], dtype=np.int64)] + tempos_bt))
    tempos = tempos[tempos >= rodadas[0]["ts"] - 6 * 3_600_000]
    pap = no_mesmo_tempo([r["ts"] for r in rodadas], [r["total"] for r in rodadas], tempos, conta["capital"])
    teste = np.zeros(len(tempos))
    segurar = np.zeros(len(tempos))
    for c, f, cap in zip(info["conferencias"], conta["fatias"], capital_fatia):
        if c.get("res") is None:
            teste += cap
            segurar += cap
            continue
        fim = np.asarray(c["res"].timestamps, dtype=np.int64) + _passo(info["velas"][(f["par"], f["timeframe"])])
        teste += no_mesmo_tempo(fim, c["res"].patrimonio, tempos, cap)
        segurar += no_mesmo_tempo(fim, c["res"].buy_hold, tempos, cap)
    return tempos, pap, teste, segurar


def _secao_resumo(info):
    conta = info["conta"]
    rodadas = conta["rodadas"]
    total = info["total"]
    dias = (info["agora_ms"] - conta["criada_ms"]) / 86_400_000
    atrasos = [x["atraso_min"] for f in conta["fatias"] for x in f["execucoes"] if x["como"] == "ao vivo"]
    kpis = "".join([
        _kpi("Conta agora", f"{moeda(total)} USDT", f"{pct(total / conta['capital'] - 1)} desde {data_pc(conta['criada_ms'])}"),
        _kpi("Posições abertas", str(info["abertas"]), f"de {len(conta['fatias'])} fatias"),
        _kpi("Operações fechadas", str(info["fechadas"]), "compras que já foram vendidas"),
        _kpi("Rodadas", str(len(rodadas)), f"a última em {data_hora_pc(rodadas[-1]['ts'])}" if rodadas else "nenhuma ainda"),
        _kpi("Atraso das ordens ao vivo", f"{num(np.mean(atrasos), 0)} min" if atrasos else "—",
             "depois da abertura da vela, em média"),
        _kpi("Tempo rodando", f"{num(dias, 0)} dias", "o paper trading precisa de meses"),
    ])
    itens = "".join(
        f'<li>{_selo(*SITUACAO[situacao])}<span><b>{e(rotulo)}:</b> {e(texto)}</span></li>'
        for rotulo, situacao, texto in info["checklist"])
    ok = sum(1 for _, s, _ in info["checklist"] if s == "ok")
    return f"""
<section class="cartao" id="resumo" aria-labelledby="t-resumo">
  <h2 id="t-resumo">Resumo</h2>
  <div class="kpis">{kpis}</div>
  <h3 class="titulo-tabela">Pronto para a etapa 6 (conta demo da corretora)? {ok} de {len(info["checklist"])}</h3>
  <ul class="obs">{itens}</ul>
  <p class="nota">Estes critérios dizem se o robô funciona ao vivo do jeito que foi testado. Não dizem que ele dá lucro,
    e nada aqui é recomendação de investimento.</p>
</section>"""


def _secao_conferencia(info):
    linhas = []
    for c, f in zip(info["conferencias"], info["conta"]["fatias"]):
        for lado, tipo, ts, motivo in c.get("diferencas", []):
            linhas.append([f["par"], lado, tipo, data_hora_pc(ts), motivo])
    if info["diferencas"]:
        selo = _selo("ruim", "Diferente")
        tabela = _tabela(["Par", "Onde apareceu", "Ordem", "Vela", "Motivo"], linhas, "t5-dif")
        texto = ("O robô ao vivo e o backtest decidiram diferente nas mesmas velas. Isso costuma ser um dado que mudou "
                 "depois (a corretora corrigiu uma vela) ou um problema no robô: vale investigar antes de seguir.")
    else:
        selo = _selo("bom", "Igual") if "batem" in info["frase_conferencia"] or "bate" in info["frase_conferencia"] \
            else _selo("atencao", "Aguardando")
        tabela = ""
        texto = ("A cada rodada, o backtest roda de novo nas mesmas velas, desde o primeiro dia da conta, e cada compra e "
                 "venda é comparada. Ordens executadas na vela que ainda está aberta só entram na conferência na rodada "
                 "seguinte.")
    return f"""
<section class="cartao" id="conferencia" aria-labelledby="t-conferencia">
  <div class="cabeca-par"><h2 id="t-conferencia">Ao vivo x backtest</h2>{selo}</div>
  <p><b>{e(info["frase_conferencia"][:1].upper() + info["frase_conferencia"][1:])}</b></p>
  <p class="nota">{e(texto)}</p>
  {tabela}
</section>"""


def _secao_grafico(info, dados):
    curvas = _curvas(info)
    if curvas is None:
        corpo = '<p class="nota">O gráfico aparece depois de algumas rodadas.</p>'
    else:
        tempos, pap, teste, segurar = curvas
        pat = _dados_linhas(tempos, [("Buy & hold das mesmas moedas", "--serie-neutra", segurar, False),
                                     ("Backtest nas mesmas velas", "--serie-2", teste, False),
                                     ("Conta de mentira", "--serie-1", pap, False)], "moeda")
        dados["CONTA"] = {"pat": {**pat, "horaLocal": True}}
        desligado = any(x["como"] == "recuperada" for f in info["conta"]["fatias"] for x in f["execucoes"])
        leg = _legenda([("--serie-1", "Conta de mentira", "linha"), ("--serie-2", "Backtest nas mesmas velas", "linha"),
                        ("--serie-neutra", "Buy & hold das mesmas moedas", "linha")])
        linhas = [[data_hora_pc(int(t)), moeda(a), moeda(b), moeda(c)] for t, a, b, c in zip(tempos, pap, teste, segurar)]
        if len(linhas) > 60:
            linhas = linhas[:: max(1, len(linhas) // 60)] + [linhas[-1]]
        tabela = _tabela(["Quando", "Conta de mentira (USDT)", "Backtest (USDT)", "Buy & hold (USDT)"], linhas)
        corpo = _figura("linhas", "CONTA", "Quanto a conta de mentira vale",
                        f"Começou com {moeda(info['conta']['capital'], 0)} USDT. Se o robô faz o que o backtest faz, "
                        "as duas primeiras linhas andam quase juntas."
                        + (" Um trecho reto seguido de um pulo na linha da conta é um período com o robô desligado: "
                           "ao voltar, ele recupera as ordens." if desligado else ""),
                        leg, tabela, "Ver como tabela", parte="pat")
    return f"""
<section class="cartao" id="grafico" aria-labelledby="t-grafico">
  <h2 id="t-grafico">A conta ao longo do tempo</h2>
  {corpo}
</section>"""


def _secao_posicoes(info):
    linhas = []
    for f in info["conta"]["fatias"]:
        a = f["aberta"]
        if not a:
            continue
        agora = info["precos"].get(f["par"])
        resultado = paper.valor(f, agora) / a["investido"] - 1 if agora else None
        linhas.append([f["par"], f["descricao"], data_hora_pc(a["ts"]), a["como"], _preco(a["preco"]),
                       _preco(agora) if agora else "—", pct(resultado), _preco(f["stop"]) if f["stop"] else "sem stop"])
    if not linhas:
        corpo = '<p class="nota">Nenhuma posição aberta: o robô está esperando um sinal de compra.</p>'
    else:
        corpo = _tabela(["Par", "Estratégia", "Desde", "Como comprou", "Preço de compra", "Preço agora", "Resultado", "Stop"],
                        linhas, "t5-pos")
    return f"""
<section class="cartao" id="posicoes" aria-labelledby="t-posicoes">
  <h2 id="t-posicoes">Posições abertas</h2>
  {corpo}
</section>"""


def _secao_operacoes(info):
    linhas = []
    for f in info["conta"]["fatias"]:
        for o in f["operacoes"]:
            linhas.append((o["saida_ts"], [f["par"], data_hora_pc(o["entrada_ts"]), o["como_entrada"], data_hora_pc(o["saida_ts"]),
                                           o["motivo"] if o["motivo"] == "stop" else o["como_saida"],
                                           pct(o["recebido"] / o["investido"] - 1),
                                           moeda(o["recebido"] - o["investido"], sinal=True)]))
    linhas = [x for _, x in sorted(linhas, key=lambda t: t[0], reverse=True)]
    if not linhas:
        corpo = '<p class="nota">Nenhuma operação fechada ainda. A regra compra, em média, poucas vezes por mês.</p>'
    else:
        corpo = _tabela(["Par", "Compra", "Como", "Venda", "Como", "Resultado", "Lucro (USDT)"], linhas, "t5-ops")
    return f"""
<section class="cartao" id="operacoes" aria-labelledby="t-operacoes">
  <h2 id="t-operacoes">Operações fechadas</h2>
  {corpo}
</section>"""


def _secao_ao_vivo(info):
    linhas = [[x["par"], x["tipo"], data_hora_pc(x["ts_vela"]), _preco(x["preco_base"]), _preco(x["abertura"]),
               pct(x["diferenca"], 2), f"{num(x['atraso_min'], 0)} min"] for x in info["ao_vivo"]]
    if not linhas:
        corpo = ('<p class="nota">Ainda sem ordens ao vivo com a vela já fechada para comparar. Aqui vai aparecer quanto o '
                 'preço na hora da ordem diferiu da abertura da vela, que é o preço que o backtest usa.</p>')
    else:
        extra = float(np.mean([x["custo_extra"] for x in info["ao_vivo"]]))
        if abs(extra) < 0.00005:
            media = "Em média, as ordens ao vivo saíram <b>no preço da abertura da vela</b>"
        else:
            media = (f'Em média, as ordens ao vivo saíram <b>{e(pct(abs(extra), 2, sinal=False))} '
                     f'{"piores" if extra > 0 else "melhores"}</b> que a abertura da vela')
        corpo = (f'<p>{media}. O backtest já conta {e(pct(info["conta"]["slippage"], 2, sinal=False))} de '
                 'slippage em cada ordem. Na coluna Diferença, mais é preço mais alto: ruim na compra, bom na venda.</p>'
                 + _tabela(["Par", "Ordem", "Vela", "Preço ao vivo", "Abertura da vela", "Diferença", "Atraso"], linhas,
                           "t5-vivo"))
    return f"""
<section class="cartao" id="ao-vivo" aria-labelledby="t-ao-vivo">
  <h2 id="t-ao-vivo">Ordens ao vivo x abertura da vela</h2>
  {corpo}
</section>"""


def _secao_fatias(info):
    conta = info["conta"]
    valores = conta["rodadas"][-1]["fatias"] if conta["rodadas"] else [f["capital"] for f in conta["fatias"]]
    linhas = []
    for f, valor in zip(conta["fatias"], valores):
        situacao = "comprado" if f["aberta"] else ("ordem marcada" if f["pendente"] else "fora do mercado")
        linhas.append([f["par"], f["timeframe"], f["descricao"], moeda(valor), pct(valor / f["capital"] - 1),
                       str(len(f["operacoes"])), situacao])
    return f"""
<section class="cartao" id="fatias" aria-labelledby="t-fatias">
  <h2 id="t-fatias">Cada fatia</h2>
  <p class="nota">A carteira da etapa 4: o mesmo dinheiro em cada moeda, cada fatia uma conta separada.</p>
  {_tabela(["Par", "Velas", "Estratégia", "Vale agora (USDT)", "Resultado", "Operações", "Situação"], linhas, "t5-fatias")}
</section>"""


GLOSSARIO = [
    ("Paper trading", "O robô decide ao vivo, com os preços de verdade, mas compra e vende numa conta de mentira."),
    ("Rodada", "Cada vez que o robô roda: pega as velas que fecharam, decide e anota. No modo sempre ligado, uma por hora."),
    ("Ordem ao vivo", "A vela nova abriu com o robô ligado: ele usa o preço daquele momento."),
    ("Ordem recuperada", "O robô estava desligado quando a vela abriu: ele usa a abertura da vela, como o backtest."),
    ("Stop", "Conferido com a mínima de cada vela, como no backtest. Numa conta de verdade, seria uma ordem de stop "
             "deixada na corretora."),
    ("Ao vivo x backtest", "O backtest roda de novo nas mesmas velas, e cada compra e venda é comparada. Tem que dar igual."),
    ("Atraso", "Minutos entre a abertura da vela e a ordem ao vivo. Quanto maior, mais o preço pode ter andado."),
    ("Horários", "Todos no relógio do PC. As velas da corretora abrem em horas certas de UTC (00:00, 04:00, 08:00...); "
                 "no seu fuso elas podem aparecer deslocadas, por exemplo 01:00, 05:00, 09:00 no horário de verão."),
    ("Etapa 6", "Conta demo da corretora: ordens de verdade, com dinheiro de mentira. Testa o que o paper trading não "
                "testa, como valor mínimo de ordem e ordem recusada."),
]

# colunas de texto ficam à esquerda; números, à direita
COLUNAS_DE_TEXTO = {"t5-dif": [2, 3, 5], "t5-pos": [2, 4], "t5-ops": [3, 5], "t5-vivo": [2], "t5-fatias": [2, 3, 7]}

CSS_EXTRA = """
.obs b { font-weight: 600; }
.cabeca-par .selo { align-self: center; }
""" + "".join(f"table.{classe} th:nth-child({n}), table.{classe} td:nth-child({n}) {{ text-align: left; }}\n"
              for classe, colunas in COLUNAS_DE_TEXTO.items() for n in colunas)


def gerar_relatorio(info, caminho):
    conta = info["conta"]
    dados = {"_meta": {"intradiario": True}}
    corpo = (_secao_resumo(info) + _secao_conferencia(info) + _secao_grafico(info, dados) + _secao_posicoes(info)
             + _secao_operacoes(info) + _secao_ao_vivo(info) + _secao_fatias(info))
    total = info["total"]
    titulo = f"Paper trading: {moeda(total)} USDT ({pct(total / conta['capital'] - 1)})"
    rodadas = conta["rodadas"]
    subtitulo = (f"Dinheiro de mentira, preços de verdade. Conta criada em {data_hora_pc(conta['criada_ms'])} com "
                 f"{moeda(conta['capital'], 0)} USDT em {len(conta['fatias'])} fatias"
                 + (f" · filtro: {conta['filtro']['nome'].lower()}" if conta.get("filtro") else " · sem filtro")
                 + (f" · última rodada em {data_hora_pc(rodadas[-1]['ts'])}." if rodadas else "."))
    config = "".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in [
        ("Corretora", conta["corretora"]),
        ("Custos por ordem", f"taxa {pct(conta['taxa'], 2, sinal=False)} + slippage {pct(conta['slippage'], 2, sinal=False)}"),
        ("Fatias", f"{len(conta['fatias'])} de {moeda(conta['capital'] / len(conta['fatias']), 0)} USDT"),
        ("Rodadas", str(len(rodadas))),
    ])
    glossario = "".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in GLOSSARIO)
    json_dados = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    nav = ('<a href="#resumo">Resumo</a><a href="#conferencia">Ao vivo x backtest</a><a href="#grafico">Gráfico</a>'
           '<a href="#posicoes">Posições</a><a href="#operacoes">Operações</a><a href="#ao-vivo">Ordens ao vivo</a>'
           '<a href="#fatias">Fatias</a><a href="#glossario">Como ler</a>')
    pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title>
<style>{CSS}{CSS_EXTRA}</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">Robô cripto · Etapa 5 · paper trading</p>
    <h1>{e(titulo)}</h1>
    <p class="subtitulo">{e(subtitulo)}</p>
    <dl class="config">{config}</dl>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo">{nav}</div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    {_selo("atencao", "Atenção")}
    <p>Nada aqui usa dinheiro de verdade nem chave de API: só preços públicos. Alguns meses de paper trading mostram se o
      robô funciona ao vivo do jeito que foi testado; não mostram que ele dá lucro. Isto não é recomendação de investimento.</p>
  </section>
  {corpo}
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como ler este relatório</h2>
    <dl class="glossario">{glossario}</dl>
  </section>
</main>
<footer class="conteudo rodape">Gerado em {e(datetime.now().strftime("%d/%m/%Y às %H:%M"))} · horários do seu PC ·
  dados públicos da {e(conta["corretora"])} · resultado passado não garante resultado futuro</footer>
<script type="application/json" id="dados-graficos">{json_dados}</script>
<script>{JS}</script>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho
