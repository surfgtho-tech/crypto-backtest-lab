"""
deploy_paper(): o robô rodando ao vivo com dinheiro de mentira (paper trading).

A cada rodada, ele pega as velas que fecharam desde a última vez e aplica exatamente as regras do
backtest, vela por vela: a ordem marcada num fechamento executa na abertura seguinte, o stop é
conferido dentro de cada vela, e as taxas e o slippage são os mesmos. A diferença está no preço da
ordem nova. Se o robô está ligado quando a vela nova abre, ele usa o preço daquele momento (ordem
"ao vivo"). Se estava desligado, usa a abertura da vela, como o backtest (ordem "recuperada").
O stop é sempre calculado a partir da abertura da vela de compra, como no backtest: assim o preço ao
vivo mede o custo de verdade sem mudar as decisões.

A conta fica num arquivo JSON fora da pasta do projeto, para continuar valendo quando o código
for atualizado para uma versão nova.
"""

import json
import os
from datetime import datetime

import numpy as np

from . import backtest as bt
from . import filtros as modulo_filtros
from .contexto import em_ms
from .estrategias import ESTRATEGIAS
from .formato import pct, preco_exato

VERSAO = 1
MINUTO = 60_000


# ---------------------------------------------------------------- a conta

def nova_conta(meta, fatias, filtro, capital, agora_ms):
    """Conta zerada: o capital é dividido igual entre as fatias da carteira da etapa 4."""
    n = len(fatias)
    return {
        "versao": VERSAO,
        "criada_ms": int(agora_ms),
        "capital": float(capital),
        "taxa": float(meta["taxa"]),
        "slippage": float(meta["slippage"]),
        "corretora": meta["corretora"],
        "data_inicial": meta["data_inicial"],
        "filtro": filtro,
        "fatias": [{
            "par": f["par"], "timeframe": f["timeframe"], "familia": f["familia"],
            "parametros": dict(f["parametros"]), "descricao": f["descricao"], "ideia": f.get("ideia"),
            "capital": capital / n, "caixa": capital / n, "qtd": 0.0,
            "aberta": None, "stop": None, "pendente": None,
            "inicio_ts": None, "ultima_vela": None,
            "operacoes": [], "execucoes": [],
        } for f in fatias],
        "rodadas": [],
    }


def carregar(caminho):
    with open(caminho, encoding="utf-8") as arquivo:
        conta = json.load(arquivo)
    if conta.get("versao") != VERSAO:
        raise SystemExit(f"A conta em {caminho} é de outra versão do robô. Use --recomecar para criar uma nova.")
    return conta


def salvar(conta, caminho):
    """Grava num arquivo temporário e troca: se o PC desligar no meio, a conta antiga continua inteira."""
    os.makedirs(os.path.dirname(caminho) or ".", exist_ok=True)
    temporario = f"{caminho}.tmp"
    with open(temporario, "w", encoding="utf-8") as arquivo:
        json.dump(conta, arquivo, ensure_ascii=False, indent=1)
    os.replace(temporario, caminho)


def guardar_copia(caminho, agora_ms):
    """Antes de recomeçar, guarda a conta antiga com a data no nome."""
    if not os.path.exists(caminho):
        return None
    data = datetime.fromtimestamp(agora_ms / 1000)
    destino = caminho.replace(".json", f"_ate_{data:%Y-%m-%d_%H%M}.json")
    os.replace(caminho, destino)
    return destino


# ---------------------------------------------------------------- os sinais

def sinais(fatia, velas, permite=None):
    """Sinais de compra e venda da regra no histórico todo (como as etapas 3 e 4), com o filtro, se houver."""
    params = fatia["parametros"]
    entrada, saida, _ = ESTRATEGIAS[fatia["familia"]](velas, **{k: v for k, v in params.items() if k != "stop_loss"})
    entrada = np.asarray(entrada, dtype=bool)
    if permite is not None:
        entrada = entrada & np.asarray(permite, dtype=bool)
    return entrada, np.asarray(saida, dtype=bool)


