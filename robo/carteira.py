"""
portfolio_run(): monta uma carteira com as sobreviventes da etapa 3.

Três passos, todos no período guardado:
  1. Ideias. Sobreviventes que sobem e descem juntas (correlação alta dos resultados de cada dia)
     são a mesma ideia com números um pouco diferentes. Fica uma só: a que veio primeiro da
     etapa 2, ou seja, a de melhor nota robusta no treino.
  2. A ideia em cada moeda. A mesma regra, com os mesmos números (nada é reajustado), testada em
     todas as moedas, com o buy & hold e os robôs aleatórios da etapa 3. Se ela só funciona na
     moeda em que foi escolhida, aumenta a chance de ter sido sorte.
  3. A carteira. O dinheiro é dividido igual entre todas as combinações ideia × moeda (as fatias).
     Cada fatia é uma conta separada, sem rebalancear. Nenhuma moeda entra ou sai olhando o
     resultado, para a carteira não ser escolhida a dedo.
"""

import json

import numpy as np
import pandas as pd

from . import backtest as bt
from . import funil
from .estrategias import ESTRATEGIAS
from .formato import num, pct
from .mineracao import nota, periodo_de_treino


def carregar_sobreviventes(caminho):
    dados = json.loads(caminho.read_text(encoding="utf-8"))
    return dados["meta"], dados["sobreviventes"]


# ---------------------------------------------------------------- 1. ideias

def retornos_diarios(timestamps, valores):
    """Resultado de cada dia (UTC), pelo valor da conta no fim do dia."""
    s = pd.Series(np.asarray(valores, dtype=float),
                  index=pd.to_datetime(np.asarray(timestamps, dtype=np.int64), unit="ms", utc=True))
    fim_do_dia = s.groupby(s.index.floor("D")).last()
    return fim_do_dia.pct_change().dropna()


def correlacao(a, b, minimo_dias=20):
    """Correlação entre dois resultados diários, só nos dias em comum. None se não der para medir
    (poucos dias juntos, ou uma das contas não se mexeu nenhuma vez)."""
    juntos = pd.concat([a, b], axis=1, join="inner").dropna()
    if len(juntos) < minimo_dias:
        return None
    x, y = juntos.iloc[:, 0], juntos.iloc[:, 1]
    if x.std() == 0 or y.std() == 0:
        return None
    return float(x.corr(y))


def juntar_em_ideias(itens, limite):
    """Agrupa as sobreviventes parecidas.

    itens: dicts com pelo menos 'diario' (resultados diários), na ordem da etapa 2.
    Cada item entra na primeira ideia cuja líder ande junto com ele (correlação >= limite);
    se não achar nenhuma, vira uma ideia nova e é a líder dela.
    Devolve [{"lider": item, "juntas": [(item, correlação), ...]}].
    """
    ideias = []
    for item in itens:
        for ideia in ideias:
            c = correlacao(ideia["lider"]["diario"], item["diario"])
            if c is not None and c >= limite:
                ideia["juntas"].append((item, c))
                break
        else:
            ideias.append({"lider": item, "juntas": []})
    return ideias


# ---------------------------------------------------------------- 2. a ideia em cada moeda

def candidata_na_moeda(regra, par):
    """A mesma regra, com os mesmos números, aplicada a outra moeda."""
    return {"par": par, "timeframe": regra["timeframe"], "familia": regra["familia"],
            "parametros": dict(regra["parametros"]), "descricao": regra["descricao"]}


def testar_no_treino(velas, candidata, fim_do_treino, capital, taxa, slippage):
    """A regra no período de treino, do jeito que a etapa 2 testou: só com as velas do treino."""
    treino = periodo_de_treino(velas, fim_do_treino)
    if len(treino) < 2:
        return None
    params = candidata["parametros"]
    sinais = {k: v for k, v in params.items() if k != "stop_loss"}
    entrada, saida, _ = ESTRATEGIAS[candidata["familia"]](treino, **sinais)
    res = bt.backtest(treino, entrada, saida, capital, taxa, slippage, params.get("stop_loss", 0) or 0)
    m = bt.metricas(res)
    return {"retorno": m["retorno"], "retorno_bh": m["retorno_bh"], "queda_maxima": m["queda_maxima"],
            "operacoes": m["operacoes"], "nota": nota(m["retorno_ano"], m["queda_maxima"]),
            "nota_bh": nota(m["retorno_ano_bh"], m["queda_maxima_bh"])}


