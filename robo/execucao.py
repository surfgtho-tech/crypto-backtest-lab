"""
A execução numa conta da corretora (etapas 11 e 12): do que as estratégias querem às ordens.

  1. O ALVO: depois de cada fechamento diário, a mesma simulação do radar diz o que cada estratégia da
     campeã tem e o que faz na próxima abertura. A conta junta as estratégias em partes iguais e cada
     moeda leva o multiplicador da volatilidade dela (etapa 10).
  2. As ORDENS: só depois de um fechamento novo (como no backtest, que decide no fechamento e executa
     na abertura), num stop ou numa parada. Vende primeiro, compra depois, e diferenças menores que a
     tolerância (2% da conta) não viram ordem. Na pausa dos disjuntores, as compras não passam do que foi
     vendido na mesma rodada; parado, só vende.
  3. Os STOPS da explosão são conferidos a cada rodada pelo último preço: se bateu, aquela parte sai.
  4. A CONTA anotada pelo robô (caixa e quantidades) é conferida com os saldos da corretora a cada rodada.
"""

import numpy as np

from . import rotacao
from .formato import moeda as _valor, quantidade

DIA = 86_400_000


def pesos_da_estrategia(prep, e, freio, capital, taxa, slippage):
    """O que uma estratégia quer ter depois da próxima abertura: ({moeda: peso}, [(moeda, stop, peso)])."""
    cesta = prep.c
    p = dict(e["parametros"])
    estado = {}
    rotacao.simular(prep, e["familia"], p, freio, capital, taxa, slippage, estado)
    valor = estado["valor"]
    ultimo = len(cesta.dias) - 1
    atual = {j: float(estado["qtd"][j] * estado["precos"][j] / valor) for j in np.flatnonzero(estado["qtd"] > 0)}
    stops = []
    if e["familia"] == "forca_relativa":
        if estado["pesos_pendentes"] is not None:  # fechou um domingo: a carteira da semana
            alvo = {cesta.moedas[j]: float(w) for j, w in estado["pesos_pendentes"]}
        else:
            alvo = {cesta.moedas[j]: w for j, w in atual.items()}
        return alvo, stops
    saem = {j for j, (dia, _) in estado["posicoes"].items() if (ultimo + 1) - dia >= p["dias"]}
    alvo = {cesta.moedas[j]: atual.get(j, 0.0) for j in estado["posicoes"] if j not in saem}
    stops = [(cesta.moedas[j], float(s), alvo[cesta.moedas[j]]) for j, (_, s) in estado["posicoes"].items() if j not in saem]
    vagas = rotacao.POSICOES_EXPLOSAO - len(estado["posicoes"]) + len(saem)
    for j in estado["entradas_pendentes"][:max(vagas, 0)]:
        alvo[cesta.moedas[j]] = 1.0 / rotacao.POSICOES_EXPLOSAO
        stops.append((cesta.moedas[j], None, 1.0 / rotacao.POSICOES_EXPLOSAO))  # o stop sai do preço da compra
    return alvo, stops


def alvo_da_conta(cesta, freios, estrategias, capital, taxa, slippage):
    """As estratégias em partes iguais: ({moeda: peso na conta}, stops, estratégias que ficaram de fora)."""
    prep = rotacao._Preparo(cesta)
    alvo, stops, fora = {}, [], []
    n = max(len(estrategias), 1)
    for e in estrategias:
        freio = freios.get(e["parametros"].get("contexto", "nenhum"))
        if freio is None:
            fora.append(e["descricao"])  # sem os dados do freio, a parte dela fica em caixa
            continue
        pesos, st = pesos_da_estrategia(prep, e, freio, capital, taxa, slippage)
        for moeda, w in pesos.items():
            alvo[moeda] = alvo.get(moeda, 0.0) + w / n
        stops += [(moeda, s, w / n) for moeda, s, w in st]
    return {m: w for m, w in alvo.items() if w > 1e-9}, stops, fora


