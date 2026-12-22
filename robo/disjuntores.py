"""
Disjuntores (etapa 10): limites de perda e o tamanho das compras pela volatilidade.

Como as estratégias da cesta, os disjuntores olham o fechamento de cada dia (00:00 UTC) e decidem para o
dia seguinte:
  * DIA: o dia fechou perdendo mais que PERDA_MAXIMA_DIA → sem compras novas no dia seguinte;
  * SEMANA: a semana (segunda a domingo) já perde mais que PERDA_MAXIMA_SEMANA → sem compras novas até o
    fim da semana (e pelo menos no dia seguinte);
  * MÊS: o mês já perde mais que PERDA_MAXIMA_MES → sem compras novas até o fim do mês (idem);
  * QUEDA: a conta caiu, desde o topo, mais que a queda de 1 em 20 anos do Monte Carlo ou que o limite do
    config, o que vier primeiro → vende tudo e PARA até você religar. Uma queda assim era improvável se a
    vantagem continuasse a mesma: é sinal de que algo mudou;
  * PARAR.txt: com esse arquivo na pasta do paper (opção 10p), tudo para na hora, até você religar (10r).
"Sem compras novas" quer dizer que nenhuma estratégia que está fora entra. Quem já está comprado segue com os
stops e as saídas de sempre, e pode trocar de moeda com o mesmo dinheiro: a pausa não põe dinheiro novo no
mercado, mas não desmonta o que já está montado.

O tamanho: cada moeda vale o tamanho normal × multiplicador, e o multiplicador é VOLATILIDADE_ALVO dividida
pela volatilidade dos últimos 30 dias dela, entre TAMANHO_MINIMO e 1. Mercado agitado, posições menores.
"""

from datetime import datetime, timezone

import numpy as np

from .formato import data_br, pct

DIA = 86_400_000
NOMES = {"dia": "do dia", "semana": "da semana", "mes": "do mês"}


def _dia(ms):
    return int(ms) // DIA * DIA