def testar_em_cada_moeda(regra, velas, pares, inicio, fim_do_treino, capital, taxa, slippage, regras, quantos_robos):
    """Testa a regra em cada par, no período guardado, como a etapa 3 testou as candidatas.

    velas: {(par, timeframe): velas}. Devolve (resultados, pulados); cada resultado é o mesmo
    dicionário de funil.retestar, com 'par', 'propria' (é a moeda em que a regra foi escolhida)
    e o resultado no treino dentro de resultado['candidata']['treino'].
    """
    resultados, pulados = [], []
    for par in pares:
        v = velas.get((par, regra["timeframe"]))
        if v is None:
            pulados.append((par, "sem dados"))
            continue
        cand = candidata_na_moeda(regra, par)
        cand["treino"] = testar_no_treino(v, cand, fim_do_treino, capital, taxa, slippage) or {"nota": None}
        try:
            r = funil.retestar(cand, v, inicio, capital, taxa, slippage, regras, quantos_robos)
        except ValueError as erro:
            pulados.append((par, str(erro)))
            continue
        r["par"] = par
        r["propria"] = par == regra["par"]
        resultados.append(r)
    return resultados, pulados


# ---------------------------------------------------------------- 3. a carteira

def resumir(timestamps, valores, capital, investido=None):
    """Os números de uma conta (a carteira, uma fatia sozinha ou o buy & hold)."""
    ts = np.asarray(timestamps, dtype=np.int64)
    v = np.asarray(valores, dtype=float)
    dias = (int(ts[-1]) - int(ts[0])) / 86_400_000
    por_ano = bt._por_ano(dias, v[-1], capital)
    queda = float(bt.queda_do_topo(v).min())
    mensal = bt.retornos_por_periodo(ts, v, capital)
    meses = list(mensal.values())
    return {
        "capital_inicial": float(capital),
        "final": float(v[-1]),
        "lucro": float(v[-1] - capital),
        "retorno": float(v[-1] / capital - 1),
        "retorno_ano": por_ano,
        "queda_maxima": queda,
        "nota": nota(por_ano, queda),
        "pior_mes": float(min(meses)) if meses else None,
        "melhor_mes": float(max(meses)) if meses else None,
        "meses_positivos": sum(m > 0 for m in meses) / len(meses) if meses else None,
        # quanto do dinheiro estava aplicado em moeda, em média (o resto estava parado em USDT)
        "investido_medio": float(np.mean(np.asarray(investido, dtype=float) / v)) if investido is not None else 1.0,
        "mensal": mensal,
        "anual": bt.retornos_por_periodo(ts, v, capital, mensal=False),
    }


def no_mesmo_tempo(serie_ts, serie_valores, tempos, antes):
    """Coloca uma conta na linha do tempo da carteira: repete o último valor e, antes de começar, usa `antes`."""
    s = pd.Series(np.asarray(serie_valores, dtype=float), index=np.asarray(serie_ts, dtype=np.int64))
    s = s[~s.index.duplicated(keep="last")].sort_index()
    return s.reindex(np.asarray(tempos, dtype=np.int64)).ffill().fillna(antes).to_numpy(dtype=float)


def montar_carteira(fatias, capital):
    """Soma as fatias: cada uma é uma conta separada, com capital ÷ número de fatias, sem rebalancear.

    As fatias são testadas com o capital inteiro; como o backtest é proporcional ao dinheiro,
    a conta de uma fatia é esse mesmo resultado dividido pelo número de fatias.
    """
    if not fatias:
        raise ValueError("a carteira precisa de pelo menos uma fatia")
    peso = 1.0 / len(fatias)
    tempos = np.unique(np.concatenate([np.asarray(f["res"].timestamps, dtype=np.int64) for f in fatias]))
    pat = np.zeros(len(tempos))
    bh = np.zeros(len(tempos))
    investido = np.zeros(len(tempos))
    for f in fatias:
        res = f["res"]
        pat += no_mesmo_tempo(res.timestamps, res.patrimonio * peso, tempos, capital * peso)
        bh += no_mesmo_tempo(res.timestamps, res.buy_hold * peso, tempos, capital * peso)
        investido += no_mesmo_tempo(res.timestamps, res.patrimonio * res.posicionado * peso, tempos, 0.0)
    return {
        "timestamps": tempos,
        "patrimonio": pat,
        "buy_hold": bh,
        "investido": investido,
        "resumo": resumir(tempos, pat, capital, investido),
        "resumo_bh": resumir(tempos, bh, capital),
        "peso": peso,
        "capital_por_fatia": capital * peso,
        "fatias": len(fatias),
        "contribuicoes": [(f["m"]["final"] - capital) * peso for f in fatias],
        "operacoes": sum(f["m"]["operacoes"] for f in fatias),
        "taxas": sum(f["m"]["taxas"] for f in fatias) * peso,
    }


