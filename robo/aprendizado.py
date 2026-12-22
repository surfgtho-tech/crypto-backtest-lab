"""
Aprende sozinho (etapa 9): a campeã e as desafiantes.

A CAMPEÃ é o conjunto de estratégias da cesta que o radar acompanha. A cada APRENDER_A_CADA_DIAS, o robô
refaz a escolha da etapa 7 com os 12 meses mais recentes. Se a escolha mudou, ela vira uma DESAFIANTE:
entra em teste no dia seguinte, em dados que ela nunca viu, lado a lado com a campeã.

A desafiante só toma o lugar da campeã com prova fora da amostra. Ela é julgada em marcos fixos: com
APRENDER_DIAS_MINIMOS dias de dados novos e depois a cada APRENDER_A_CADA_DIAS dias, até
APRENDER_DIAS_MAXIMOS (90, 120, 150 e 180 dias, com os valores padrão). Em cada marco, ela precisa:
  * estar na frente da campeã no período dela;
  * ter p menor que (1 − APRENDER_CONFIANCA), dividido pelo número de marcos (olhar várias vezes dá mais
    chances à sorte, então cada olhada vale menos) e pelo número de desafiantes julgadas no mesmo dia.
    O p vem do bootstrap estacionário da diferença dia a dia entre as duas;
  * ter a queda máxima no período dentro do limite da carteira (a queda_maxima do FUNIL).
Assim, uma desafiante sem vantagem nenhuma passa por sorte em no máximo 1 de cada 20 vezes (com 95%).
Quem não provar até o último marco sai do teste. Tudo fica no histórico, e dá para voltar à campeã anterior.

Nada aqui olha o futuro: cada desafiante é escolhida só com os dias antes do "desde" dela, e julgada só
com os dias a partir dele.
"""

import json

import numpy as np
import pandas as pd

from . import walkforward
from .estatistica import indices_bootstrap
from .formato import data_br, pct
from .matriz import DIA

VERSAO = 1
MAXIMO_DE_EVENTOS = 60
MAXIMO_DE_ENCERRADAS = 40


def chave(e):
    return f"{e['familia']}|{json.dumps(e['parametros'], sort_keys=True)}"


def mesmo_conjunto(a, b):
    return {chave(x) for x in a} == {chave(x) for x in b}


def nomes(estrategias):
    return "; ".join(e["descricao"] for e in estrategias) or "nenhuma (fica em caixa)"


def novo_estado(estrategias, desde_ms, motivo, agora_ms):
    return {"versao": VERSAO, "criado_ms": int(agora_ms), "proximo_id": 1,
            "campea": {"estrategias": list(estrategias), "desde": int(desde_ms), "motivo": motivo},
            "desafiantes": [], "encerradas": [], "historico": [], "eventos": [],
            "ultima_escolha": int(desde_ms), "ultima_rodada": None}


def colunas(m, estrategias):
    """As colunas da matriz de cada estratégia; as que não estão mais na grade voltam em `faltando`."""
    achadas, faltando = [], []
    for e in estrategias:
        k = m.coluna("CESTA", "1d", e["familia"], e["parametros"])
        (achadas if k is not None else faltando).append(k if k is not None else e["descricao"])
    return achadas, faltando


def curva(m, estrategias, inicio_ms, fim_ms, taxa, slippage):
    """Quanto 1 vale em cada dia de [inicio, fim), com as estratégias em partes iguais (sem nenhuma: caixa)."""
    a, b = m.periodo(inicio_ms, fim_ms)
    if b <= a:
        return m.dias[a:b], np.ones(0)
    cols, _ = colunas(m, estrategias)
    if not cols:
        return m.dias[a:b], np.ones(b - a)
    eq = walkforward.valores_no_teste(m, cols, {"teste": (inicio_ms, fim_ms)}, taxa, slippage)
    return m.dias[a:b], eq.mean(axis=1)


def retornos(valores):
    valores = np.asarray(valores, dtype=float)
    return valores / np.r_[1.0, valores[:-1]] - 1


def queda_maxima(valores):
    valores = np.asarray(valores, dtype=float)
    if not len(valores):
        return 0.0
    topo = np.maximum(np.maximum.accumulate(valores), 1.0)
    return float(min((valores / topo - 1).min(), 0.0))


def prova(r_desafiante, r_campea, amostras, bloco, rng):
    """p do teste "a desafiante ganha da campeã por mais que a sorte explica" (uma cauda).

    Bootstrap estacionário da diferença dia a dia, centrada em zero (o mundo em que nenhuma das duas é
    melhor): p é a parte dos históricos sorteados em que a média chega onde a de verdade chegou.
    """
    d = np.asarray(r_desafiante, dtype=float) - np.asarray(r_campea, dtype=float)
    if len(d) < 2 or not np.isfinite(d).all():
        return 1.0
    media = float(d.mean())
    if np.allclose(d, d[0]):
        return 0.0 if media > 0 else 1.0
    idx = indices_bootstrap(len(d), len(d), amostras, bloco, rng)
    sorteadas = (d - media)[idx].mean(axis=1)
    return float((sorteadas >= media).mean())