def com_tamanho(alvo, stops, multiplicadores):
    """Cada moeda vezes o multiplicador da volatilidade dela (o resto fica em caixa)."""
    m = {moeda: float(multiplicadores.get(moeda, 1.0)) for moeda in alvo}
    return ({moeda: w * m[moeda] for moeda, w in alvo.items()},
            [(moeda, s, w * m.get(moeda, 1.0)) for moeda, s, w in stops])


def nova_conta(capital, agora_ms, cotacao="USDC"):
    return {"versao": 1, "capital": float(capital), "caixa": float(capital), "cotacao": cotacao, "posicoes": {},
            "alvo": {}, "stops": [], "decisao": None, "pendente": False, "criada_ms": int(agora_ms),
            "ordens": [], "rodadas": [], "avisos": []}


def valor_da_conta(conta, precos):
    return conta["caixa"] + sum(q * precos.get(m, 0.0) for m, q in conta["posicoes"].items())


def decidir(conta, alvo, stops, fechamento, precos, stop_explosao=rotacao.STOP_EXPLOSAO):
    """Guarda o alvo de um fechamento novo (uma vez por dia). Devolve True se foi novo."""
    if conta.get("decisao") is not None and fechamento <= conta["decisao"]:
        return False
    conta["alvo"] = dict(alvo)
    conta["stops"] = [{"moeda": m, "preco": float(s) if s is not None else precos.get(m, 0.0) * (1 - stop_explosao),
                       "peso": float(w)} for m, s, w in stops if precos.get(m)]
    conta["decisao"] = int(fechamento)
    conta["pendente"] = True
    return True


def conferir_stops(conta, precos):
    """Stops que bateram pelo último preço: aquela parte sai do alvo até a próxima decisão."""
    bateram = []
    for s in list(conta["stops"]):
        preco = precos.get(s["moeda"])
        if preco and preco <= s["preco"]:
            conta["alvo"][s["moeda"]] = max(0.0, conta["alvo"].get(s["moeda"], 0.0) - s["peso"])
            conta["stops"].remove(s)
            bateram.append(s)
    if bateram:
        conta["pendente"] = True
    return bateram


MARGEM = 0.99  # as compras deixam 1% de folga no caixa para a taxa e o slippage


def ordens(conta, precos, situacao, tolerancia, minimos, vendido=0.0):
    """As ordens desta rodada, já com as travas dos disjuntores: (vendas, compras).

    O executor manda as vendas, anota o que saiu e chama de novo com `vendido` (o que as vendas renderam)
    para ter as compras com o caixa de verdade. Na pausa, as compras não passam de `vendido`; parado, não
    há compras. minimos: {moeda: (valor mínimo da ordem, quantidade mínima)}.
    """
    total = valor_da_conta(conta, precos)
    alvo = {} if situacao == "parado" else conta["alvo"]
    vendas, compras = [], []
    for moeda in sorted(set(alvo) | set(conta["posicoes"])):
        preco = precos.get(moeda)
        if not preco:
            continue
        qtd = conta["posicoes"].get(moeda, 0.0)
        atual, desejado = qtd * preco, alvo.get(moeda, 0.0) * total
        diferenca = desejado - atual
        valor_min, qtd_min = minimos.get(moeda, (0.0, 0.0))
        menor = max(valor_min, qtd_min * preco)
        if desejado <= 0 and qtd > 0:  # sair de tudo: sai mesmo se for pouco
            vendas.append({"moeda": moeda, "lado": "venda", "valor": atual, "quantidade": qtd, "tudo": True})
        elif abs(diferenca) < max(tolerancia * total, menor):
            continue
        elif diferenca < 0:
            vendas.append({"moeda": moeda, "lado": "venda", "valor": -diferenca, "quantidade": -diferenca / preco})
        else:
            compras.append({"moeda": moeda, "lado": "compra", "valor": diferenca, "quantidade": diferenca / preco})
    orcamento = {"normal": conta["caixa"], "pausado": min(conta["caixa"], vendido)}.get(situacao, 0.0)
    total_compras = sum(c["valor"] for c in compras)
    escala = min(1.0, max(orcamento, 0.0) * MARGEM / total_compras) if total_compras > 0 else 0.0
    finais = []
    for c in compras:
        valor = c["valor"] * escala
        valor_min, qtd_min = minimos.get(c["moeda"], (0.0, 0.0))
        if valor > 0 and valor >= max(valor_min, qtd_min * precos[c["moeda"]]):
            finais.append({**c, "valor": valor, "quantidade": valor / precos[c["moeda"]]})
    return vendas, finais