def matriz_de_correlacao(fatias, campo="patrimonio"):
    """Correlação entre os resultados diários de cada par de fatias; e a média fora da diagonal.

    campo="patrimonio" compara as contas do robô; campo="buy_hold", as próprias moedas.
    """
    diarios = [retornos_diarios(f["res"].timestamps, getattr(f["res"], campo)) for f in fatias]
    n = len(fatias)
    matriz = [[None] * n for _ in range(n)]
    for i in range(n):
        matriz[i][i] = 1.0
        for j in range(i + 1, n):
            matriz[i][j] = matriz[j][i] = correlacao(diarios[i], diarios[j])
    fora = [matriz[i][j] for i in range(n) for j in range(i + 1, n) if matriz[i][j] is not None]
    return matriz, (float(np.mean(fora)) if fora else None)


# ---------------------------------------------------------------- o que os números querem dizer

def observacoes(carteira, so_a_melhor, por_ideia, ideias, media_correlacao):
    """Frases curtas sobre o resultado. Lista de (tipo, texto), tipo = 'bom', 'ruim' ou 'atencao'."""
    obs = []
    c, s, bh = carteira["resumo"], so_a_melhor, carteira["resumo_bh"]
    par_melhor = ideias[0]["lider"]["sobrevivente"]["par"]

    for k, (ideia, resultados) in enumerate(zip(ideias, por_ideia), 1):
        regra = ideia["lider"]["sobrevivente"]
        nome = f"A ideia {k}" if len(ideias) > 1 else "A ideia"
        outras = [r for r in resultados if not r["propria"]]
        if not outras:
            continue
        lucraram = [r for r in outras if r["m"]["retorno"] > 0]
        uma = len(outras) == 1
        if not lucraram:
            onde = f"na outra moeda ({outras[0]['par']})" if uma else f"em nenhuma das {len(outras)} outras moedas"
            obs.append(("ruim", f"{nome} não lucrou {onde}, com os mesmos números. "
                                f"Isso aumenta a chance de o resultado na {regra['par']} ter sido sorte."))
        elif len(lucraram) == len(outras):
            onde = f"na outra moeda ({outras[0]['par']})" if uma else f"nas outras {len(outras)} moedas"
            obs.append(("bom", f"{nome} lucrou também {onde}, com os mesmos números: "
                               "bom sinal de que ela não depende de uma moeda só."))
        else:
            obs.append(("atencao", f"Fora da {regra['par']}, {nome.lower()} lucrou em {len(lucraram)} de {len(outras)} moedas."))
        melhor_que_bh = [r for r in resultados if r["m"]["retorno"] > r["m"]["retorno_bh"]]
        if len(melhor_que_bh) == len(resultados):
            obs.append(("bom", f"Em todas as {len(resultados)} moedas, {nome.lower()} terminou melhor que só comprar e segurar."))
        else:
            obs.append(("atencao", f"{nome} terminou melhor que só comprar e segurar em {len(melhor_que_bh)} "
                                   f"de {len(resultados)} moedas."))

    if c["retorno"] > bh["retorno"]:
        obs.append(("bom", f"A carteira ganhou do buy & hold das mesmas moedas: {pct(c['retorno'])} contra {pct(bh['retorno'])}."))
    else:
        obs.append(("ruim", f"A carteira perdeu para o buy & hold das mesmas moedas: {pct(c['retorno'])} contra {pct(bh['retorno'])}."))

    if c["retorno"] < s["retorno"]:
        obs.append(("atencao", f"Dividir entre as moedas rendeu menos que deixar tudo na {par_melhor}: {pct(c['retorno'])} "
                               f"contra {pct(s['retorno'])}. Só que a {par_melhor} foi escolhida justamente por ter ido bem "
                               "neste período (foi nele que ela sobreviveu ao funil), então o número dela sozinha é otimista."))
    else:
        obs.append(("bom", f"Dividir entre as moedas rendeu mais que deixar tudo na {par_melhor}: {pct(c['retorno'])} "
                           f"contra {pct(s['retorno'])}."))

    if c["queda_maxima"] > s["queda_maxima"] + 0.02:
        obs.append(("bom", f"A queda máxima da carteira foi menor: {pct(c['queda_maxima'])} contra "
                           f"{pct(s['queda_maxima'])} da {par_melhor} sozinha."))
    elif c["queda_maxima"] < s["queda_maxima"] - 0.02:
        obs.append(("atencao", f"A queda máxima da carteira foi maior: {pct(c['queda_maxima'])} contra "
                               f"{pct(s['queda_maxima'])} da {par_melhor} sozinha."))

    if media_correlacao is not None and carteira["fatias"] > 1:
        texto = f"correlação média de {num(media_correlacao, 2)} entre as fatias"
        if media_correlacao >= 0.6:
            obs.append(("atencao", f"As fatias andam muito juntas ({texto}): dividir o dinheiro protege menos do que parece."))
        elif media_correlacao <= 0.3:
            obs.append(("bom", f"As fatias andam pouco juntas ({texto}): dividir o dinheiro ajuda a suavizar a conta."))
        else:
            obs.append(("atencao", f"As fatias andam juntas em parte ({texto}): dividir ajuda, mas não muito."))
    return obs