def permissao_do_filtro(filtro, serie, velas):
    """A máscara 'pode comprar' do filtro escolhido na etapa 4b, vela a vela."""
    p = modulo_filtros.permissao_diaria(filtro, serie)
    passo = int(np.median(np.diff(velas["timestamp"].to_numpy(dtype=np.int64))))
    return modulo_filtros.permite_nas_velas(velas["timestamp"].to_numpy(), passo, em_ms(p["disponivel"]),
                                            p["permite"].to_numpy(dtype=bool))


# ---------------------------------------------------------------- uma rodada

def _comprar(f, ts_vela, preco_base, como, taxa, slippage, atraso_min, abertura=None):
    preco = preco_base * (1 + slippage)
    custo = f["caixa"] * taxa
    f["qtd"] = (f["caixa"] - custo) / preco
    f["aberta"] = {"ts": int(ts_vela), "preco": preco, "investido": f["caixa"], "taxa": custo, "como": como}
    f["caixa"] = 0.0
    stop_loss = f["parametros"].get("stop_loss", 0) or 0
    # o stop sai da abertura da vela (como no backtest), não do preço ao vivo
    base = abertura if abertura is not None else preco_base
    f["stop"] = base * (1 + slippage) * (1 - stop_loss) if stop_loss > 0 else None
    f["execucoes"].append({"tipo": "compra", "ts_vela": int(ts_vela), "preco_base": float(preco_base),
                           "como": como, "atraso_min": atraso_min})


def _vender(f, ts_vela, preco_base, motivo, como, taxa, slippage, atraso_min):
    preco = preco_base * (1 - slippage)
    bruto = f["qtd"] * preco
    custo = bruto * taxa
    f["caixa"] += bruto - custo
    a = f["aberta"]
    f["operacoes"].append({
        "entrada_ts": a["ts"], "saida_ts": int(ts_vela), "preco_entrada": a["preco"], "preco_saida": preco,
        "quantidade": f["qtd"], "investido": a["investido"], "recebido": bruto - custo, "taxas": a["taxa"] + custo,
        "motivo": motivo, "como_entrada": a["como"], "como_saida": como,
    })
    f["qtd"] = 0.0
    f["aberta"] = None
    f["stop"] = None
    if motivo == "sinal":
        f["execucoes"].append({"tipo": "venda", "ts_vela": int(ts_vela), "preco_base": float(preco_base),
                               "como": como, "atraso_min": atraso_min})


def avancar(f, velas, entrada, saida, taxa, slippage, agora_ms, preco_agora):
    """Leva a fatia até a última vela fechada e executa ao vivo a ordem marcada para a vela aberta.

    preco_agora(vela_aberta): devolve (preço de agora, abertura da vela que está aberta), ou só o preço,
    ou None se não conseguiu. Sem a abertura, o stop usa o último fechamento, que quase sempre é igual.
    Devolve a lista do que aconteceu, para mostrar no console.
    """
    ts = velas["timestamp"].to_numpy(dtype=np.int64)
    passo = int(np.median(np.diff(ts))) if len(ts) > 1 else 0
    fechadas = np.flatnonzero(ts + passo <= agora_ms)
    if len(fechadas) == 0:
        return []
    j = int(fechadas[-1])
    abre = velas["open"].to_numpy(dtype=float)
    minima = velas["low"].to_numpy(dtype=float)
    eventos = []

    if f["ultima_vela"] is None:
        # primeira rodada: a conta começa zerada na última vela fechada e só olha o sinal dela
        f["inicio_ts"] = f["ultima_vela"] = int(ts[j])
        f["pendente"] = "comprar" if entrada[j] else None
        eventos.append("conta aberta")
    else:
        for k in np.flatnonzero(ts > f["ultima_vela"]):
            if k > j:
                break
            # 1) ordem marcada no fechamento anterior: executa na abertura desta vela (o robô estava desligado)
            if f["pendente"] == "vender" and f["aberta"] is not None:
                _vender(f, ts[k], abre[k], "sinal", "recuperada", taxa, slippage, None)
                eventos.append(f"vendeu a {preco_exato(abre[k])} (recuperada)")
            elif f["pendente"] == "comprar" and f["aberta"] is None:
                _comprar(f, ts[k], abre[k], "recuperada", taxa, slippage, None)
                eventos.append(f"comprou a {preco_exato(abre[k])} (recuperada)")
            f["pendente"] = None
            # 2) stop: o preço encostou no limite durante a vela?
            if f["aberta"] is not None and f["stop"] is not None and minima[k] <= f["stop"]:
                base = min(abre[k], f["stop"])
                _vender(f, ts[k], base, "stop", "stop", taxa, slippage, None)
                eventos.append(f"stop a {preco_exato(base)}")
            # 3) sinal no fechamento -> ordem na próxima abertura
            if f["aberta"] is not None:
                f["pendente"] = "vender" if saida[k] else None
            else:
                f["pendente"] = "comprar" if entrada[k] else None
            f["ultima_vela"] = int(ts[k])

    # 4) a vela seguinte já abriu: a ordem marcada executa agora, ao preço de agora
    if f["pendente"] is not None:
        vela_aberta = int(ts[j]) + passo
        resposta = preco_agora(vela_aberta)
        preco, abertura = resposta if isinstance(resposta, tuple) else (resposta, None)
        if abertura is None:
            abertura = float(velas["close"].iloc[j])
        if preco is not None and preco > 0:
            atraso = round((agora_ms - vela_aberta) / MINUTO, 1)
            if f["pendente"] == "vender" and f["aberta"] is not None:
                _vender(f, vela_aberta, preco, "sinal", "ao vivo", taxa, slippage, atraso)
                eventos.append(f"VENDEU a {preco_exato(preco)} (ao vivo, {atraso:g} min depois da abertura)")
            elif f["pendente"] == "comprar" and f["aberta"] is None:
                _comprar(f, vela_aberta, preco, "ao vivo", taxa, slippage, atraso, abertura)
                eventos.append(f"COMPROU a {preco_exato(preco)} (ao vivo, {atraso:g} min depois da abertura)")
            f["pendente"] = None
    return eventos