def registrar(conta, ordem, preenchida, agora_ms, preco_de_referencia, cotacao="USDC"):
    """Anota o que a corretora executou (quantidade, preço médio e taxa) e o slippage contra o preço da decisão."""
    moeda, lado = ordem["moeda"], ordem["lado"]
    qtd, valor, taxa = preenchida["quantidade"], preenchida["valor"], preenchida["taxa"]
    taxa_na_moeda = preenchida.get("moeda_da_taxa") == moeda
    if lado == "compra":
        conta["posicoes"][moeda] = conta["posicoes"].get(moeda, 0.0) + qtd - (taxa if taxa_na_moeda else 0.0)
        conta["caixa"] -= valor + (0.0 if taxa_na_moeda else taxa)
        slippage = preenchida["preco"] / preco_de_referencia - 1 if preco_de_referencia else None
    else:
        conta["posicoes"][moeda] = conta["posicoes"].get(moeda, 0.0) - qtd - (taxa if taxa_na_moeda else 0.0)
        conta["caixa"] += valor - (0.0 if taxa_na_moeda else taxa)
        slippage = preco_de_referencia / preenchida["preco"] - 1 if preenchida["preco"] else None
    if conta["posicoes"][moeda] <= 1e-12:
        conta["posicoes"].pop(moeda)
    registro = {"ms": int(agora_ms), "moeda": moeda, "lado": lado, "pedido": ordem["valor"], "situacao": "executada",
                "quantidade": qtd, "preco": preenchida["preco"], "valor": valor, "taxa": taxa,
                "moeda_da_taxa": preenchida.get("moeda_da_taxa"), "referencia": preco_de_referencia,
                "slippage": slippage, "id": preenchida.get("id")}
    conta["ordens"].append(registro)
    return registro


def limpar_poeira(conta, moeda, preco, minimo):
    """Depois de vender tudo, sobra um resto que a corretora não aceita vender (abaixo da precisão ou do mínimo).
    Ele sai das posições do robô e fica anotado à parte, para o robô não tentar vender de novo a cada rodada."""
    resto = conta["posicoes"].get(moeda, 0.0)
    valor_min, qtd_min = minimo
    if resto and (resto * preco < max(valor_min, 1e-9) or resto < qtd_min or resto * preco < 0.01):
        conta["posicoes"].pop(moeda)
        conta.setdefault("poeira", {})[moeda] = conta.get("poeira", {}).get(moeda, 0.0) + resto
        return resto
    return 0.0


def recusada(conta, ordem, motivo, agora_ms):
    registro = {"ms": int(agora_ms), "moeda": ordem["moeda"], "lado": ordem["lado"], "pedido": ordem["valor"],
                "situacao": "recusada", "motivo": motivo}
    conta["ordens"].append(registro)
    return registro


def conferir_saldos(conta, saldos, agora_ms, cotacao="USDC"):
    """A corretora tem o que o robô anotou? Se tem menos, o robô passa a acreditar na corretora e avisa."""
    avisos = []
    for moeda, qtd in list(conta["posicoes"].items()):
        livre = saldos.get(moeda, 0.0)
        if livre < qtd * (1 - 1e-6):
            avisos.append(f"a corretora tem {quantidade(livre, 8)} {moeda}, menos que os {quantidade(qtd, 8)} anotados")
            if livre > 0:
                conta["posicoes"][moeda] = livre
            else:
                conta["posicoes"].pop(moeda)
    livre = saldos.get(cotacao, 0.0)
    if livre < conta["caixa"] * (1 - 1e-6):
        avisos.append(f"a corretora tem {_valor(livre)} {cotacao} livres, menos que os {_valor(conta['caixa'])} anotados")
        conta["caixa"] = max(livre, 0.0)
    for texto in avisos:
        conta["avisos"].append({"ms": int(agora_ms), "texto": texto})
    conta["avisos"] = conta["avisos"][-100:]
    return avisos