def escolher(m, busca, quantas, minimo_operacoes, treino_meses):
    """O que a etapa 7 escolheria hoje, olhando só os últimos `treino_meses` meses."""
    fim = pd.Timestamp(int(m.dias[-1]) + DIA, unit="ms", tz="UTC")
    janela = {"treino": (walkforward._ms(fim - pd.DateOffset(months=treino_meses)), walkforward._ms(fim))}
    escolhidas, tabela = walkforward.escolher(m, janela, busca, quantas, quantas, minimo_operacoes)
    return [{"familia": tabela.loc[k, "familia"], "parametros": json.loads(tabela.loc[k, "parametros"]),
             "descricao": tabela.loc[k, "descricao"]} for k in escolhidas]


def _evento(estado, agora_ms, tipo, texto):
    estado["eventos"].append({"ms": int(agora_ms), "tipo": tipo, "texto": texto})
    estado["eventos"] = estado["eventos"][-MAXIMO_DE_EVENTOS:]
    return texto


def _encerrar(estado, d, situacao, motivo, fim_ms):
    d.update(situacao=situacao, motivo=motivo, encerrada_em=int(fim_ms))
    estado["encerradas"].append(d)
    estado["encerradas"] = estado["encerradas"][-MAXIMO_DE_ENCERRADAS:]


def _promover(estado, d, fim_ms, agora_ms, motivo):
    antiga = estado["campea"]
    estado["historico"].append({**antiga, "ate": int(fim_ms), "motivo_saida": motivo})
    estado["campea"] = {"estrategias": d["estrategias"], "desde": int(fim_ms), "motivo": motivo,
                        "em_teste_desde": d["desde"], "id": d["id"]}


def marcos(p):
    """Quantas vezes cada desafiante pode ser julgada (90, 120, 150 e 180 dias, com os valores padrão)."""
    return (p["dias_maximos"] - p["dias_minimos"]) // p["a_cada_dias"] + 1


def marco_de(dias, p):
    """O marco que estes dias de dados novos alcançaram (0 = o primeiro), ou None se nenhum."""
    if dias < p["dias_minimos"]:
        return None
    k = (dias - p["dias_minimos"]) // p["a_cada_dias"]
    return int(k) if k < marcos(p) else None


def proximo_marco(dias, p):
    """Com quantos dias de dados novos vem o próximo julgamento, ou None se não há mais."""
    if dias < p["dias_minimos"]:
        return p["dias_minimos"]
    k = (dias - p["dias_minimos"]) // p["a_cada_dias"] + 1
    return p["dias_minimos"] + k * p["a_cada_dias"] if k < marcos(p) else None


def julgar(estado, m, p, fim_ms, rng_de):
    """Mede cada desafiante contra a campeã no período dela e julga quem chegou num marco ainda não julgado.

    Devolve a lista de medidas, sem mexer no estado. Se o PC ficou desligado e um marco passou sem
    julgamento, ele não é recuperado depois: olhar menos vezes só deixa a prova mais rigorosa.
    """
    medidas = []
    for d in estado["desafiantes"]:
        a, b = m.periodo(d["desde"], fim_ms)
        dias = b - a
        medida = {"id": d["id"], "dias": dias, "resultado": None, "campea": None, "queda": None, "p": None,
                  "marco": None}
        if dias >= 1:
            _, vd = curva(m, d["estrategias"], d["desde"], fim_ms, p["taxa"], p["slippage"])
            _, vc = curva(m, estado["campea"]["estrategias"], d["desde"], fim_ms, p["taxa"], p["slippage"])
            medida.update(resultado=float(vd[-1] - 1), campea=float(vc[-1] - 1), queda=queda_maxima(vd))
            k = marco_de(dias, p)
            if k is not None and k not in d.get("marcos_julgados", []):
                medida["marco"] = k
                medida["p"] = prova(retornos(vd), retornos(vc), p["amostras"], p["bloco"], rng_de(d["id"], dias))
        medidas.append(medida)
    agora = [x for x in medidas if x["marco"] is not None]
    limite = (1 - p["confianca"]) / marcos(p) / max(len(agora), 1)
    for x in medidas:
        x["limite"] = limite if x["marco"] is not None else None
        x["passou"] = bool(x["marco"] is not None and x["p"] <= limite and x["resultado"] > x["campea"]
                           and x["queda"] >= -p["limite_queda"])
    return medidas