def valor(f, preco):
    """Quanto a fatia vale agora (caixa + moeda ao preço de agora)."""
    return f["caixa"] + f["qtd"] * preco


def registrar_rodada(conta, agora_ms, precos, novas_velas):
    """Guarda quanto a conta valia nesta rodada (um ponto do gráfico)."""
    valores = [valor(f, precos.get(f["par"], 0.0)) for f in conta["fatias"]]
    conta["rodadas"].append({"ts": int(agora_ms), "total": float(sum(valores)), "fatias": [float(v) for v in valores],
                             "novas_velas": int(novas_velas)})


# ---------------------------------------------------------------- ao vivo x backtest

def conferir(f, velas, entrada, saida, taxa, slippage):
    """Roda o backtest nas mesmas velas, desde o começo da conta, e compara as decisões.

    Só entram na comparação as compras e vendas de velas já fechadas: uma ordem executada na vela que
    ainda está aberta só é conferida na rodada seguinte.
    """
    if f["inicio_ts"] is None:
        return {"pronto": False}
    ts = velas["timestamp"].to_numpy(dtype=np.int64)
    s = int(np.searchsorted(ts, f["inicio_ts"]))
    if s >= len(ts) or ts[s] != f["inicio_ts"]:
        return {"pronto": False}
    ultima = int(ts[-1])
    sub = velas.iloc[s:].reset_index(drop=True)
    if len(sub) < 2:
        return {"pronto": True, "ok": True, "diferencas": [], "eventos": 0, "res": None, "ultima": ultima}
    stop = f["parametros"].get("stop_loss", 0) or 0
    res = bt.backtest(sub, entrada[s:], saida[s:], f["capital"], taxa, slippage, stop)

    def de_operacoes(ops):
        eventos = set()
        for op in ops:
            eventos.add(("compra", op["entrada_ts"], "sinal"))
            if op["saida_ts"] is not None and op["motivo"] != "fim do teste":
                eventos.add(("venda", op["saida_ts"], op["motivo"]))
        return {e for e in eventos if e[1] <= ultima}

    do_backtest = de_operacoes([{"entrada_ts": op.entrada_ts, "saida_ts": op.saida_ts, "motivo": op.motivo}
                                for op in res.operacoes])
    do_paper = de_operacoes([{"entrada_ts": o["entrada_ts"], "saida_ts": o["saida_ts"], "motivo": o["motivo"]}
                             for o in f["operacoes"]]
                            + ([{"entrada_ts": f["aberta"]["ts"], "saida_ts": None, "motivo": "aberta"}]
                               if f["aberta"] else []))
    diferencas = ([("só no backtest",) + e for e in sorted(do_backtest - do_paper, key=lambda x: x[1])]
                  + [("só no paper",) + e for e in sorted(do_paper - do_backtest, key=lambda x: x[1])])
    return {"pronto": True, "ok": not diferencas, "diferencas": diferencas, "eventos": len(do_backtest),
            "res": res, "ultima": ultima}


