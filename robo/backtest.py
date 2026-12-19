"""
Motor de backtest: repete a estratégia vela por vela no passado, como se fosse ao vivo.

Regras (as mesmas de um robô de verdade):
  1. O sinal aparece no FECHAMENTO de uma vela e a ordem entra na ABERTURA da seguinte.
     Assim o robô nunca usa uma informação que ainda não existia ("ver o futuro").
  2. Só compra e vende (não aposta na queda). Cada compra usa todo o dinheiro do par.
  3. Toda ordem paga TAXA e perde um pouco no preço (SLIPPAGE).
  4. O stop é conferido dentro de cada vela pela mínima. Se o preço já abrir abaixo
     do stop, a venda sai na abertura, que é pior. Igual na vida real.
"""

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .formato import moeda, pct


@dataclass
class Operacao:
    entrada_ts: int
    saida_ts: int
    preco_entrada: float
    preco_saida: float
    quantidade: float
    investido: float  # dinheiro que saiu do caixa na compra (taxa incluída)
    recebido: float   # dinheiro que voltou para o caixa na venda (taxa já descontada)
    taxas: float
    motivo: str       # "sinal", "stop" ou "fim do teste"

    @property
    def lucro(self):
        return self.recebido - self.investido

    @property
    def retorno(self):
        return self.recebido / self.investido - 1


@dataclass
class Resultado:
    timestamps: np.ndarray   # em ms, um por vela
    patrimonio: np.ndarray   # quanto a conta valia no fechamento de cada vela
    buy_hold: np.ndarray     # quanto valeria só comprando na 1ª vela e segurando
    posicionado: np.ndarray  # True nas velas em que o robô estava comprado
    operacoes: list
    capital_inicial: float
    taxas_total: float


def backtest(velas, entrada, saida, capital_inicial=1000.0, taxa=0.001, slippage=0.0005, stop_loss=0.0):
    n = len(velas)
    if n < 2:
        raise ValueError("Poucas velas para testar (precisa de pelo menos 2).")
    # Listas comuns do Python são bem mais rápidas que arrays numpy num laço vela a vela
    # (importa na etapa 2, que roda milhares de backtests).
    fecha_np = velas["close"].to_numpy(dtype=float)
    ts_np = velas["timestamp"].to_numpy(dtype=np.int64)
    abre = velas["open"].to_numpy(dtype=float).tolist()
    minima = velas["low"].to_numpy(dtype=float).tolist()
    fecha = fecha_np.tolist()
    ts = ts_np.tolist()
    sinal_entrada = np.asarray(entrada, dtype=bool).tolist()
    sinal_saida = np.asarray(saida, dtype=bool).tolist()

    patrimonio = [0.0] * n
    posicionado = [False] * n
    operacoes = []
    caixa = float(capital_inicial)
    qtd = 0.0
    taxas_total = 0.0
    comprar = vender = False
    aberta = None  # a operação em andamento
    stop = None

    def fechar(i, preco_base, motivo):
        nonlocal caixa, qtd, taxas_total, aberta
        preco = preco_base * (1 - slippage)
        bruto = qtd * preco
        custo = bruto * taxa
        caixa += bruto - custo
        taxas_total += custo
        operacoes.append(Operacao(
            entrada_ts=aberta["ts"], saida_ts=int(ts[i]),
            preco_entrada=aberta["preco"], preco_saida=preco, quantidade=qtd,
            investido=aberta["investido"], recebido=bruto - custo,
            taxas=aberta["taxa"] + custo, motivo=motivo,
        ))
        qtd = 0.0
        aberta = None

    for i in range(n):
        # 1) ordens marcadas no fechamento anterior executam na abertura desta vela
        if vender and aberta is not None:
            fechar(i, abre[i], "sinal")
        if comprar and aberta is None:
            preco = abre[i] * (1 + slippage)
            custo = caixa * taxa
            qtd = (caixa - custo) / preco
            aberta = {"ts": int(ts[i]), "preco": preco, "investido": caixa, "taxa": custo}
            taxas_total += custo
            caixa = 0.0
            stop = preco * (1 - stop_loss) if stop_loss > 0 else None
        comprar = vender = False

        # 2) stop: o preço encostou no limite durante a vela?
        if aberta is not None and stop is not None and minima[i] <= stop:
            fechar(i, min(abre[i], stop), "stop")

        # 3) sinal no fechamento -> ordem na próxima abertura
        if aberta is not None:
            vender = bool(sinal_saida[i])
        else:
            comprar = bool(sinal_entrada[i])

        patrimonio[i] = caixa + qtd * fecha[i]
        posicionado[i] = aberta is not None

    if aberta is not None:  # o teste acabou com a posição aberta: vende no último preço
        fechar(n - 1, fecha[n - 1], "fim do teste")
        patrimonio[n - 1] = caixa

    # Buy & hold: compra na 1ª abertura, segura e vende no último fechamento (mesmos custos).
    qtd_bh = capital_inicial * (1 - taxa) / (abre[0] * (1 + slippage))
    buy_hold = qtd_bh * fecha_np
    buy_hold[-1] = qtd_bh * fecha_np[-1] * (1 - slippage) * (1 - taxa)

    return Resultado(ts_np, np.array(patrimonio), buy_hold, np.array(posicionado, dtype=bool),
                     operacoes, float(capital_inicial), taxas_total)


