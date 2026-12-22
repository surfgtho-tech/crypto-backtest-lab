"""
ETAPA 11 — CONTA DEMO DA OKX: ordens de verdade na conta de simulação da corretora, com dinheiro de mentira.

A cada rodada:
  1. atualiza as velas da cesta e o contexto e calcula o que a campeã (etapa 9) quer ter depois do último
     fechamento, com o tamanho pela volatilidade (etapa 10);
  2. confere os disjuntores NA CONTA DEMO (perda do dia, da semana e do mês, a parada, o PARAR.txt);
  3. depois de um fechamento novo, num stop ou numa parada, manda as ordens: vende primeiro, compra depois;
  4. anota o que a corretora executou e confere a conta anotada com os saldos da corretora.
O robô sempre liga o modo demo da OKX e confere antes de cada ordem. A conta fica em
<pasta do paper>/conta_demo.json, e o checklist "Pronto para dinheiro de verdade?" é a trava da etapa 12.

Como rodar:
    python etapa11.py            uma rodada (abre o relatório no fim)
    python etapa11.py --testar   confere a chave, o modo demo e o saldo, sem mandar nenhuma ordem
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import numpy as np

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

import etapa5  # noqa: E402
import etapa7  # noqa: E402
import etapa8  # noqa: E402
import etapa9  # noqa: E402
import etapa10  # noqa: E402
from robo import corretora as okx  # noqa: E402
from robo import disjuntores, execucao, navegador, rotacao, universo  # noqa: E402
from robo import relatorio_etapa11 as relatorio  # noqa: E402
from robo.formato import data_br, moeda, pct, preco_exato  # noqa: E402

ARQUIVO_CONTA = "conta_demo.json"
ARQUIVO_DISJUNTORES = "disjuntores_demo.json"
ARQUIVO_RELATORIO = Path("resultados") / "relatorio_etapa11.html"
TENTATIVAS = 3  # uma ordem recusada é tentada de novo em até 3 rodadas; depois, só no próximo fechamento


def _numero(x, minimo=0.0):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and x > minimo


def validar(cfg):
    p = {"capital": getattr(cfg, "DEMO_CAPITAL", 1000.0), "tolerancia": getattr(cfg, "DEMO_TOLERANCIA", 0.02),
         "chaves": getattr(cfg, "OKX_DEMO_CHAVES", None), "dias_minimos": getattr(cfg, "DEMO_DIAS_MINIMOS", 60),
         "ordens_minimas": getattr(cfg, "DEMO_ORDENS_MINIMAS", 20),
         "recusadas_maximo": getattr(cfg, "DEMO_RECUSADAS_MAXIMO", 0.05),
         "diferenca_maxima": getattr(cfg, "DEMO_DIFERENCA_MAXIMA", 0.03),
         "cotacao": getattr(cfg, "MOEDA_DE_COTACAO", "USDC")}
    erros = []
    if not _numero(p["capital"], 9.99):
        erros.append("DEMO_CAPITAL precisa ser um valor de pelo menos 10 (em USDC)")
    for nome, chave in (("DEMO_TOLERANCIA", "tolerancia"), ("DEMO_RECUSADAS_MAXIMO", "recusadas_maximo"),
                        ("DEMO_DIFERENCA_MAXIMA", "diferenca_maxima")):
        if not (_numero(p[chave]) and p[chave] < 1):
            erros.append(f"{nome} precisa ficar entre 0 e 1")
    for nome, chave in (("DEMO_DIAS_MINIMOS", "dias_minimos"), ("DEMO_ORDENS_MINIMAS", "ordens_minimas")):
        if not (isinstance(p[chave], int) and not isinstance(p[chave], bool) and p[chave] >= 1):
            erros.append(f"{nome} precisa ser um número inteiro maior que zero")
    if p["chaves"] is not None and not isinstance(p["chaves"], (str, os.PathLike)):
        erros.append("OKX_DEMO_CHAVES precisa ser None ou o caminho do arquivo da chave, entre aspas")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    return p


def _ler_json(caminho):
    try:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _salvar_json(caminho, dados):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporario, caminho)


def conectar(cfg, p, criar=None):
    chaves, problema = okx.carregar_chaves(p["chaves"], "okx_demo.json")
    if not chaves:
        raise SystemExit(f"A conta demo da OKX ainda não está configurada: {problema}.\n"
                         "O passo a passo para criar a chave demo está no LEIA-ME, na parte da etapa 11.")
    conta = okx.Corretora(chaves, demo=True, criar=criar)
    conta.carregar()
    return conta


def testar(cfg, criar=None):
    """Confere a chave, o modo demo, os pares do universo e o saldo, sem mandar nenhuma ordem."""
    p = validar(cfg)
    corretora = conectar(cfg, p, criar)
    salvo = universo.carregar(PASTA / etapa7.ARQUIVO_UNIVERSO) or {"moedas": []}
    pares = [m["par_operacao"] for m in salvo["moedas"]]
    existem = [par for par in pares if corretora.mercado(par)]
    saldos = corretora.saldos()
    print("Conexão com a conta demo da OKX: ok (modo demo ligado e conferido).")
    if pares:
        print(f"Pares do universo da etapa 7 que existem lá: {len(existem)} de {len(pares)}")
    livre = saldos.get(p["cotacao"], 0.0)
    print(f"Saldo livre: {moeda(livre)} {p['cotacao']} (o robô vai usar {moeda(p['capital'])})")
    if livre < p["capital"]:
        print(f"Atenção: falta {p['cotacao']} na conta demo para o DEMO_CAPITAL do config.py.")
    return {"pares": len(pares), "existem": len(existem), "livre": livre}


def preparar(cfg, pasta_base, offline, criar_corretora, baixar, criar_derivativos):
    """A cesta, os freios, a campeã e o universo, como no radar."""
    arquivo7 = pasta_base / etapa7.ARQUIVO_SAIDA
    if not arquivo7.exists():
        print("Ainda não tenho a cesta da etapa 7 nesta pasta. Vou rodar a etapa 7 primeiro...\n")
        etapa7.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora, baixar=baixar,
                        criar_derivativos=criar_derivativos)
        print()
    e7 = json.loads(arquivo7.read_text(encoding="utf-8"))
    salvo = universo.carregar(pasta_base / etapa7.ARQUIVO_UNIVERSO)
    inicio, pasta_dados = e7["meta"]["data_inicial"], pasta_base / "dados"
    velas = etapa8.atualizar_velas(cfg, salvo, pasta_dados, inicio, offline, criar_corretora)
    if len(velas) < 3:
        raise SystemExit("Faltam os preços das moedas da etapa 7. Rode sem --offline para baixar.")
    series = etapa8.obter_contexto(pasta_dados, inicio, offline, baixar, criar_derivativos)
    cesta = rotacao.montar_cesta(velas)
    freios = rotacao.freios(cesta, series, cfg.VIX_ALTO, cfg.DOLAR_SUBINDO, cfg.FUNDING_ALTO)
    estado9 = etapa9.ler_estado(etapa9.caminho_do_estado(cfg))
    estrategias = estado9["campea"]["estrategias"] if estado9 else e7.get("escolhidas_agora", [])
    origem = (f"campeã da etapa 9 desde {data_br(estado9['campea']['desde'])}" if estado9
              else "escolhidas pela etapa 7")
    return cesta, freios, estrategias, origem, e7, salvo


def multiplicadores(cesta, p10):
    saida = {}
    for j, moeda_ in enumerate(cesta.moedas):
        fecha = cesta.fecha[:, j]
        fecha = fecha[np.isfinite(fecha)]
        r = fecha[1:] / fecha[:-1] - 1 if len(fecha) > 1 else np.array([])
        saida[moeda_] = disjuntores.multiplicador(r, p10["alvo"], p10["minimo"], p10["janela"])
    return saida


def curva_do_backtest(cesta, freios, estrategias, capital, taxa, slippage, desde_ms):
    """O que as mesmas estratégias, em partes iguais, fizeram no backtest desde o começo da conta demo."""
    prep = rotacao._Preparo(cesta)
    base = int(np.searchsorted(cesta.dias, desde_ms // execucao.DIA * execucao.DIA)) - 1
    if base < 0 or base >= len(cesta.dias) - 1:
        return None
    curvas = []
    for e in estrategias:
        freio = freios.get(e["parametros"].get("contexto", "nenhum"))
        if freio is not None:
            valores = rotacao.simular(prep, e["familia"], dict(e["parametros"]), freio, capital, taxa, slippage)[0]
            curvas.append(valores[base:] / valores[base])
    if not curvas:
        return None
    return {"dias": [int(d) for d in cesta.dias[base:]], "valores": [float(v) for v in np.mean(curvas, axis=0)]}


def checklist(conta, p, slippage_do_backtest, comparacao, agora_ms):
    """Pronto para dinheiro de verdade? Confere a máquina, não o lucro."""
    dias = (agora_ms - conta["criada_ms"]) / execucao.DIA
    executadas = [o for o in conta["ordens"] if o["situacao"] == "executada"]
    recusadas = [o for o in conta["ordens"] if o["situacao"] == "recusada"]
    total = len(executadas) + len(recusadas)
    slips = [o["slippage"] for o in executadas if o.get("slippage") is not None]
    medio = float(np.mean(slips)) if slips else None
    recentes = [a for a in conta["avisos"] if a["ms"] >= agora_ms - 30 * execucao.DIA]
    itens = [
        ("Conta demo rodando há tempo suficiente", "ok" if dias >= p["dias_minimos"] else "falta",
         f"{dias:.0f} de {p['dias_minimos']} dias"),
        ("Ordens suficientes executadas", "ok" if len(executadas) >= p["ordens_minimas"] else "falta",
         f"{len(executadas)} de {p['ordens_minimas']} ordens"),
        ("Quase nenhuma ordem recusada", "ok" if total and len(recusadas) / total <= p["recusadas_maximo"] else
         ("falta" if not total else "problema"),
         f"{len(recusadas)} de {total} recusadas (limite {pct(p['recusadas_maximo'], 0, sinal=False)})"),
        ("Preço das ordens dentro do slippage do backtest",
         "falta" if medio is None else ("ok" if medio <= slippage_do_backtest else "problema"),
         "sem ordens ainda" if medio is None else
         f"em média {pct(medio, 2)} (o backtest conta {pct(slippage_do_backtest, 2, sinal=False)})"),
        ("A conta anotada bate com os saldos da corretora",
         "problema" if recentes else ("ok" if dias >= 30 else "falta"),
         f"{len(recentes)} avisos nos últimos 30 dias" if recentes else
         ("sem diferenças nos últimos 30 dias" if dias >= 30 else f"conferindo há {dias:.0f} de 30 dias, sem diferenças")),
    ]
    if comparacao and dias >= 30:
        diferenca = comparacao["demo"] - comparacao["backtest"]
        itens.append(("A conta demo acompanhou o backtest", "ok" if abs(diferenca) <= p["diferenca_maxima"] else "problema",
                      f"demo {pct(comparacao['demo'])}, backtest {pct(comparacao['backtest'])} "
                      f"(diferença máxima {pct(p['diferenca_maxima'], 0, sinal=False)})"))
    else:
        itens.append(("A conta demo acompanhou o backtest", "falta", "precisa de pelo menos 30 dias"))
    return [{"item": a, "situacao": s, "detalhe": d} for a, s, d in itens]


def frase_da_ordem(o, cotacao):
    if o["situacao"] == "executada":
        return f"{o['lado']} {o['moeda']}: {moeda(o['valor'])} {cotacao} a {preco_exato(o['preco'])} (slippage {pct(o['slippage'], 2)})"
    return f"{o['lado']} {o['moeda']} recusada: {o['motivo']}"


def _evento(conta, agora_ms, tipo, texto):
    conta.setdefault("eventos", []).append({"ms": int(agora_ms), "tipo": tipo, "texto": texto})
    conta["eventos"] = conta["eventos"][-80:]


CONTAS = {
    "demo": {"arquivo": ARQUIVO_CONTA, "disjuntores": ARQUIVO_DISJUNTORES, "relatorio": ARQUIVO_RELATORIO,
             "nome": "Conta demo", "descricao": "conta demo (etapa 11)"},
    "real": {"arquivo": "conta_real.json", "disjuntores": "disjuntores_real.json",
             "relatorio": Path("resultados") / "relatorio_etapa12.html", "nome": "Conta de verdade",
             "descricao": "conta de verdade (etapa 12)"},
}


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar=None, criar_corretora=None, baixar=None,
             criar_derivativos=None, agora_ms=None):
    p = validar(cfg)
    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 11: conta demo da OKX (ordens de verdade, dinheiro de mentira)")
    print("=" * 64)
    print("1/4  Conectando na conta demo (modo demo ligado e conferido)...")
    corretora = conectar(cfg, p, criar)
    return rodada(cfg, Path(pasta_base), corretora, "demo", p["capital"], p, offline=offline, abrir=abrir,
                  criar_corretora=criar_corretora, baixar=baixar, criar_derivativos=criar_derivativos, agora_ms=agora_ms)


def rodada(cfg, pasta_base, corretora, tipo, capital, p, ordem_maxima=None, travas=None, offline=False, abrir=True,
           criar_corretora=None, baixar=None, criar_derivativos=None, agora_ms=None):
    """Uma rodada numa conta da corretora (a demo da etapa 11 ou a de verdade da etapa 12): o mesmo código nas duas.

    ordem_maxima: nenhuma COMPRA passa disso (as vendas não têm teto, para o robô sempre conseguir sair); o resto
    da compra sai nas rodadas seguintes. travas: as travas da etapa 12, para o relatório da conta de verdade.
    """
    conf = CONTAS[tipo]
    p10 = etapa10.validar(cfg)
    pasta = etapa5.validar(cfg)[1]
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    print("2/4  O que a campeã quer ter depois do último fechamento...")
    cesta, freios, estrategias, origem, e7, salvo = preparar(cfg, pasta_base, offline, criar_corretora, baixar,
                                                            criar_derivativos)
    slippage = e7["meta"]["slippage"]
    pares = {m["moeda"]: m["par_operacao"] for m in salvo["moedas"] if corretora.mercado(m["par_operacao"])}
    por_par = corretora.precos(list(pares.values()))
    precos = {m: por_par[par] for m, par in pares.items() if par in por_par}
    alvo, stops, fora = execucao.alvo_da_conta(cesta, freios, estrategias, cfg.CAPITAL_INICIAL, cfg.TAXA, slippage)
    sem_par = sorted(m for m in alvo if m not in precos)
    for m in sem_par:  # sem par na OKX (ou sem preço agora): essa parte fica em caixa
        alvo.pop(m)
    stops = [s for s in stops if s[0] in precos]
    alvo, stops = execucao.com_tamanho(alvo, stops, multiplicadores(cesta, p10))

    arquivo = pasta / conf["arquivo"]
    conta = _ler_json(arquivo)
    if conta is None:
        livre = corretora.saldos().get(p["cotacao"], 0.0)
        if livre < capital:
            raise SystemExit(f"A {conf['nome'].lower()} tem só {moeda(livre)} {p['cotacao']} livres, menos que os "
                             f"{moeda(capital)} que o robô vai usar. Diminua o valor no config.py ou ponha mais "
                             f"{p['cotacao']} na conta.")
        conta = execucao.nova_conta(capital, agora_ms, p["cotacao"])
        print(f"  Conta nova: {moeda(capital)} {p['cotacao']} ficam com o robô.")
    nova = execucao.decidir(conta, alvo, stops, int(cesta.dias[-1]), precos)
    if nova:
        conta["tentativas"] = 0
        print(f"  Fechamento de {data_br(int(cesta.dias[-1]))}: alvo novo ({origem}).")

    print(f"3/4  Disjuntores na {conf['nome'].lower()}...")
    dias, valores = disjuntores.fechamentos(conta["rodadas"], antes_de_ms=agora_ms)
    limite, de_onde = etapa10.limite_de_queda(p10, e7)
    limites = {"dia": p10["dia"], "semana": p10["semana"], "mes": p10["mes"], "queda": limite}
    anterior = _ler_json(pasta / conf["disjuntores"])
    protecao, eventos_dj = disjuntores.avaliar(dias, valores, conta["capital"], limites, anterior,
                                               (pasta / etapa10.ARQUIVO_PARAR).exists(), agora_ms)
    protecao.update(limites=limites, limite_de_onde=de_onde, conta=conf["descricao"], atualizado_ms=agora_ms)
    _salvar_json(pasta / conf["disjuntores"], protecao)
    situacao = protecao["situacao"]
    print("  " + disjuntores.frase(protecao))

    print("4/4  Ordens...")
    bateram = execucao.conferir_stops(conta, precos)
    for s in bateram:
        _evento(conta, agora_ms, "stop", f"{conf['nome']}: o stop de {s['moeda']} bateu ({preco_exato(s['preco'])}).")
    minimos = {m: corretora.minimo(par) for m, par in pares.items()}
    feitas, limitada = [], False
    precisa = conta["pendente"] or (situacao == "parado" and conta["posicoes"])
    if precisa:
        vendas, _ = execucao.ordens(conta, precos, situacao, p["tolerancia"], minimos)
        vendido, falhou = 0.0, False
        for ordem in vendas:
            try:
                r = execucao.registrar(conta, ordem, corretora.vender(pares[ordem["moeda"]], ordem["quantidade"]),
                                       agora_ms, precos[ordem["moeda"]])
                vendido += r["valor"] - (r["taxa"] if r.get("moeda_da_taxa") != ordem["moeda"] else 0.0)
                feitas.append(r)
                if ordem.get("tudo"):
                    execucao.limpar_poeira(conta, ordem["moeda"], precos[ordem["moeda"]], minimos[ordem["moeda"]])
            except okx.ErroDaCorretora as erro:
                execucao.recusada(conta, ordem, str(erro), agora_ms)
                feitas.append({**ordem, "situacao": "recusada", "motivo": str(erro)})
                falhou = True
        _, compras = execucao.ordens(conta, precos, situacao, p["tolerancia"], minimos, vendido)
        for ordem in compras:
            if ordem_maxima is not None and ordem["valor"] > ordem_maxima:
                ordem = {**ordem, "valor": float(ordem_maxima), "quantidade": ordem_maxima / precos[ordem["moeda"]]}
                limitada = True  # o resto sai nas próximas rodadas, até o alvo
            try:
                feitas.append(execucao.registrar(conta, ordem, corretora.comprar(pares[ordem["moeda"]], ordem["valor"]),
                                                 agora_ms, precos[ordem["moeda"]]))
            except okx.ErroDaCorretora as erro:
                execucao.recusada(conta, ordem, str(erro), agora_ms)
                feitas.append({**ordem, "situacao": "recusada", "motivo": str(erro)})
                falhou = True
        conta["tentativas"] = conta.get("tentativas", 0) + 1
        conta["pendente"] = (falhou and conta["tentativas"] < TENTATIVAS) or limitada
    for o in feitas:
        print("  " + frase_da_ordem(o, p["cotacao"]))
    if limitada:
        print(f"  (compras limitadas a {moeda(ordem_maxima)} {p['cotacao']} por ordem; o resto sai nas próximas rodadas)")
    if feitas:
        resumo = "; ".join(f"{o['lado']} {o['moeda']}" + ("" if o["situacao"] == "executada" else " recusada")
                           for o in feitas)
        _evento(conta, agora_ms, "ordens", f"{conf['nome']}: {resumo}.")
    elif not precisa:
        print("  Nenhuma ordem: nada mudou desde o último fechamento.")

    avisos = execucao.conferir_saldos(conta, corretora.saldos(), agora_ms, p["cotacao"])
    for texto in avisos:
        print(f"  Aviso: {texto}")
        _evento(conta, agora_ms, "saldo", f"{conf['nome']}: {texto}.")
    total = execucao.valor_da_conta(conta, precos)
    conta["rodadas"].append({"ts": agora_ms, "total": float(total)})
    bt = curva_do_backtest(cesta, freios, estrategias, cfg.CAPITAL_INICIAL, cfg.TAXA, slippage, conta["criada_ms"])
    comparacao = None
    if bt:
        d_dias, d_valores = disjuntores.fechamentos(conta["rodadas"])
        if len(d_valores):
            comparacao = {"demo": float(d_valores[-1] / conta["capital"] - 1), "backtest": float(bt["valores"][-1] - 1)}
    conta["checklist"] = checklist(conta, p, slippage, comparacao, agora_ms) if tipo == "demo" else (travas or [])
    conta["origem"] = origem
    _salvar_json(arquivo, conta)

    ok = sum(1 for x in conta["checklist"] if x["situacao"] == "ok")
    titulo = "pronto para dinheiro de verdade" if tipo == "demo" else "travas"
    print(f"\n{conf['nome']}: {moeda(total)} {p['cotacao']} ({pct(total / conta['capital'] - 1)}) desde "
          f"{data_br(conta['criada_ms'])} · {titulo}: {ok} de {len(conta['checklist'])} itens ok.")
    info = {"conta": conta, "precos": precos, "pares": pares, "protecao": protecao, "parametros": p, "backtest": bt,
            "comparacao": comparacao, "agora_ms": agora_ms, "fora": fora + sem_par, "origem": origem,
            "eventos_dj": eventos_dj, "arquivo": str(arquivo), "tipo": tipo, "ordem_maxima": ordem_maxima}
    destino = relatorio.gerar_relatorio(info, pasta_base / conf["relatorio"])
    print(f"Relatório: {destino}")
    if abrir:
        navegador.abrir(destino)
    return info, destino


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 11: conta demo da OKX (dinheiro de mentira)")
    parser.add_argument("--testar", action="store_true", help="conferir a chave e o saldo, sem mandar ordens")
    parser.add_argument("--offline", action="store_true", help="usar só os preços já salvos para as velas")
    parser.add_argument("--nao-abrir", action="store_true", help="não abrir o relatório no navegador")
    args = parser.parse_args(argv)
    import config
    try:
        if args.testar:
            testar(config)
        else:
            executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir)
    except okx.ErroDaCorretora as erro:  # a mensagem já vem sem a chave
        raise SystemExit(f"A OKX não respondeu como esperado: {erro}\nConfira a internet e a chave demo (opção 11t) e "
                         "rode de novo. Se o erro for 51010, ajuste o modo da conta demo para Spot no site da OKX.")


if __name__ == "__main__":
    main()