def precos_ao_vivo(f, velas):
    """Para cada ordem ao vivo de uma vela que já fechou: quanto o preço de agora diferiu da abertura.

    Custo extra > 0 = pior que o backtest (comprou mais caro ou vendeu mais barato que a abertura).
    """
    abertura = dict(zip(velas["timestamp"].to_numpy(dtype=np.int64).tolist(), velas["open"].to_numpy(dtype=float).tolist()))
    saida = []
    for x in f["execucoes"]:
        if x["como"] != "ao vivo" or x["ts_vela"] not in abertura:
            continue
        diferenca = x["preco_base"] / abertura[x["ts_vela"]] - 1
        saida.append({**x, "abertura": abertura[x["ts_vela"]], "diferenca": diferenca,
                      "custo_extra": diferenca if x["tipo"] == "compra" else -diferenca})
    return saida


# ---------------------------------------------------------------- pronto para a conta demo?

def checklist(conta, conferencias, execucoes_ao_vivo, agora_ms, cfg):
    """Os critérios para dizer que o robô funciona ao vivo como foi testado. Cada item: (rótulo, situação, texto)."""
    dias_min = getattr(cfg, "PAPER_DIAS_MINIMOS", 90)
    ops_min = getattr(cfg, "PAPER_OPERACOES_MINIMAS", 10)
    ao_vivo_min = getattr(cfg, "PAPER_AO_VIVO_MINIMO", 0.90)
    slippage = conta["slippage"]
    dias = (agora_ms - conta["criada_ms"]) / 86_400_000
    fechadas = sum(len(f["operacoes"]) for f in conta["fatias"])
    itens = [
        ("Tempo rodando", "ok" if dias >= dias_min else "falta",
         f"{dias:.0f} de {dias_min} dias".replace(".", ",")),
        ("Operações fechadas", "ok" if fechadas >= ops_min else "falta", f"{fechadas} de {ops_min}"),
    ]
    prontas = [c for c in conferencias if c.get("pronto")]
    eventos = sum(c["eventos"] for c in prontas)
    if any(c.get("ok") is False for c in prontas):
        n = sum(len(c["diferencas"]) for c in prontas)
        itens.append(("Ao vivo igual ao backtest", "problema", f"{n} {'diferença' if n == 1 else 'diferenças'} nas decisões"))
    elif eventos == 0:
        itens.append(("Ao vivo igual ao backtest", "falta", "ainda sem compras e vendas para comparar"))
    else:
        itens.append(("Ao vivo igual ao backtest", "ok", "a decisão bate" if eventos == 1 else f"as {eventos} decisões batem"))
    por_sinal = [x for f in conta["fatias"] for x in f["execucoes"]]
    if por_sinal:
        fracao = sum(x["como"] == "ao vivo" for x in por_sinal) / len(por_sinal)
        itens.append(("Robô ligado na hora das ordens", "ok" if fracao >= ao_vivo_min else "problema",
                      f"{fracao:.0%} das ordens saíram ao vivo (precisa de {ao_vivo_min:.0%})"))
    else:
        itens.append(("Robô ligado na hora das ordens", "falta", "ainda sem ordens"))
    if execucoes_ao_vivo:
        extra = float(np.mean([x["custo_extra"] for x in execucoes_ao_vivo]))
        itens.append(("Custo real dentro do previsto", "ok" if extra <= slippage else "problema",
                      f"em média {pct(extra, 2)} contra a abertura (o backtest conta {pct(slippage, 2, sinal=False)})"))
    else:
        itens.append(("Custo real dentro do previsto", "falta", "ainda sem ordens ao vivo para medir"))
    return itens