def rodada(estado, m, p, agora_ms, semente=0):
    """Uma rodada: talvez uma desafiante nova, o julgamento de todas, promoção e descarte. Devolve os eventos."""
    ultimo = int(m.dias[-1])
    fim = ultimo + DIA
    eventos = []
    if estado.get("ultima_rodada") is not None and ultimo < estado["ultima_rodada"]:
        raise SystemExit("Os dados de agora terminam antes da última rodada da etapa 9. Confira a pasta dados/.")

    _, faltando = colunas(m, estado["campea"]["estrategias"])
    if faltando:
        eventos.append(_evento(estado, agora_ms, "aviso", "Estratégias da campeã que não estão mais na grade "
                                                          f"(fica em caixa nessa parte): {'; '.join(faltando)}."))

    # 1) a escolha do mês: vira desafiante se for diferente da campeã e das que já estão em teste
    if fim - estado["ultima_escolha"] >= p["a_cada_dias"] * DIA:
        estado["ultima_escolha"] = fim
        nova = escolher(m, p["busca"], p["quantas"], p["minimo_operacoes"], p["treino_meses"])
        iguais = [estado["campea"]["estrategias"]] + [d["estrategias"] for d in estado["desafiantes"]]
        if not nova:
            eventos.append(_evento(estado, agora_ms, "escolha", "Escolha do mês: nenhuma combinação passou no treino; "
                                                                "nada novo para testar."))
        elif any(mesmo_conjunto(nova, x) for x in iguais):
            eventos.append(_evento(estado, agora_ms, "escolha", "Escolha do mês: igual a uma que já está valendo ou "
                                                                "em teste; nada novo."))
        else:
            d = {"id": estado["proximo_id"], "estrategias": nova, "desde": fim, "criada_em": int(agora_ms),
                 "situacao": "em teste"}
            estado["proximo_id"] += 1
            estado["desafiantes"].append(d)
            if len(estado["desafiantes"]) > p["maximo_desafiantes"]:
                velha = estado["desafiantes"].pop(0)
                _encerrar(estado, velha, "descartada", "saiu para dar lugar a uma mais nova", fim)
            eventos.append(_evento(estado, agora_ms, "nova", f"Desafiante {d['id']} entrou em teste a partir de "
                                                             f"{data_br(fim)}: {nomes(nova)}."))

    # 2) o julgamento: só com os dias a partir do "desde" de cada uma
    medidas = julgar(estado, m, p, fim, lambda i, dias: np.random.default_rng([semente, i, dias]))
    por_id = {x["id"]: x for x in medidas}
    for d in estado["desafiantes"]:
        x = d["medida"] = por_id[d["id"]]
        if x["marco"] is not None:
            d.setdefault("marcos_julgados", []).append(x["marco"])
            d["ultimo_julgamento"] = {k: x[k] for k in ("dias", "resultado", "campea", "queda", "p", "limite", "passou")}
    passaram = sorted((x for x in medidas if x["passou"]), key=lambda x: (x["p"], -(x["resultado"] - x["campea"])))
    if passaram:
        x = passaram[0]
        d = next(d for d in estado["desafiantes"] if d["id"] == x["id"])
        motivo = (f"desafiante {d['id']} provou em {x['dias']} dias de dados novos: {pct(x['resultado'])} contra "
                  f"{pct(x['campea'])} da campeã, p = {x['p']:.4f} (precisava ficar abaixo de {x['limite']:.4f})")
        _promover(estado, d, fim, agora_ms, motivo)
        estado["desafiantes"].remove(d)
        _encerrar(estado, d, "promovida", motivo, fim)
        eventos.append(_evento(estado, agora_ms, "troca", f"Troca de estratégia: {motivo}. Nova campeã: "
                                                          f"{nomes(d['estrategias'])}."))
        for outra in list(estado["desafiantes"]):  # quem ficou igual à nova campeã sai do teste
            if mesmo_conjunto(outra["estrategias"], d["estrategias"]):
                estado["desafiantes"].remove(outra)
                _encerrar(estado, outra, "descartada", "ficou igual à nova campeã", fim)

    # 3) quem já passou do último julgamento sem provar sai
    for d in list(estado["desafiantes"]):
        if proximo_marco(d["medida"]["dias"], p) is None:
            motivo = f"não provou até o último julgamento ({p['dias_maximos']} dias)"
            estado["desafiantes"].remove(d)
            _encerrar(estado, d, "descartada", motivo, fim)
            eventos.append(_evento(estado, agora_ms, "descarte", f"Desafiante {d['id']} saiu do teste: {motivo}."))
    estado["ultima_rodada"] = ultimo
    return eventos


def voltar(estado, fim_ms, agora_ms):
    """Volta para a campeã anterior. A atual vai para o histórico, então voltar de novo desfaz a volta."""
    if not estado["historico"]:
        raise SystemExit("Ainda não houve troca de campeã: não há para onde voltar.")
    anterior = estado["historico"][-1]
    motivo = f"volta manual para a campeã que valia até {data_br(anterior['ate'] - DIA)}"
    estado["historico"].append({**estado["campea"], "ate": int(fim_ms), "motivo_saida": motivo})
    estado["campea"] = {"estrategias": anterior["estrategias"], "desde": int(fim_ms), "motivo": motivo}
    _evento(estado, agora_ms, "volta", f"Volta manual: {motivo}. Campeã: {nomes(anterior['estrategias'])}.")
    return estado
