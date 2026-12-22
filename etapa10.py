"""
ETAPA 10 — DISJUNTORES: limites de perda por dia, semana e mês, a parada pela queda e o tamanho das compras
pela volatilidade (sem dinheiro de verdade).

O que esta etapa faz:
  1. confere os disjuntores na conta de mentira da etapa 5, no último fechamento: o que eles fariam agora;
  2. testa os disjuntores no histórico da campeã da cesta (etapa 9), com e sem, lado a lado;
  3. mostra o tamanho que cada compra nova teria hoje, pela volatilidade de cada moeda.
A situação fica em <pasta do paper>/disjuntores_paper.json. A conta demo (etapa 11) vai obedecer aos
mesmos disjuntores, medidos na conta dela.

Como rodar:
    python etapa10.py            confere e testa (abre o relatório no fim)
    python etapa10.py --parar    para tudo na hora (cria o arquivo PARAR.txt na pasta do paper)
    python etapa10.py --religar  tira a parada, depois de você conferir o que aconteceu
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

import etapa5  # noqa: E402
import etapa7  # noqa: E402
import etapa8  # noqa: E402
import etapa9  # noqa: E402
from robo import aprendizado, disjuntores, navegador, paper, universo, walkforward  # noqa: E402
from robo import relatorio_etapa10 as relatorio  # noqa: E402
from robo.formato import data_br, pct  # noqa: E402

ARQUIVO_PARAR = "PARAR.txt"
ARQUIVO_ESTADO = "disjuntores_paper.json"
ARQUIVO_RELATORIO = Path("resultados") / "relatorio_etapa10.html"


def _fracao(x, minimo=0.0, maximo=1.0):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and minimo < x < maximo


def validar(cfg):
    p = {"dia": getattr(cfg, "PERDA_MAXIMA_DIA", 0.05), "semana": getattr(cfg, "PERDA_MAXIMA_SEMANA", 0.10),
         "mes": getattr(cfg, "PERDA_MAXIMA_MES", 0.15), "queda_config": getattr(cfg, "QUEDA_PARA_PARAR", None),
         "alvo": getattr(cfg, "VOLATILIDADE_ALVO", 0.60), "janela": getattr(cfg, "VOLATILIDADE_JANELA_DIAS", 30),
         "minimo": getattr(cfg, "TAMANHO_MINIMO", 0.25)}
    erros = []
    for nome, chave in (("PERDA_MAXIMA_DIA", "dia"), ("PERDA_MAXIMA_SEMANA", "semana"), ("PERDA_MAXIMA_MES", "mes")):
        if not _fracao(p[chave]):
            erros.append(f"{nome} precisa ficar entre 0 e 1 (0.03 = 3%)")
    if p["queda_config"] is not None and not _fracao(p["queda_config"]):
        erros.append("QUEDA_PARA_PARAR precisa ser None ou ficar entre 0 e 1 (0.30 = 30%)")
    if not _fracao(p["alvo"], 0.0, 5.0):
        erros.append("VOLATILIDADE_ALVO precisa ser positiva (0.60 = 60% ao ano)")
    if not (isinstance(p["janela"], int) and not isinstance(p["janela"], bool) and p["janela"] >= 10):
        erros.append("VOLATILIDADE_JANELA_DIAS precisa ser um número inteiro de pelo menos 10 dias")
    if not (_fracao(p["minimo"]) or p["minimo"] == 1):
        erros.append("TAMANHO_MINIMO precisa ficar entre 0 e 1 (0.25 = 25% do tamanho normal)")
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    p["limite_config"] = abs(cfg.FUNIL.get("queda_maxima") or 0.35)
    return p


def limite_de_queda(p, auditoria):
    """A queda que para tudo: a do config, se você escolheu uma; senão a de 1 em 20 anos do Monte Carlo
    da auditoria, sem passar do limite da carteira (o que vier primeiro)."""
    if p["queda_config"] is not None:
        return float(p["queda_config"]), "QUEDA_PARA_PARAR do config.py"
    mc = ((auditoria or {}).get("limites_para_disjuntores") or {}).get("queda_1_em_20_anos")
    if mc is not None and abs(mc) < p["limite_config"]:
        return float(abs(mc)), "a queda de 1 em 20 anos do Monte Carlo"
    return float(p["limite_config"]), "o limite de queda da carteira (FUNIL do config.py)"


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


def pasta_paper(cfg):
    return etapa5.validar(cfg)[1]


def avaliar_agora(cfg, pasta_base=PASTA, agora_ms=None):
    """Os disjuntores na conta de mentira, no último fechamento. Devolve (estado, eventos), ou (None, []) sem conta."""
    p = validar(cfg)
    pasta = pasta_paper(cfg)
    conta_arquivo = pasta / "conta.json"
    if not conta_arquivo.exists():
        return None, []
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    conta = paper.carregar(str(conta_arquivo))
    limite, de_onde = limite_de_queda(p, _ler_json(Path(pasta_base) / etapa8.ARQUIVO_ETAPA6))
    limites = {"dia": p["dia"], "semana": p["semana"], "mes": p["mes"], "queda": limite}
    dias, valores = disjuntores.fechamentos(conta["rodadas"], antes_de_ms=agora_ms)
    anterior = _ler_json(pasta / ARQUIVO_ESTADO)
    estado, eventos = disjuntores.avaliar(dias, valores, conta["capital"], limites, anterior,
                                          (pasta / ARQUIVO_PARAR).exists(), agora_ms)
    estado.update(limites=limites, limite_de_onde=de_onde, conta="conta de mentira (etapa 5)", atualizado_ms=agora_ms)
    _salvar_json(pasta / ARQUIVO_ESTADO, estado)
    return estado, eventos


def _pior_mes(dias, valores):
    if len(valores) < 2:
        return None
    meses = np.asarray(dias, dtype="datetime64[ms]").astype("datetime64[M]")
    piores, inicio = [], 1.0
    for mes in np.unique(meses):
        fim = float(valores[meses == mes][-1])
        piores.append(fim / inicio - 1)
        inicio = fim
    return float(min(piores))


def metricas(dias, valores):
    base = walkforward._metricas(dias, valores)
    return {**base, "pior_mes": _pior_mes(dias, valores)}


def simulacao(cfg, pasta_base, p, offline, criar_corretora, baixar, criar_derivativos):
    """Os disjuntores no histórico da campeã da cesta (ou da escolha da etapa 7, antes da etapa 9)."""
    m, e7, _ = etapa9.montar_matriz(cfg, pasta_base, offline, criar_corretora, baixar, criar_derivativos)
    estado9 = etapa9.ler_estado(etapa9.caminho_do_estado(cfg))
    estrategias = estado9["campea"]["estrategias"] if estado9 else e7.get("escolhidas_agora", [])
    de_quem = "a campeã da etapa 9" if estado9 else "a escolha da etapa 7"
    colunas, _ = aprendizado.colunas(m, estrategias)
    limite, de_onde = limite_de_queda(p, e7)
    limites = {"dia": p["dia"], "semana": p["semana"], "mes": p["mes"], "queda": limite}
    slippage = e7["meta"]["slippage"]
    sim = disjuntores.simular(m, colunas, limites, p["alvo"], p["minimo"], p["janela"], cfg.TAXA, slippage)
    sem_parada = disjuntores.simular(m, colunas, {**limites, "queda": 10.0}, p["alvo"], p["minimo"], p["janela"],
                                     cfg.TAXA, slippage)  # só as pausas e o tamanho: mostra o peso de cada parte
    sim.update(estrategias=estrategias, de_quem=de_quem, limites=limites, limite_de_onde=de_onde,
               sem_parada=sem_parada["com"], dias_pausados_sem_parada=sem_parada["dias_pausados"],
               metricas_sem=metricas(sim["dias"], sim["sem"]), metricas_com=metricas(sim["dias"], sim["com"]),
               metricas_sem_parada=metricas(sim["dias"], sem_parada["com"]))
    return sim, e7


def tamanhos(cfg, pasta_base, p, e7):
    """O tamanho de uma compra nova hoje, moeda por moeda, pela volatilidade dos últimos dias."""
    salvo = universo.carregar(Path(pasta_base) / etapa7.ARQUIVO_UNIVERSO)
    velas = etapa8.atualizar_velas(cfg, salvo, Path(pasta_base) / "dados", e7["meta"]["data_inicial"], True, None)
    linhas = []
    for moeda, v in velas.items():
        fecha = v["close"].to_numpy(dtype=float)
        r = fecha[1:] / fecha[:-1] - 1
        vol = disjuntores.volatilidade(r, p["janela"])
        linhas.append({"moeda": moeda, "volatilidade": vol,
                       "multiplicador": disjuntores.multiplicador(r, p["alvo"], p["minimo"], p["janela"])})
    return sorted(linhas, key=lambda x: x["multiplicador"])


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, criar_corretora=None, baixar=None,
             criar_derivativos=None, agora_ms=None):
    pasta_base = Path(pasta_base)
    p = validar(cfg)
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 10: disjuntores (limites de perda e tamanho das compras)")
    print(" (nada aqui usa dinheiro de verdade)")
    print("=" * 64)
    print("1/3  Os disjuntores na conta de mentira da etapa 5, no último fechamento...")
    estado, eventos = avaliar_agora(cfg, pasta_base, agora_ms)
    if estado is None:
        print("  Ainda não existe conta de mentira (rode a etapa 5); o teste no histórico roda mesmo assim.")
    else:
        print("  " + disjuntores.frase(estado))
        if estado["medidas"]:
            med = estado["medidas"]
            print(f"  Fechamento de {data_br(med['fechamento'])}: dia {pct(med['dia'])}, semana {pct(med['semana'])}, "
                  f"mês {pct(med['mes'])}, queda desde o topo {pct(med['queda'])} "
                  f"(para em {pct(-estado['limites']['queda'])})")
    print("\n2/3  Os disjuntores no histórico da cesta, com e sem...")
    sim, e7 = simulacao(cfg, pasta_base, p, offline, criar_corretora, baixar, criar_derivativos)
    sem, meio, com = sim["metricas_sem"], sim["metricas_sem_parada"], sim["metricas_com"]
    print(f"  {sim['de_quem'].capitalize()}, de {data_br(int(sim['dias'][0]))} a {data_br(int(sim['dias'][-1]))}:")
    print(f"  sem disjuntores:         {pct(sem['retorno'])} (queda máxima {pct(sem['queda_maxima'])})")
    print(f"  só pausas e tamanho:     {pct(meio['retorno'])} (queda máxima {pct(meio['queda_maxima'])}), "
          f"{sim['dias_pausados_sem_parada']} dias sem compras novas")
    print(f"  com tudo, e a parada:    {pct(com['retorno'])} (queda máxima {pct(com['queda_maxima'])})"
          + (f": parado em {data_br(sim['parado_em'])}, e assim ficaria até você religar" if sim["parado_em"]
             else ": nenhuma parada"))
    print("\n3/3  O tamanho de uma compra nova hoje, pela volatilidade...")
    linhas = tamanhos(cfg, pasta_base, p, e7)
    menores = [x for x in linhas if x["multiplicador"] < 1]
    print("  " + (", ".join(f"{x['moeda']} {pct(x['multiplicador'], 0, sinal=False)}" for x in menores[:6])
                  if menores else "todas no tamanho normal") + (" do normal" if menores else ""))
    info = {"estado": estado, "simulacao": sim, "tamanhos": linhas, "parametros": p, "agora_ms": agora_ms,
            "pasta_paper": str(pasta_paper(cfg))}
    destino = relatorio.gerar_relatorio(info, pasta_base / ARQUIVO_RELATORIO)
    print(f"\nRelatório: {destino}")
    if abrir:
        navegador.abrir(destino)
    return info, destino


def parar(cfg, agora_ms=None):
    """Para tudo na hora: cria o PARAR.txt. A conta demo (etapa 11) vende tudo e não compra mais."""
    pasta = pasta_paper(cfg)
    pasta.mkdir(parents=True, exist_ok=True)
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    (pasta / ARQUIVO_PARAR).write_text(
        f"Criado em {datetime.fromtimestamp(agora_ms / 1000):%d/%m/%Y %H:%M} pela opção 10p.\n"
        "Enquanto este arquivo existir, o robô não compra nada e vende o que tiver.\n"
        "Para religar, use a opção 10r do rodar_windows.bat.\n", encoding="utf-8")
    estado, _ = avaliar_agora(cfg, PASTA, agora_ms)
    print(f"Parado. O arquivo {pasta / ARQUIVO_PARAR} fica valendo até você religar (opção 10r).")
    return estado


def religar(cfg, entrada=input, agora_ms=None):
    """Tira a parada, com confirmação digitada (quem para por queda precisa conferir o que aconteceu)."""
    pasta = pasta_paper(cfg)
    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    estado = _ler_json(pasta / ARQUIVO_ESTADO)
    parado = (pasta / ARQUIVO_PARAR).exists() or (estado or {}).get("situacao") == "parado"
    if not parado:
        print("Os disjuntores não estão parados: não há o que religar.")
        return estado
    if estado and estado.get("motivo"):
        print(f"Motivo da parada: {estado['motivo']}")
    resposta = entrada("Confira o relatório da etapa 10 antes. Para religar, digite RELIGAR e aperte Enter: ")
    if resposta.strip() != "RELIGAR":
        print("Nada mudou: o robô continua parado.")
        return estado
    if (pasta / ARQUIVO_PARAR).exists():
        (pasta / ARQUIVO_PARAR).unlink()
    if estado:
        estado, _ = disjuntores.religar(estado, agora_ms)
        _salvar_json(pasta / ARQUIVO_ESTADO, estado)
    print("Religado. As compras voltam a valer na próxima rodada.")
    return estado


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 10: disjuntores (sem dinheiro de verdade)")
    parser.add_argument("--offline", action="store_true", help="usar só os dados já salvos")
    parser.add_argument("--nao-abrir", action="store_true", help="não abrir o relatório no navegador")
    parser.add_argument("--parar", action="store_true", help="parar tudo na hora (cria o PARAR.txt)")
    parser.add_argument("--religar", action="store_true", help="tirar a parada, com confirmação")
    args = parser.parse_args(argv)
    import config
    if args.parar:
        parar(config)
    elif args.religar:
        religar(config)
    else:
        executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir)


if __name__ == "__main__":
    main()
