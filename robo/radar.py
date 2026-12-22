"""
O radar (etapa 8): o que cada estratégia em observação está fazendo agora, e com que estatística.

Nada aqui é recomendação. O radar descreve o que as regras testadas fazem, junto com a chance de a
vantagem delas ser real. Enquanto a auditoria (etapas 6 e 7) não passar em todos os itens, tudo sai
marcado "em observação".

Duas fontes:
  * a cesta da etapa 7: as estratégias que o robô escolheria hoje (com os últimos 12 meses), rodadas no
    histórico inteiro até o último fechamento; o radar lê o que elas têm e o que decidiram para a próxima
    abertura;
  * a carteira do paper trading (etapa 5): as posições e as ordens pendentes da conta de mentira.
"""

import html
import re
from datetime import datetime

import numpy as np

from . import rotacao
from .formato import casas_preco, data_br, data_hora_pc, num, pct

DIA = 86_400_000
NOME_DO_FREIO = {"vix": "VIX", "dolar": "dólar", "funding": "funding"}


def preco(x):
    """Preço como na corretora: pelo menos 2 casas (182,40), mais nas moedas baratas (0,3215)."""
    return num(x, max(2, casas_preco(x)))


def _chave(par, timeframe, descricao):
    return f"{par}|{timeframe}|{descricao}"


def chances(*auditorias):
    """Chance de a vantagem ser real (Sharpe deflacionado), por estratégia auditada nas etapas 6 e 7."""
    saida = {}
    for d in auditorias:
        for c in (d or {}).get("sorte_ou_vantagem", {}).get("candidatas", []):
            if c.get("dsr") is not None:
                saida[_chave(c["par"], c["timeframe"], c["descricao"])] = float(c["dsr"])
    return saida


def confiancas(**auditorias):
    """{"6": (itens ok, itens), "7": (...)} das auditorias que existem."""
    return {etapa: (int(d["confianca"]), len(d["checklist"])) for etapa, d in auditorias.items() if d}


def _proximo_domingo(dia_ms):
    dia_da_semana = (dia_ms // DIA + 3) % 7  # segunda = 0 ... domingo = 6 (01/01/1970 foi uma quinta)
    return dia_ms + ((6 - dia_da_semana) % 7 or 7) * DIA


def sinais_da_cesta(cesta, freios, escolhidas, capital, taxa, slippage, chance=None):
    """Uma entrada por estratégia escolhida: o que tem hoje, o que faz na próxima abertura e os stops."""
    chance = chance or {}
    prep = rotacao._Preparo(cesta)
    ultimo = len(cesta.dias) - 1
    fechou, abre = int(cesta.dias[-1]), int(cesta.dias[-1]) + DIA
    saida = []
    for e in escolhidas:
        p = dict(e["parametros"])
        freio = freios.get(p.get("contexto", "nenhum"))
        if freio is None:  # o freio desta estratégia ficou sem dados: melhor calar do que chutar
            continue
        estado = {}
        rotacao.simular(prep, e["familia"], p, freio, capital, taxa, slippage, estado)
        valor = estado["valor"]
        tem = {cesta.moedas[j]: float(estado["qtd"][j] * estado["precos"][j] / valor)
               for j in np.flatnonzero(estado["qtd"] > 0)}
        compra, vende, stops, revisao = [], [], {}, None
        if e["familia"] == "forca_relativa":
            if estado["pesos_pendentes"] is not None:  # fechou um domingo: decidiu a carteira da semana
                alvo = {cesta.moedas[j] for j, _ in estado["pesos_pendentes"]}
                compra, vende = sorted(alvo - set(tem)), sorted(set(tem) - alvo)
            revisao = _proximo_domingo(fechou)
        else:
            saem = sorted(j for j, (dia, _) in estado["posicoes"].items() if (ultimo + 1) - dia >= p["dias"])
            vende = [cesta.moedas[j] for j in saem]
            vagas = rotacao.POSICOES_EXPLOSAO - len(estado["posicoes"]) + len(saem)
            compra = [cesta.moedas[j] for j in estado["entradas_pendentes"][:max(vagas, 0)]]
            stops = {cesta.moedas[j]: s for j, (_, s) in estado["posicoes"].items() if j not in saem}
        nome_freio = p.get("contexto", "nenhum")
        saida.append({
            "origem": "cesta", "estrategia": e["descricao"], "familia": e["familia"],
            "chave": _chave("CESTA", "1d", e["descricao"]), "chance": chance.get(_chave("CESTA", "1d", e["descricao"])),
            "tem": tem, "compra": compra, "vende": vende, "stops": stops, "revisao": revisao,
            "fechou": fechou, "executa": abre,
            "freio": NOME_DO_FREIO.get(nome_freio) if nome_freio != "nenhum" and bool(freio[ultimo]) else None,
        })
    return saida


def sinais_da_carteira(conta, chance=None):
    """As fatias do paper trading: comprado ou não, desde quando, e o que está pendente."""
    chance = chance or {}
    saida = []
    for f in conta.get("fatias", []):
        aberta = f.get("aberta")
        chave = _chave(f["par"], f["timeframe"], f["descricao"])
        saida.append({
            "origem": "carteira", "estrategia": f"{f['par']} {f['timeframe']} · {f['descricao']}",
            "familia": f["familia"], "chave": chave, "chance": chance.get(chave),
            "tem": {f["par"]: 1.0} if aberta else {},
            "compra": [f["par"]] if f.get("pendente") == "comprar" else [],
            "vende": [f["par"]] if f.get("pendente") == "vender" else [],
            "stops": {f["par"]: f["stop"]} if aberta and f.get("stop") else {},
            "desde": aberta["ts"] if aberta else None, "preco": aberta["preco"] if aberta else None,
            "timeframe": f["timeframe"], "revisao": None, "freio": None,
        })
    return saida


def assinatura(sinais):
    """O que importa para saber se algo mudou: o que cada estratégia tem e o que faz na próxima abertura."""
    return sorted([s["estrategia"], sorted(s["tem"]), sorted(s["compra"]), sorted(s["vende"])] for s in sinais)


def descrever(s):
    """Uma frase sobre o que a estratégia faz agora (descreve a regra, não manda ninguém fazer nada)."""
    partes = []
    if s["origem"] == "carteira":
        quando = "na abertura da próxima vela"
    else:
        quando = f"na abertura de {data_br(s['executa'])}"
    ordens = [f"compra {m}" for m in s["compra"]] + [f"vende {m}" for m in s["vende"]]
    if ordens:
        partes.append(f"{_juntar(ordens)} {quando}")
    fica = [m for m in s["tem"] if m not in s["vende"]]
    if s["origem"] == "carteira" and s["tem"] and not s["vende"]:
        partes.append(f"comprado desde {data_hora_pc(s['desde'])} a {preco(s['preco'])}")
    elif fica:
        partes.append(("segue com " if ordens else "comprado em ") + ", ".join(fica))
    elif not ordens:
        partes.append("em caixa")
    stops = [preco(v) if s["origem"] == "carteira" else f"{m} {preco(v)}"
             for m, v in s["stops"].items() if m not in s["vende"]]
    if stops:
        partes.append("stop " + ", ".join(stops))
    if s.get("freio"):
        partes.append(f"freio {s['freio']} ligado")
    if s.get("revisao"):
        partes.append(f"próxima revisão no fechamento de domingo, {data_br(s['revisao'])}")
    return "; ".join(partes)


def _juntar(itens):
    return itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]