def queda_do_topo(valores):
    """Para cada momento: quanto a conta está abaixo do maior valor que já teve (0 a -1)."""
    valores = np.asarray(valores, dtype=float)
    return valores / np.maximum.accumulate(valores) - 1


def _maior_sequencia(marcas):
    maior = atual = 0
    for m in marcas:
        atual = atual + 1 if m else 0
        maior = max(maior, atual)
    return maior


def _por_ano(dias, final, capital):
    anos = dias / 365.25
    if anos < 0.5 or final <= 0:
        return None
    return (final / capital) ** (1 / anos) - 1


def metricas(res):
    cap = res.capital_inicial
    eq, bh = res.patrimonio, res.buy_hold
    ops = res.operacoes
    rets = np.array([op.retorno for op in ops], dtype=float)
    lucros = np.array([op.lucro for op in ops], dtype=float)
    ganhos, perdas = rets[rets > 0], rets[rets <= 0]
    soma_ganhos = float(lucros[lucros > 0].sum())
    soma_perdas = float(-lucros[lucros <= 0].sum())
    dias = (int(res.timestamps[-1]) - int(res.timestamps[0])) / 86_400_000
    ganho_medio = float(ganhos.mean()) if len(ganhos) else None
    perda_media = float(perdas.mean()) if len(perdas) else None
    return {
        "inicio": int(res.timestamps[0]),
        "fim": int(res.timestamps[-1]),
        "dias": dias,
        "capital_inicial": cap,
        "final": float(eq[-1]),
        "lucro": float(eq[-1] - cap),
        "retorno": float(eq[-1] / cap - 1),
        "retorno_ano": _por_ano(dias, eq[-1], cap),
        "final_bh": float(bh[-1]),
        "retorno_bh": float(bh[-1] / cap - 1),
        "retorno_ano_bh": _por_ano(dias, bh[-1], cap),
        "operacoes": len(ops),
        "vencedoras": int(len(ganhos)),
        "perdedoras": int(len(perdas)),
        "acerto": len(ganhos) / len(ops) if ops else None,
        "ganho_medio": ganho_medio,
        "perda_media": perda_media,
        "payoff": ganho_medio / abs(perda_media) if ganho_medio is not None and perda_media else None,
        "fator_lucro": soma_ganhos / soma_perdas if soma_perdas > 0 else None,
        "soma_ganhos": soma_ganhos,
        "soma_perdas": soma_perdas,
        "queda_maxima": float(queda_do_topo(eq).min()),
        "queda_maxima_bh": float(queda_do_topo(bh).min()),
        "taxas": float(res.taxas_total),
        "tempo_posicionado": float(res.posicionado.mean()),
        "melhor": float(rets.max()) if len(rets) else None,
        "pior": float(rets.min()) if len(rets) else None,
        "perdas_seguidas": _maior_sequencia(rets <= 0),
        "stops": sum(1 for op in ops if op.motivo == "stop"),
        "duracao_media_h": float(np.mean([(op.saida_ts - op.entrada_ts) / 3_600_000 for op in ops])) if ops else None,
    }


def retornos_por_periodo(timestamps, valores, capital_inicial, mensal=True):
    """Retorno de cada mês (ou ano): valor no fim do período ÷ valor no fim do anterior."""
    s = pd.Series(np.asarray(valores, dtype=float), index=pd.to_datetime(np.asarray(timestamps), unit="ms", utc=True))
    chaves = [s.index.year, s.index.month] if mensal else [s.index.year]
    fim = s.groupby(chaves).last()
    anterior = fim.shift(1)
    anterior.iloc[0] = capital_inicial
    ret = fim / anterior - 1
    if mensal:
        return {(int(a), int(m)): float(v) for (a, m), v in ret.items()}
    return {int(a): float(v) for a, v in ret.items()}


