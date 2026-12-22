"""
ETAPA 12 — DINHEIRO DE VERDADE (exec_status): o mesmo robô da conta demo, numa conta de verdade, TRAVADO.

Nenhuma ordem sai com dinheiro de verdade enquanto TODAS as travas não estiverem verdes:
  1. REAL_HABILITADO = True no config.py (vem False);
  2. a auditoria da cesta (etapa 7) passou nos 5 itens;
  3. o checklist do paper trading (etapa 5) passou em tudo;
  4. o checklist da conta demo (etapa 11) passou em tudo;
  5. a chave de verdade existe (<pasta de usuário>/robo-cripto-chaves/okx_real.json);
  6. você confirmou digitando a frase com o valor do teto (e de novo, se o teto mudar);
  7. os disjuntores da conta de verdade não estão parados e não existe o PARAR.txt.
Ligado, o robô nunca usa mais que CAPITAL_MAXIMO_REAL (e o código não aceita mais que 1.000 USDC), nenhuma
compra passa de ORDEM_MAXIMA_REAL e os disjuntores valem do mesmo jeito. Sair sempre é possível: com o
PARAR.txt ou uma parada dos disjuntores, o robô vende tudo mesmo com outra trava vermelha.

Isto não é recomendação de investimento: é uma ferramenta com travas, e a decisão de ligar é sua.

Como rodar:
    python etapa12.py              mostra as travas; se todas passarem, faz uma rodada
    python etapa12.py --status     só mostra as travas e a conta, sem mandar ordem
    python etapa12.py --confirmar  a confirmação digitada (uma vez, e de novo se o teto mudar)
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

import etapa5  # noqa: E402
import etapa7  # noqa: E402
import etapa10  # noqa: E402
import etapa11  # noqa: E402
from robo import corretora as okx  # noqa: E402
from robo import navegador  # noqa: E402
from robo import relatorio_etapa12 as relatorio  # noqa: E402
from robo.formato import data_hora_pc, moeda  # noqa: E402

TETO_DO_CODIGO = 1000.0  # USDC: mais que isso, só mudando aqui, de propósito
ARQUIVO_CONFIRMACAO = "real_confirmacao.json"
ARQUIVO_STATUS = "real_status.json"
ARQUIVO_STATUS_HTML = Path("resultados") / "status_etapa12.html"


def validar(cfg):
    p = {**etapa11.validar(cfg), "habilitado": getattr(cfg, "REAL_HABILITADO", False),
         "capital": getattr(cfg, "CAPITAL_MAXIMO_REAL", 100.0), "ordem_maxima": getattr(cfg, "ORDEM_MAXIMA_REAL", 25.0),
         "chaves": getattr(cfg, "OKX_REAL_CHAVES", None)}
    erros = []
    if not isinstance(p["habilitado"], bool):
        erros.append("REAL_HABILITADO precisa ser True ou False")
    numero = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)  # noqa: E731
    if not (numero(p["capital"]) and 10 <= p["capital"] <= TETO_DO_CODIGO):
        erros.append(f"CAPITAL_MAXIMO_REAL precisa ficar entre 10 e {moeda(TETO_DO_CODIGO, 0)} USDC (o teto do código)")
    elif not (numero(p["ordem_maxima"]) and 5 <= p["ordem_maxima"] <= p["capital"]):
        erros.append("ORDEM_MAXIMA_REAL precisa ficar entre 5 USDC e o CAPITAL_MAXIMO_REAL")
    if p["chaves"] is not None and not isinstance(p["chaves"], (str, os.PathLike)):
        erros.append("OKX_REAL_CHAVES precisa ser None ou o caminho do arquivo da chave, entre aspas")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    return p


def frase(capital):
    return f"EU ENTENDO O RISCO DE PERDER {capital:.0f} USDC"


def _ler_json(caminho):
    try:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _tudo_ok(itens):
    return bool(itens) and all(x.get("situacao") == "ok" for x in itens)


def _contagem(itens):
    return f"{sum(1 for x in itens if x.get('situacao') == 'ok')} de {len(itens)} itens ok"


def travas(cfg, pasta_base=PASTA):
    """As 7 travas, na ordem: [{"item", "situacao": ok/falta/problema, "detalhe"}]."""
    p = validar(cfg)
    pasta = etapa5.validar(cfg)[1]
    itens = [("REAL_HABILITADO no config.py", "ok" if p["habilitado"] else "falta",
              "ligado" if p["habilitado"] else "vem False: mude para True só depois que as outras travas passarem")]
    e7 = _ler_json(Path(pasta_base) / etapa7.ARQUIVO_SAIDA)
    if e7:
        tudo = e7["confianca"] == len(e7["checklist"])
        itens.append(("Auditoria estatística da cesta (etapa 7)", "ok" if tudo else "falta",
                      f"{e7['confianca']} de {len(e7['checklist'])} itens"))
    else:
        itens.append(("Auditoria estatística da cesta (etapa 7)", "falta", "rode a etapa 7"))
    paper = (_ler_json(pasta / "checklist_paper.json") or {}).get("checklist")
    itens.append(("Paper trading (etapa 5)", "ok" if _tudo_ok(paper) else "falta",
                  _contagem(paper) if paper else "rode a etapa 5 (ou a 8s) por alguns meses"))
    demo = (_ler_json(pasta / etapa11.ARQUIVO_CONTA) or {}).get("checklist")
    itens.append(("Conta demo da OKX (etapa 11)", "ok" if _tudo_ok(demo) else "falta",
                  _contagem(demo) if demo else "rode a conta demo (etapa 11) por pelo menos 60 dias"))
    chaves, problema = okx.carregar_chaves(p["chaves"], "okx_real.json")
    itens.append(("Chave de verdade da OKX", "ok" if chaves else "falta", "arquivo encontrado" if chaves else problema))
    confirmacao = _ler_json(pasta / ARQUIVO_CONFIRMACAO)
    if confirmacao and confirmacao.get("capital") == p["capital"]:
        itens.append(("Sua confirmação digitada", "ok", f"para {moeda(p['capital'])} USDC, em {data_hora_pc(confirmacao['ms'])}"))
    else:
        itens.append(("Sua confirmação digitada", "falta", "rode a opção 12c" + (" de novo: o teto mudou" if confirmacao else "")))
    parar = (pasta / etapa10.ARQUIVO_PARAR).exists()
    parado = (_ler_json(pasta / etapa11.CONTAS["real"]["disjuntores"]) or {}).get("situacao") == "parado"
    itens.append(("Disjuntores da conta de verdade", "problema" if parar or parado else "ok",
                  "o PARAR.txt existe" if parar else ("parados: religue com a opção 10r" if parado else "normais")))
    return [{"item": a, "situacao": s, "detalhe": d} for a, s, d in itens]


def confirmar(cfg, entrada=input, agora_ms=None):
    """A confirmação digitada: o valor do teto entra na frase, e vale só para esse teto."""
    p = validar(cfg)
    pasta = etapa5.validar(cfg)[1]
    esperado = frase(p["capital"])
    print("Dinheiro de verdade. Antes de confirmar, saiba que:")
    print(f"  - o robô vai usar até {moeda(p['capital'])} USDC da sua conta, e você pode perder esse valor;")
    print(f"  - nenhuma compra passa de {moeda(p['ordem_maxima'])} USDC; os disjuntores e o PARAR.txt (opção 10p) valem;")
    print("  - resultado passado não garante resultado futuro, e isto não é recomendação de investimento.")
    resposta = entrada(f"Para confirmar, digite exatamente: {esperado}\n> ")
    if resposta.strip() != esperado:
        print("A frase não bateu. Nada foi confirmado.")
        return False
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / ARQUIVO_CONFIRMACAO).write_text(json.dumps({"capital": p["capital"], "ordem_maxima": p["ordem_maxima"],
                                                         "ms": agora_ms}), encoding="utf-8")
    print(f"Confirmado para {moeda(p['capital'])} USDC. Se você mudar o teto, a confirmação precisa ser feita de novo.")
    return True


def _salvar_status(pasta, itens, liberado, conta, agora_ms):
    anterior = _ler_json(pasta / ARQUIVO_STATUS) or {}
    eventos = list(anterior.get("eventos", []))
    if anterior.get("liberado") is not None and anterior["liberado"] != liberado:
        eventos.append({"ms": int(agora_ms), "tipo": "travas",
                        "texto": "Dinheiro de verdade: todas as travas verdes, o robô pode operar." if liberado
                        else "Dinheiro de verdade: uma trava ficou vermelha, o robô parou de mandar ordens."})
    dados = {"ms": int(agora_ms), "liberado": liberado, "travas": itens, "eventos": eventos[-30:],
             "posicoes_abertas": sorted((conta or {}).get("posicoes", {}))}
    pasta.mkdir(parents=True, exist_ok=True)
    temporario = pasta / (ARQUIVO_STATUS + ".tmp")
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporario, pasta / ARQUIVO_STATUS)
    return dados


def executar(cfg, pasta_base=PASTA, abrir=True, so_status=False, criar=None, criar_corretora=None, baixar=None,
             criar_derivativos=None, agora_ms=None):
    pasta_base = Path(pasta_base)
    p = validar(cfg)
    pasta = etapa5.validar(cfg)[1]
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 12: dinheiro de verdade (travado até tudo passar)")
    print("=" * 64)
    itens = travas(cfg, pasta_base)
    for x in itens:
        marca = {"ok": "[ok] ", "falta": "[não]", "problema": "[!!] "}[x["situacao"]]
        print(f"  {marca} {x['item']}: {x['detalhe']}")
    liberado = _tudo_ok(itens)
    conta = _ler_json(pasta / etapa11.CONTAS["real"]["arquivo"])
    abertas = sorted((conta or {}).get("posicoes", {}))
    so_sair = itens[0]["situacao"] == "ok" and itens[4]["situacao"] == "ok" and itens[5]["situacao"] == "ok" \
        and itens[6]["situacao"] == "problema" and bool(abertas)
    _salvar_status(pasta, itens, liberado, conta, agora_ms)
    if so_status or not (liberado or so_sair):
        if not liberado:
            print("\nTravado: nenhuma ordem com dinheiro de verdade.")
        if abertas:
            print(f"Atenção: a conta de verdade tem posições abertas ({', '.join(abertas)}) e o robô não está mandando "
                  "ordens. Venda pela OKX ou crie o PARAR.txt (opção 10p) para o robô vender tudo.")
        destino = relatorio.gerar_status({"travas": itens, "liberado": liberado, "conta": conta, "agora_ms": agora_ms,
                                          "parametros": p}, pasta_base / ARQUIVO_STATUS_HTML)
        print(f"Situação: {destino}")
        if abrir:
            navegador.abrir(destino)
        return {"liberado": liberado, "travas": itens, "ordens": False}, destino
    if so_sair:
        print("\nSó para sair: o PARAR.txt ou a parada dos disjuntores pede para vender tudo.")
    chaves, _ = okx.carregar_chaves(p["chaves"], "okx_real.json")
    print("\nConectando na conta de verdade (o modo demo precisa estar DESLIGADO)...")
    corretora = okx.Corretora(chaves, demo=False, criar=criar)
    corretora.carregar()
    info, destino = etapa11.rodada(cfg, pasta_base, corretora, "real", p["capital"], p, ordem_maxima=p["ordem_maxima"],
                                   travas=itens, abrir=abrir, criar_corretora=criar_corretora, baixar=baixar,
                                   criar_derivativos=criar_derivativos, agora_ms=agora_ms)
    _salvar_status(pasta, itens, liberado, info["conta"], agora_ms)
    return {**info, "liberado": liberado, "travas": itens, "ordens": True}, destino


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 12: dinheiro de verdade, travado até tudo passar")
    parser.add_argument("--status", action="store_true", help="só mostrar as travas e a conta, sem mandar ordem")
    parser.add_argument("--confirmar", action="store_true", help="a confirmação digitada, com o valor do teto")
    parser.add_argument("--nao-abrir", action="store_true", help="não abrir o relatório no navegador")
    args = parser.parse_args(argv)
    import config
    try:
        if args.confirmar:
            confirmar(config)
        else:
            executar(config, PASTA, abrir=not args.nao_abrir, so_status=args.status)
    except okx.ErroDaCorretora as erro:
        raise SystemExit(f"A OKX não respondeu como esperado: {erro}\nConfira a internet e a chave de verdade e rode de "
                         "novo.")


if __name__ == "__main__":
    main()