def _chance(s):
    return f"Chance de ser real: {pct(s['chance'], 0, sinal=False)}" if s.get("chance") is not None else \
        "Chance de ser real: não medida"


def passou_em_tudo(conf):
    return bool(conf) and all(ok == total for ok, total in conf.values())


def mensagem(sinais, conf, agora_ms, ultimo_fechamento=None, origem_cesta=None, novidades=(), disjuntor=None):
    """Texto para o Telegram (HTML simples, que o Telegram entende)."""
    e = html.escape
    selo = "passou em tudo" if passou_em_tudo(conf) else "em observação"
    auditoria = " · ".join(f"etapa {etapa}: {ok} de {total}" for etapa, (ok, total) in sorted(conf.items())) \
        or "ainda sem auditoria"
    linhas = [f"<b>Robô cripto · radar</b> · {e(data_hora_pc(agora_ms))}"]
    if ultimo_fechamento is not None:
        linhas.append(f"Velas diárias fechadas até {e(data_br(ultimo_fechamento))}.")
    linhas.append(f"Auditoria: {e(auditoria)} ({e(selo)}).")
    if disjuntor:
        linhas.append(e(disjuntor))
    if novidades:
        linhas.append("\n<b>Novidades</b>")
        linhas += [f"• {e(n['texto'])}" for n in novidades]
    titulos = {"cesta": "Cesta" + (f" · {origem_cesta}" if origem_cesta else ""), "carteira": "Paper trading (etapa 5)"}
    for origem in ("cesta", "carteira"):
        do_tipo = [s for s in sinais if s["origem"] == origem]
        if do_tipo:
            linhas.append(f"\n<b>{e(titulos[origem])}</b>")
            linhas += [f"• {e(s['estrategia'])}: {e(descrever(s))}. {e(_chance(s))}." for s in do_tipo]
    if not sinais:
        linhas.append("\nNenhuma estratégia em observação ainda.")
    linhas.append("\nEstatística, não recomendação de investimento.")
    return "\n".join(linhas)


def texto_simples(mensagem_html):
    """A mesma mensagem sem as marcas do Telegram, para a tela e o relatório."""
    return html.unescape(re.sub(r"</?b>", "", mensagem_html))


def novidades_de(eventos, estado):
    """Os eventos das etapas 9 e 10 que ainda não foram avisados (as escolhas sem novidade não contam)."""
    return [x for x in eventos or [] if x["ms"] > estado.get("eventos_ate", 0) and x.get("tipo") != "escolha"]


def precisa_avisar(estado, sinais, agora_ms, hora_do_resumo, novidades=()):
    """Avisa quando algo muda, e uma vez por dia a partir da hora do resumo (relógio do PC)."""
    if "assinatura" not in estado:
        return True, "primeira rodada"
    if novidades:
        return True, "novidade"
    if estado["assinatura"] != assinatura(sinais):
        return True, "algo mudou"
    agora = datetime.fromtimestamp(agora_ms / 1000)
    if agora.hour >= hora_do_resumo and estado.get("resumo_em") != agora.strftime("%Y-%m-%d"):
        return True, "resumo do dia"
    return False, "nada mudou"


def registrar(estado, sinais, agora_ms, hora_do_resumo, motivo, enviou, configurado, frase, novidades=()):
    """Guarda o que foi avisado. Se o Telegram estava configurado e falhou, tenta de novo na próxima rodada."""
    if enviou or not configurado:
        estado["assinatura"] = assinatura(sinais)
        if novidades:
            estado["eventos_ate"] = max(int(x["ms"]) for x in novidades)
        agora = datetime.fromtimestamp(agora_ms / 1000)
        if agora.hour >= hora_do_resumo:
            estado["resumo_em"] = agora.strftime("%Y-%m-%d")
    estado.setdefault("historico", []).append({"ms": int(agora_ms), "motivo": motivo, "enviou": bool(enviou),
                                               "frase": frase})
    estado["historico"] = estado["historico"][-30:]
    return estado