def inicio_da_semana(dia_ms):
    return _dia(dia_ms) - ((_dia(dia_ms) // DIA + 3) % 7) * DIA  # segunda-feira (01/01/1970 foi uma quinta)


def inicio_do_mes(dia_ms, mais=0):
    d = datetime.fromtimestamp(_dia(dia_ms) / 1000, tz=timezone.utc)
    ano, mes = d.year + (d.month - 1 + mais) // 12, (d.month - 1 + mais) % 12 + 1
    return int(datetime(ano, mes, 1, tzinfo=timezone.utc).timestamp() * 1000)


def fechamentos(rodadas, antes_de_ms=None):
    """O valor da conta no fim de cada dia (UTC) que teve rodada, sem o dia ainda aberto."""
    por_dia = {}
    for r in sorted(rodadas, key=lambda r: r["ts"]):
        if antes_de_ms is None or _dia(r["ts"]) < _dia(antes_de_ms):
            por_dia[_dia(r["ts"])] = float(r["total"])
    dias = sorted(por_dia)
    return np.array(dias, dtype=np.int64), np.array([por_dia[d] for d in dias], dtype=float)


def _referencia(dias, valores, inicio, inicial):
    """O valor no último fechamento antes de `inicio` (ou o capital inicial, se a conta é mais nova)."""
    k = int(np.searchsorted(dias, inicio)) - 1
    return float(valores[k]) if k >= 0 else float(inicial)


def medidas(dias, valores, inicial):
    """No último fechamento: o resultado do dia, da semana e do mês, e a queda desde o topo."""
    d, v = int(dias[-1]), float(valores[-1])
    ontem = float(valores[-2]) if len(valores) >= 2 else float(inicial)
    topo = max(float(inicial), float(np.max(valores)))
    return {"fechamento": d, "valor": v, "dia": v / ontem - 1,
            "semana": v / _referencia(dias, valores, inicio_da_semana(d), inicial) - 1,
            "mes": v / _referencia(dias, valores, inicio_do_mes(d), inicial) - 1, "queda": v / topo - 1}


def pausas(med, limites):
    """As pausas que o último fechamento pede: [(nome, até quando, perda)], a mais longa por último."""
    d = med["fechamento"]
    depois_de_amanha = d + 2 * DIA  # sem compras no dia seguinte ao fechamento, pelo menos
    fim = {"dia": depois_de_amanha, "semana": max(inicio_da_semana(d) + 7 * DIA, depois_de_amanha),
           "mes": max(inicio_do_mes(d, 1), depois_de_amanha)}
    lista = [(nome, fim[nome], med[nome]) for nome in ("dia", "semana", "mes") if med[nome] <= -limites[nome]]
    return sorted(lista, key=lambda x: x[1])


def avaliar(dias, valores, inicial, limites, anterior=None, parar=False, agora_ms=0):
    """A situação dos disjuntores agora: normal, sem compras novas (pausado) ou parado.

    `anterior` é a situação salva da última vez: uma pausa vale até o fim, mesmo que a conta se recupere,
    e uma parada só acaba quando você religa. Devolve (estado novo, eventos com o que mudou).
    """
    anterior = anterior or {}
    estado = {"situacao": "normal", "motivo": None, "pausa_ate": None, "medidas": None,
              "parado_em": anterior.get("parado_em"), "historico": list(anterior.get("historico", []))}
    med = medidas(dias, valores, inicial) if len(dias) else None
    estado["medidas"] = med
    if parar:
        estado.update(situacao="parado", motivo="você pediu para parar (arquivo PARAR.txt)")
    elif anterior.get("situacao") == "parado":
        estado.update(situacao="parado", motivo=anterior.get("motivo"))
    elif med and med["queda"] <= -limites["queda"]:
        estado.update(situacao="parado", motivo=f"a conta caiu {pct(med['queda'])} desde o topo, mais que o limite de "
                                                f"{pct(-limites['queda'])} (fechamento de {data_br(med['fechamento'])})")
    else:
        pausa_ate, motivo = anterior.get("pausa_ate"), anterior.get("motivo")
        for nome, ate, perda in pausas(med, limites) if med else []:
            if pausa_ate is None or ate > pausa_ate:
                pausa_ate, motivo = ate, (f"perda {NOMES[nome]} de {pct(perda)} (limite {pct(-limites[nome])}, "
                                          f"fechamento de {data_br(med['fechamento'])})")
        if pausa_ate is not None and pausa_ate > agora_ms:
            estado.update(situacao="pausado", motivo=motivo, pausa_ate=int(pausa_ate))
    if estado["situacao"] == "parado" and anterior.get("situacao") != "parado":
        estado["parado_em"] = int(agora_ms)
    eventos = []
    if (estado["situacao"], estado["motivo"]) != (anterior.get("situacao", "normal"), anterior.get("motivo")):
        texto = frase(estado)
        estado["historico"].append({"ms": int(agora_ms), "situacao": estado["situacao"], "texto": texto})
        estado["historico"] = estado["historico"][-60:]
        eventos.append({"ms": int(agora_ms), "tipo": f"disjuntor-{estado['situacao']}", "texto": texto})
    return estado, eventos


def frase(estado):
    if estado["situacao"] == "parado":
        return f"Disjuntores: PARADO, vende tudo e não compra mais até você religar (opção 10r). Motivo: {estado['motivo']}."
    if estado["situacao"] == "pausado":
        return (f"Disjuntores: sem compras novas até {data_br(estado['pausa_ate'] - DIA)} (inclusive). "
                f"Motivo: {estado['motivo']}.")
    return "Disjuntores: normal."


def religar(estado, agora_ms):
    """Tira a parada (você conferiu o que aconteceu). A pausa de dia, semana ou mês continua valendo."""
    estado = dict(estado)
    estado.update(situacao="normal", motivo=None, parado_em=None)
    texto = "Disjuntores: religado à mão. As compras voltam a valer."
    estado["historico"] = list(estado.get("historico", [])) + [{"ms": int(agora_ms), "situacao": "normal", "texto": texto}]
    return estado, [{"ms": int(agora_ms), "tipo": "disjuntor-religado", "texto": texto}]


def volatilidade(retornos_diarios, janela=30):
    """Volatilidade ao ano dos últimos `janela` dias (None sem dados suficientes)."""
    r = np.asarray(retornos_diarios, dtype=float)[-janela:]
    r = r[np.isfinite(r)]
    if len(r) < max(10, janela // 2):
        return None
    return float(np.std(r, ddof=1) * np.sqrt(365))


def multiplicador(retornos_diarios, alvo, minimo, janela=30):
    """Quanto da fatia uma compra nova usa: alvo ÷ volatilidade, entre `minimo` e 1 (1 sem dados)."""
    vol = volatilidade(retornos_diarios, janela)
    if vol is None or vol <= 0:
        return 1.0
    return float(min(1.0, max(minimo, alvo / vol)))


def simular(m, colunas, limites, alvo, minimo, janela, taxa, slippage):
    """Os disjuntores no histórico de um conjunto de estratégias da matriz (em partes iguais).

    A conta "sem" segue as estratégias como elas são. A conta "com" aplica, dia a dia, só com o que já
    se sabia: compras bloqueadas nas pausas (a estratégia que ia entrar fica em caixa até a próxima saída
    dela), a parada pela queda (vende tudo e fica parada até o fim) e o tamanho pela volatilidade da
    própria conta (na simulação o multiplicador vale para a carteira inteira, todo dia, pagando o custo
    de ajustar; ao vivo, na etapa 11, cada moeda tem o próprio, conferido a cada fechamento).
    """
    colunas = list(colunas)
    n, t_dias = len(colunas), len(m.dias)
    dias = m.dias
    entradas = np.zeros((t_dias, n), dtype=bool)
    for k, c in enumerate(colunas):
        e = np.asarray(m.entradas[c], dtype=np.int64)
        entradas[e[e < t_dias], k] = True
    comprado = m.comprado[:, colunas] if n else np.zeros((t_dias, 0), dtype=bool)
    r = m.retornos[:, colunas] if n else np.zeros((t_dias, 0))
    sem, com = np.empty(t_dias), np.empty(t_dias)
    fatia_sem, fatia_com = np.full(n, 1.0 / max(n, 1)), np.full(n, 1.0 / max(n, 1))
    bloqueada = np.zeros(n, dtype=bool)
    valor, exposicao_antes = 1.0, 1.0
    pausa_ate, parado_em = None, None
    eventos, dias_pausados, retornos_com, exposicoes = [], 0, [], []
    sair = (1 - slippage) * (1 - taxa)
    for t in range(t_dias):
        if n == 0:
            sem[t] = com[t] = 1.0
            continue
        fatia_sem = fatia_sem * (1 + r[t])
        sem[t] = fatia_sem.sum()
        if parado_em is not None:
            com[t] = valor
            continue
        if t > 0:  # o que o fechamento de ontem decide para hoje
            med = medidas(dias[:t], com[:t], 1.0)
            if med["queda"] <= -limites["queda"]:
                parado_em = t
                investido = float(fatia_com[comprado[t - 1]].sum() / fatia_com.sum()) * exposicao_antes
                valor *= 1 - investido * (1 - sair)  # vende o que estava comprado, pagando a saída
                eventos.append({"dia": int(dias[t]), "tipo": "parado", "texto": f"Parado: queda de {pct(med['queda'])}"})
                com[t] = valor
                continue
            for nome, ate, perda in pausas(med, limites):
                if pausa_ate is None or ate > pausa_ate:
                    if pausa_ate is None or pausa_ate <= dias[t]:
                        eventos.append({"dia": int(dias[t]), "tipo": nome,
                                        "texto": f"Pausa: perda {NOMES[nome]} de {pct(perda)}"})
                    pausa_ate = ate
        pausado = pausa_ate is not None and dias[t] < pausa_ate
        dias_pausados += int(pausado)
        antes = comprado[t - 1] if t > 0 else np.zeros(n, dtype=bool)
        bloqueada |= pausado & entradas[t] & ~antes
        hoje = np.where(bloqueada, 0.0, r[t])
        bloqueada &= comprado[t]  # quem saiu hoje fica livre a partir de amanhã
        anterior = fatia_com.sum()
        fatia_com = fatia_com * (1 + hoje)
        r_carteira = fatia_com.sum() / anterior - 1
        exposicao = multiplicador(retornos_com, alvo, minimo, janela)
        exposicoes.append(exposicao)
        custo = abs(exposicao - exposicao_antes) * (taxa + slippage)
        valor *= (1 + exposicao * r_carteira) * (1 - custo)
        exposicao_antes = exposicao
        retornos_com.append(exposicao * r_carteira)
        com[t] = valor
    exposicoes = np.asarray(exposicoes, dtype=float)
    return {"dias": dias, "sem": sem, "com": com, "eventos": eventos, "dias_pausados": dias_pausados,
            "parado_em": int(dias[parado_em]) if parado_em is not None else None,
            "dias_menores": int((exposicoes < 1).sum()), "tamanho_medio": float(exposicoes.mean()) if len(exposicoes) else 1.0,
            "tempo_comprado": float(comprado.any(axis=1).mean()) if n else 0.0}