def combinar(resultados, capital_inicial):
    """Soma as contas de todos os pares, como se fossem uma carteira só."""
    eq = pd.DataFrame({r["par"]: pd.Series(r["res"].patrimonio, index=r["res"].timestamps) for r in resultados})
    bh = pd.DataFrame({r["par"]: pd.Series(r["res"].buy_hold, index=r["res"].timestamps) for r in resultados})
    # antes de um par começar, o dinheiro dele está parado no caixa
    eq = eq.sort_index().ffill().fillna(capital_inicial)
    bh = bh.sort_index().ffill().fillna(capital_inicial)
    total_eq, total_bh = eq.sum(axis=1), bh.sum(axis=1)
    cap = capital_inicial * len(resultados)
    ops = sum(r["m"]["operacoes"] for r in resultados)
    vencedoras = sum(r["m"]["vencedoras"] for r in resultados)
    soma_ganhos = sum(r["m"]["soma_ganhos"] for r in resultados)
    soma_perdas = sum(r["m"]["soma_perdas"] for r in resultados)
    ts = total_eq.index.to_numpy(dtype=np.int64)
    dias = (int(ts[-1]) - int(ts[0])) / 86_400_000
    return {
        "timestamps": ts,
        "patrimonio": total_eq.to_numpy(dtype=float),
        "buy_hold": total_bh.to_numpy(dtype=float),
        "capital_inicial": cap,
        "final": float(total_eq.iloc[-1]),
        "lucro": float(total_eq.iloc[-1] - cap),
        "retorno": float(total_eq.iloc[-1] / cap - 1),
        "retorno_ano": _por_ano(dias, total_eq.iloc[-1], cap),
        "retorno_bh": float(total_bh.iloc[-1] / cap - 1),
        "retorno_ano_bh": _por_ano(dias, total_bh.iloc[-1], cap),
        "operacoes": ops,
        "acerto": vencedoras / ops if ops else None,
        "fator_lucro": soma_ganhos / soma_perdas if soma_perdas > 0 else None,
        "queda_maxima": float(queda_do_topo(total_eq.to_numpy()).min()),
        "queda_maxima_bh": float(queda_do_topo(total_bh.to_numpy()).min()),
        "taxas": sum(r["m"]["taxas"] for r in resultados),
        "pares_que_ganharam_do_bh": sum(1 for r in resultados if r["m"]["retorno"] > r["m"]["retorno_bh"]),
        "pares": len(resultados),
    }


def observacoes(m):
    """O que os números querem dizer, em português claro. Lista de (tipo, texto)."""
    n = m["operacoes"]
    if n == 0:
        return [("atencao", "A estratégia não fez nenhuma operação nesse período: não dá para avaliar.")]
    obs = []
    r, rbh = m["retorno"], m["retorno_bh"]
    if r > rbh:
        obs.append(("bom", f"Ganhou do buy & hold (só comprar e segurar): {pct(r)} contra {pct(rbh)}."))
    else:
        obs.append(("ruim", f"Perdeu para o buy & hold (só comprar e segurar): {pct(r)} contra {pct(rbh)}. "
                            "Nesse caso, era melhor nem ter robô."))
    if r < 0:
        obs.append(("ruim", f"Terminou no prejuízo: {moeda(m['lucro'])} USDT."))
    q, qbh = m["queda_maxima"], m["queda_maxima_bh"]
    if q > qbh + 0.05:
        obs.append(("bom", f"No pior momento, caiu menos que o buy & hold: {pct(q)} contra {pct(qbh)}."))
    if q <= -0.25:
        obs.append(("atencao", f"Chegou a cair {pct(q)} a partir do topo. "
                               "Você aguentaria ver isso acontecer com dinheiro de verdade?"))
    if n < 30:
        obs.append(("atencao", f"Só {n} operações: é pouco para tirar conclusão (o ideal é pelo menos 30)."))
    peso_taxas = m["taxas"] / m["capital_inicial"]
    if peso_taxas >= 0.10:
        obs.append(("atencao", f"As taxas levaram {moeda(m['taxas'])} USDT, ou {pct(peso_taxas, sinal=False)} "
                               "do capital inicial. Operar demais custa caro."))
    return obs