# ---------------------------------------------------------------- arquivo para a etapa 5

def _numero(x):
    return None if x is None or (isinstance(x, float) and np.isnan(x)) else float(x)


def _resumo_json(r):
    chaves = ("final", "lucro", "retorno", "retorno_ano", "queda_maxima", "nota", "pior_mes", "melhor_mes",
              "meses_positivos", "investido_medio")
    return {k: _numero(r[k]) for k in chaves}


def salvar_carteira(caminho, meta, ideias, por_ideia, carteira, so_a_melhor):
    """Grava a carteira num JSON que a etapa 5 (paper trading) vai ler."""
    lista_ideias, fatias = [], []
    for k, (ideia, resultados) in enumerate(zip(ideias, por_ideia), 1):
        s = ideia["lider"]["sobrevivente"]
        lista_ideias.append({
            "ideia": k, "par": s["par"], "timeframe": s["timeframe"], "familia": s["familia"],
            "parametros": s["parametros"], "descricao": s["descricao"],
            "juntas": [{"par": i["sobrevivente"]["par"], "timeframe": i["sobrevivente"]["timeframe"],
                        "parametros": i["sobrevivente"]["parametros"], "descricao": i["sobrevivente"]["descricao"],
                        "correlacao": _numero(corr)} for i, corr in ideia["juntas"]],
        })
        for r in resultados:
            cand, m = r["candidata"], r["m"]
            fatias.append({
                "ideia": k, "par": cand["par"], "timeframe": cand["timeframe"], "familia": cand["familia"],
                "parametros": cand["parametros"], "descricao": cand["descricao"],
                "peso": carteira["peso"], "capital": carteira["capital_por_fatia"],
                "guardado": {"retorno": _numero(m["retorno"]), "retorno_bh": _numero(m["retorno_bh"]),
                             "queda_maxima": _numero(m["queda_maxima"]), "operacoes": int(m["operacoes"]),
                             "acaso": _numero(r["acaso"]), "passaria_no_funil": bool(r["sobreviveu"])},
            })
    dados = {"meta": meta, "ideias": lista_ideias, "fatias": fatias,
             "carteira": _resumo_json(carteira["resumo"]), "buy_hold": _resumo_json(carteira["resumo_bh"]),
             "so_a_melhor": {**_resumo_json(so_a_melhor), "par": ideias[0]["lider"]["sobrevivente"]["par"]}}
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    return caminho
