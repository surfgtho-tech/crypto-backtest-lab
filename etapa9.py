"""
ETAPA 9 — APRENDE SOZINHO: a campeã e as desafiantes, com prova em dados novos (sem dinheiro de verdade).

A cada rodada (uma por dia basta; a opção 8s já chama esta etapa sozinha depois de cada fechamento):
  1. atualiza as velas diárias das moedas da etapa 7 e o contexto;
  2. roda as 96 combinações da etapa 7 no histórico inteiro, até o último fechamento;
  3. a cada 30 dias, refaz a escolha com os 12 meses mais recentes; se mudou, ela vira desafiante;
  4. julga cada desafiante contra a campeã, só nos dias depois de ela ter sido escolhida, e troca a
     campeã quando a prova passa (veja robo/aprendizado.py).

A campeã é o que o radar (etapa 8) acompanha. O estado fica fora do projeto, junto com a conta de
mentira, em <pasta do paper>/aprendizado.json.

Como rodar:
    python etapa9.py              uma rodada (abre o relatório no fim)
    python etapa9.py --voltar     volta para a campeã anterior
    python etapa9.py --offline    usa só os dados já salvos e não grava nada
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
import etapa8  # noqa: E402
from robo import aprendizado, navegador, rotacao, universo  # noqa: E402
from robo import relatorio_etapa9 as relatorio  # noqa: E402
from robo.formato import data_br, pct  # noqa: E402
from robo.matriz import DIA  # noqa: E402

ARQUIVO_ESTADO = "aprendizado.json"
ARQUIVO_RELATORIO = Path("resultados") / "relatorio_etapa9.html"
SEMENTE = 20261222


def _inteiro(x, minimo=1):
    return isinstance(x, int) and not isinstance(x, bool) and x >= minimo


def validar(cfg):
    p = {
        "a_cada_dias": getattr(cfg, "APRENDER_A_CADA_DIAS", 30),
        "dias_minimos": getattr(cfg, "APRENDER_DIAS_MINIMOS", 90),
        "dias_maximos": getattr(cfg, "APRENDER_DIAS_MAXIMOS", 180),
        "confianca": getattr(cfg, "APRENDER_CONFIANCA", 0.95),
        "amostras": getattr(cfg, "APRENDER_AMOSTRAS", 2000),
        "maximo_desafiantes": getattr(cfg, "APRENDER_MAXIMO_DESAFIANTES", 6),
    }
    erros = []
    for nome, chave in (("APRENDER_A_CADA_DIAS", "a_cada_dias"), ("APRENDER_DIAS_MINIMOS", "dias_minimos"),
                        ("APRENDER_DIAS_MAXIMOS", "dias_maximos"), ("APRENDER_AMOSTRAS", "amostras"),
                        ("APRENDER_MAXIMO_DESAFIANTES", "maximo_desafiantes")):
        if not _inteiro(p[chave]):
            erros.append(f"{nome} precisa ser um número inteiro maior que zero")
    if not (isinstance(p["confianca"], float) and 0.5 <= p["confianca"] < 1):
        erros.append("APRENDER_CONFIANCA precisa ficar entre 0.5 e 1 (0.95 = 95%)")
    if not erros and p["dias_maximos"] < p["dias_minimos"]:
        erros.append("APRENDER_DIAS_MAXIMOS precisa ser maior ou igual a APRENDER_DIAS_MINIMOS")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    p.update(busca=cfg.BUSCA_ETAPA7, quantas=getattr(cfg, "CANDIDATAS_ETAPA7", 4),
             minimo_operacoes=getattr(cfg, "WF_MINIMO_OPERACOES", 8), treino_meses=getattr(cfg, "WF_TREINO_MESES", 12),
             bloco=getattr(cfg, "BOOTSTRAP_BLOCO_DIAS", 10), limite_queda=abs(cfg.FUNIL.get("queda_maxima") or 0.35),
             taxa=cfg.TAXA)
    return p


def caminho_do_estado(cfg):
    _, pasta_paper = etapa5.validar(cfg)
    return pasta_paper / ARQUIVO_ESTADO


def ler_estado(caminho):
    if not os.path.exists(caminho):
        return None
    estado = json.loads(Path(caminho).read_text(encoding="utf-8"))
    if estado.get("versao") != aprendizado.VERSAO:
        raise SystemExit(f"O arquivo {caminho} é de outra versão do robô. Guarde uma cópia e apague-o para recomeçar.")
    return estado


def salvar_estado(caminho, estado):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporario, caminho)


def ultimo_dia_fechado(agora_ms):
    """O último dia (UTC) cuja vela diária já fechou."""
    return int(agora_ms) // DIA * DIA - DIA


def precisa_rodar(cfg, agora_ms=None):
    """Para o modo sempre ligado: roda uma vez por fechamento diário novo."""
    estado = ler_estado(caminho_do_estado(cfg))
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    return estado is None or estado.get("ultima_rodada") is None or estado["ultima_rodada"] < ultimo_dia_fechado(agora_ms)


def montar_matriz(cfg, pasta_base, offline, criar_corretora, baixar, criar_derivativos):
    """As 96 combinações da etapa 7 no histórico inteiro, com os dados atualizados."""
    pasta_base = Path(pasta_base)
    arquivo7 = pasta_base / etapa7.ARQUIVO_SAIDA
    if not arquivo7.exists():
        print("Ainda não tenho a cesta da etapa 7 nesta pasta. Vou rodar a etapa 7 primeiro...\n")
        etapa7.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora, baixar=baixar,
                        criar_derivativos=criar_derivativos)
        print()
    e7 = json.loads(arquivo7.read_text(encoding="utf-8"))
    salvo = universo.carregar(pasta_base / etapa7.ARQUIVO_UNIVERSO)
    if not salvo:
        raise SystemExit("Não achei o universo da etapa 7. Rode a etapa 7 de novo (opção 7).")
    inicio, pasta_dados = e7["meta"]["data_inicial"], pasta_base / "dados"
    velas = etapa8.atualizar_velas(cfg, salvo, pasta_dados, inicio, offline, criar_corretora)
    if len(velas) < 3:
        raise SystemExit("Faltam os preços das moedas da etapa 7. Rode sem --offline para baixar.")
    series = etapa8.obter_contexto(pasta_dados, inicio, offline, baixar, criar_derivativos)
    cesta = rotacao.montar_cesta(velas)
    freios = rotacao.freios(cesta, series, cfg.VIX_ALTO, cfg.DOLAR_SUBINDO, cfg.FUNDING_ALTO)
    m, faltando = rotacao.matriz_da_cesta(cesta, cfg.BUSCA_ETAPA7, freios, cfg.CAPITAL_INICIAL, cfg.TAXA,
                                          e7["meta"]["slippage"])
    return m, e7, faltando


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None, baixar=None,
             criar_derivativos=None, agora_ms=None):
    pasta_base = Path(pasta_base)
    p = validar(cfg)
    caminho = caminho_do_estado(cfg)
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)

    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 9: aprende sozinho (campeã e desafiantes)")
    print(" (a regra só troca com prova em dados novos; nada aqui usa dinheiro de verdade)")
    print("=" * 64)
    print("1/3  " + ("Lendo os preços já salvos..." if offline else "Atualizando os preços das moedas da etapa 7..."))
    inicio = time.perf_counter()
    m, e7, faltando = montar_matriz(cfg, pasta_base, offline, criar_corretora, baixar, criar_derivativos)
    p["slippage"] = e7["meta"]["slippage"]
    print(f"2/3  {len(m.combos)} combinações rodadas até {data_br(int(m.dias[-1]))} "
          f"({time.perf_counter() - inicio:.0f} s)")
    for nome in faltando:
        print(f"  - freio {nome}: sem dados nesta rodada, as combinações com ele ficaram de fora.")

    estado = ler_estado(caminho)
    if estado is None:
        estado = aprendizado.novo_estado(e7.get("escolhidas_agora", []), int(m.dias[-1]) + DIA,
                                         "escolhida pela etapa 7 com os últimos 12 meses", agora_ms)
        print(f"  Primeira rodada: a campeã é a escolha da etapa 7 ({aprendizado.nomes(estado['campea']['estrategias'])}).")
    print("3/3  Julgando as desafiantes...")
    eventos = aprendizado.rodada(estado, m, p, agora_ms, semente=SEMENTE)
    for texto in eventos:
        print(f"  {texto}")
    if not eventos:
        print("  Nada mudou nesta rodada.")
    if not offline:
        salvar_estado(caminho, estado)

    campea = estado["campea"]
    print(f"\nCampeã desde {data_br(campea['desde'])}: {aprendizado.nomes(campea['estrategias'])}")
    for d in estado["desafiantes"]:
        print("  " + situacao(d, p))
    info = {"estado": estado, "parametros": p, "m": m, "agora_ms": agora_ms, "eventos": eventos,
            "caminho_estado": str(caminho), "faltando": faltando}
    destino = relatorio.gerar_relatorio(info, pasta_base / ARQUIVO_RELATORIO)
    print(f"\nRelatório: {destino}")
    if abrir:
        navegador.abrir(destino)
    return info, destino


def situacao(d, p):
    """Uma frase sobre a desafiante: quanto já correu, o último julgamento e o próximo."""
    x, u = d["medida"], d.get("ultimo_julgamento")
    if x["dias"] < 1:
        return f"Desafiante {d['id']}: começa a contar em {data_br(d['desde'])}."
    texto = f"Desafiante {d['id']}: {x['dias']} dias, {pct(x['resultado'])} contra {pct(x['campea'])} da campeã"
    if x["marco"] is not None:
        texto += f"; julgada hoje: p = {x['p']:.4f} (precisava ficar abaixo de {x['limite']:.4f})"
    elif u:
        texto += f"; no julgamento com {u['dias']} dias, p = {u['p']:.4f} (precisava ficar abaixo de {u['limite']:.4f})"
    proximo = aprendizado.proximo_marco(x["dias"], p)
    texto += f"; próximo julgamento com {proximo} dias." if proximo else "; era o último julgamento."
    return texto


def voltar(cfg, agora_ms=None):
    caminho = caminho_do_estado(cfg)
    estado = ler_estado(caminho)
    if estado is None or estado.get("ultima_rodada") is None:
        raise SystemExit("A etapa 9 ainda não rodou: não há campeã para trocar.")
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    aprendizado.voltar(estado, estado["ultima_rodada"] + DIA, agora_ms)
    salvar_estado(caminho, estado)
    print(estado["eventos"][-1]["texto"])
    return estado


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 9: aprende sozinho, com prova em dados novos")
    parser.add_argument("--offline", action="store_true", help="usar só os dados já salvos e não gravar nada")
    parser.add_argument("--nao-abrir", action="store_true", help="não abrir o relatório no navegador")
    parser.add_argument("--voltar", action="store_true", help="voltar para a campeã anterior")
    args = parser.parse_args(argv)
    import config
    if args.voltar:
        voltar(config)
    else:
        executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir)


if __name__ == "__main__":
    main()
