"""
ETAPA 5 — paper trading: o robô ao vivo, com dinheiro de mentira

Roda a carteira da etapa 4 com os preços de agora. Nada de dinheiro de verdade e nenhuma chave de API:
só dados públicos. A cada rodada, ele confere as velas que fecharam, decide como o backtest decidiria e
anota tudo numa conta de mentira, guardada fora da pasta do projeto.

Como rodar:
    python etapa5.py              uma rodada agora e o relatório
    python etapa5.py --sempre     fica ligado: uma rodada a cada hora, 5 minutos depois da hora cheia
    python etapa5.py --offline    não baixa nada; só refaz o relatório com o que já está salvo
    python etapa5.py --recomecar  guarda a conta atual com a data no nome e começa uma nova
    python etapa5.py --nao-abrir  não abre o relatório no navegador
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

PASTA = Path(__file__).resolve().parent
if str(PASTA) not in sys.path:
    sys.path.insert(0, str(PASTA))

import etapa4  # noqa: E402
from robo import contexto, dados, navegador, paper  # noqa: E402
from robo import relatorio_etapa5 as relatorio  # noqa: E402
from robo.formato import data_hora_pc, data_pc, moeda, pct  # noqa: E402

ARQUIVO_CARTEIRA = Path("resultados") / "carteira_etapa4.json"
ARQUIVO_FILTROS = Path("resultados") / "filtros_etapa4b.json"
TRAVA_MAXIMA_S = 30 * 60  # uma trava mais velha que isso é de uma rodada que foi interrompida


def _numero(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _inteiro(x):
    return isinstance(x, int) and not isinstance(x, bool)


def validar(cfg):
    capital = getattr(cfg, "CAPITAL_DO_PAPER", 1000.0)
    dias = getattr(cfg, "PAPER_DIAS_MINIMOS", 90)
    ops = getattr(cfg, "PAPER_OPERACOES_MINIMAS", 10)
    ao_vivo = getattr(cfg, "PAPER_AO_VIVO_MINIMO", 0.90)
    pasta = getattr(cfg, "PASTA_DO_PAPER", None)
    erros = []
    if not (_numero(capital) and capital > 0):
        erros.append("CAPITAL_DO_PAPER precisa ser um valor positivo em USDT (ex.: 1000)")
    if not (_inteiro(dias) and dias >= 1):
        erros.append("PAPER_DIAS_MINIMOS precisa ser um número inteiro de dias (ex.: 90)")
    if not (_inteiro(ops) and ops >= 1):
        erros.append("PAPER_OPERACOES_MINIMAS precisa ser um número inteiro (ex.: 10)")
    if not (_numero(ao_vivo) and 0 < ao_vivo <= 1):
        erros.append("PAPER_AO_VIVO_MINIMO precisa ficar entre 0 e 1 (0.90 = 90%)")
    if pasta is not None and not isinstance(pasta, str):
        erros.append('PASTA_DO_PAPER precisa ser None ou um caminho entre aspas, ex.: "C:/robo-paper"')
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    pasta = Path(pasta).expanduser() if pasta else Path.home() / "robo-cripto-paper"
    return float(capital), pasta


# ---------------------------------------------------------------- a conta

def criar_conta(cfg, pasta_base, capital, offline, criar_corretora, agora_ms):
    arquivo = pasta_base / ARQUIVO_CARTEIRA
    if not arquivo.exists():
        # o paper trading roda a carteira da etapa 4: se ainda não existe, roda a etapa 4 antes
        print("Ainda não tenho a carteira da etapa 4 nesta pasta. Vou rodar a etapa 4 primeiro...\n")
        etapa4.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora)
        print()
    salvo = json.loads(arquivo.read_text(encoding="utf-8"))
    if not salvo["fatias"]:
        raise SystemExit("A carteira da etapa 4 está vazia: não há o que rodar no paper trading.")
    filtro = None
    arquivo_filtros = pasta_base / ARQUIVO_FILTROS
    if arquivo_filtros.exists():
        f4b = json.loads(arquivo_filtros.read_text(encoding="utf-8"))
        filtro = next((f for f in f4b["filtros"] if f["id"] == f4b.get("escolhido")), None)
        if filtro:
            filtro = {k: filtro[k] for k in ("id", "serie", "nome", "regra", "acima_de", "abaixo_de", "media") if k in filtro}
    return paper.nova_conta(salvo["meta"], salvo["fatias"], filtro, capital, agora_ms)


class Trava:
    """Impede duas rodadas ao mesmo tempo na mesma conta (por exemplo, duas janelas abertas)."""

    def __init__(self, caminho_conta):
        self.caminho = f"{caminho_conta}.trava"

    def __enter__(self):
        os.makedirs(os.path.dirname(self.caminho) or ".", exist_ok=True)
        if os.path.exists(self.caminho) and time.time() - os.path.getmtime(self.caminho) > TRAVA_MAXIMA_S:
            os.remove(self.caminho)  # sobra de uma rodada que foi interrompida
        try:
            fd = os.open(self.caminho, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            raise SystemExit("Outra rodada do paper trading está rodando agora (outra janela aberta?). "
                             f"Se não estiver, apague o arquivo {self.caminho} e rode de novo.")
        with os.fdopen(fd, "w") as arquivo:
            arquivo.write(str(os.getpid()))
        return self

    def __exit__(self, *_):
        try:
            os.remove(self.caminho)
        except FileNotFoundError:
            pass


# ---------------------------------------------------------------- uma rodada

def _preco_agora(ex, par):
    try:
        preco = ex.fetch_ticker(par).get("last")
        return float(preco) if preco else None
    except Exception:  # sem internet, corretora fora do ar: a ordem fica para a próxima rodada
        return None


def _abertura_agora(ex, par, timeframe, vela_aberta):
    """A abertura da vela que está aberta agora (o stop é calculado a partir dela, como no backtest)."""
    try:
        for v in ex.fetch_ohlcv(par, timeframe, since=int(vela_aberta), limit=2):
            if int(v[0]) == int(vela_aberta):
                return float(v[1])
    except Exception:
        pass
    return None


def _estado(f, preco):
    if f["aberta"]:
        return f"comprado desde {data_hora_pc(f['aberta']['ts'])} ({pct(valor_fatia(f, preco) / f['aberta']['investido'] - 1)})"
    return "fora do mercado, esperando sinal de compra"


def valor_fatia(f, preco):
    return paper.valor(f, preco)


def baixar_velas(conta, pasta_dados, criar_corretora):
    corretoras = [conta["corretora"]] + [c for c in ("binance", "bybit", "okx") if c != conta["corretora"]]
    pares = list(dict.fromkeys(f["par"] for f in conta["fatias"]))
    timeframes = list(dict.fromkeys(f["timeframe"] for f in conta["fatias"]))
    extra = {"criar": criar_corretora} if criar_corretora else {}
    ex, disponiveis = dados.conectar(corretoras, pares, timeframes, **extra)
    if ex.id != conta["corretora"]:
        print(f"  Aviso: a conta foi criada com a {conta['corretora']}; agora estou usando a {ex.id}.")
    velas = {}
    for f in conta["fatias"]:
        chave = (f["par"], f["timeframe"])
        if chave not in velas and f["par"] in disponiveis:
            velas[chave] = dados.data_download(ex, f["par"], f["timeframe"], conta["data_inicial"], pasta_dados)
    return ex, velas


def ler_velas_salvas(conta, pasta_dados):
    corretoras = [conta["corretora"]] + [c for c in ("binance", "bybit", "okx") if c != conta["corretora"]]
    velas = {}
    for f in conta["fatias"]:
        _, v = dados.ler_salvo(corretoras, f["par"], f["timeframe"], conta["data_inicial"], pasta_dados)
        if v is not None:
            velas[(f["par"], f["timeframe"])] = v
    return velas


def mascaras_do_filtro(conta, velas, pasta_dados, offline, baixar, ex):
    """Se a etapa 4b escolheu um filtro, a máscara 'pode comprar' de cada par."""
    filtro = conta.get("filtro")
    if not filtro:
        return {}
    if filtro["serie"] == "btc":
        ano = int(str(conta["data_inicial"])[:4])
        desde = f"{ano - 1}-01-01"
        if offline or ex is None:
            _, v = dados.ler_salvo([conta["corretora"]], "BTC/USDT", "1d", desde, pasta_dados)
        else:
            v = dados.data_download(ex, "BTC/USDT", "1d", desde, pasta_dados, mostrar=False)
        serie = contexto.diario_das_velas(v) if v is not None else None
    else:
        serie, _ = contexto.obter(filtro["serie"], pasta_dados, offline, baixar)
    if serie is None:
        print(f"  Aviso: sem os dados do filtro ({filtro['nome']}); nesta rodada o robô não abre compras.")
        return {chave: None for chave in velas}
    return {chave: paper.permissao_do_filtro(filtro, serie, v) for chave, v in velas.items()}


def calcular_sinais(conta, velas, mascaras):
    """Sinais de cada fatia com os dados desta rodada (com o filtro da etapa 4b, se houver)."""
    saida = {}
    for k, f in enumerate(conta["fatias"]):
        v = velas.get((f["par"], f["timeframe"]))
        if v is None:
            continue
        mascara = mascaras.get((f["par"], f["timeframe"]), "sem filtro")
        if mascara is None:  # o filtro não tem dados: nesta rodada o robô não abre compras
            mascara = [False] * len(v)
        saida[k] = paper.sinais(f, v, None if isinstance(mascara, str) else mascara)
    return saida


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, recomecar=False, criar_corretora=None, baixar=None):
    pasta_base = Path(pasta_base)
    capital, pasta_conta = validar(cfg)
    caminho = str(pasta_conta / "conta.json")
    pasta_dados = pasta_base / "dados"

    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 5: paper trading (dinheiro de mentira, preços de verdade)")
    print("=" * 64)
    with Trava(caminho):
        if recomecar:
            copia = paper.guardar_copia(caminho, time.time() * 1000)
            if copia:
                print(f"A conta antiga ficou guardada em {copia}")
        nova = not os.path.exists(caminho)
        if nova and offline:
            raise SystemExit("Ainda não existe conta de mentira. Rode uma vez sem --offline para criar.")

        ex = None
        if offline:
            print("Modo offline: não baixo nada e não decido nada; só refaço o relatório.")
            conta = paper.carregar(caminho)
            velas = ler_velas_salvas(conta, pasta_dados)
            agora_ms = conta["rodadas"][-1]["ts"] if conta["rodadas"] else conta["criada_ms"]
            eventos = {}
            sinais = calcular_sinais(conta, velas, mascaras_do_filtro(conta, velas, pasta_dados, True, baixar, None))
        else:
            if nova:
                agora_ms = int(time.time() * 1000)
                conta = criar_conta(cfg, pasta_base, capital, offline, criar_corretora, agora_ms)
            else:
                conta = paper.carregar(caminho)
            print(f"Conta de mentira: {caminho}")
            if nova:
                n = len(conta["fatias"])
                print(f"  Nova: {moeda(conta['capital'], 0)} USDT divididos em {n} fatias de "
                      f"{moeda(conta['capital'] / n, 0)}" + (f" · filtro: {conta['filtro']['nome']}" if conta["filtro"] else ""))
            print("\n1/3  Atualizando os preços (dados públicos, sem chave de API)...")
            ex, velas = baixar_velas(conta, pasta_dados, criar_corretora)
            agora_ms = int(ex.milliseconds())
            if nova:
                conta["criada_ms"] = agora_ms
            mascaras = mascaras_do_filtro(conta, velas, pasta_dados, offline, baixar, ex)

            print("\n2/3  Conferindo as velas que fecharam e decidindo...")
            precos, eventos, novas_total = {}, {}, 0
            sinais = calcular_sinais(conta, velas, mascaras)
            for k, f in enumerate(conta["fatias"]):
                v = velas.get((f["par"], f["timeframe"]))
                if v is None:
                    print(f"  - {f['par']}: sem dados nesta rodada, fica para a próxima.")
                    continue
                if f["par"] not in precos:
                    precos[f["par"]] = _preco_agora(ex, f["par"])
                entrada, saida = sinais[k]
                antes = f["ultima_vela"]
                eventos[k] = paper.avancar(
                    f, v, entrada, saida, conta["taxa"], conta["slippage"], agora_ms,
                    lambda vela, par=f["par"], tf=f["timeframe"]: (precos.get(par), _abertura_agora(ex, par, tf, vela)))
                novas = int(((v["timestamp"] > antes) if antes is not None else v["timestamp"] < 0).sum())
                novas_total += novas
                ultimo = float(v["close"].iloc[-1])
                preco = precos.get(f["par"]) or ultimo
                texto = "; ".join(eventos[k]) if eventos[k] else _estado(f, preco)
                print(f"  {f['par']} {f['timeframe']} · {f['descricao']}: {texto}")
            for f in conta["fatias"]:  # para o gráfico: sem preço de agora, vale o último fechamento
                v = velas.get((f["par"], f["timeframe"]))
                if not precos.get(f["par"]) and v is not None:
                    precos[f["par"]] = float(v["close"].iloc[-1])
            paper.registrar_rodada(conta, agora_ms, precos, novas_total)
            paper.salvar(conta, caminho)
            _registro(pasta_conta, agora_ms, conta, eventos)

        print("\n3/3  Montando o relatório...")
        info = relatorio.preparar(conta, velas, sinais, cfg, agora_ms)
        salvar_checklist(pasta_conta, info["checklist"], agora_ms)
        destino = relatorio.gerar_relatorio(info, pasta_base / "resultados" / "relatorio_etapa5.html")

    total = info["total"]
    print(f"\nConta: {moeda(total)} USDT ({pct(total / conta['capital'] - 1)}) desde {data_pc(conta['criada_ms'])}"
          f" · {info['abertas']} {'posição aberta' if info['abertas'] == 1 else 'posições abertas'}"
          f" · {info['fechadas']} {'operação fechada' if info['fechadas'] == 1 else 'operações fechadas'}")
    print(f"Ao vivo x backtest: {info['frase_conferencia']}")
    ok = sum(1 for _, situacao, _ in info["checklist"] if situacao == "ok")
    print(f"Pronto para a conta demo da corretora: {ok} de {len(info['checklist'])} itens ok.")
    print(f"\nRelatório: {destino}")
    if abrir:
        navegador.abrir(destino)
    return {"conta": conta, "info": info, "caminho": destino, "arquivo_conta": caminho, "eventos": eventos}


def salvar_checklist(pasta, itens, agora_ms):
    """Guarda o checklist ao lado da conta: a etapa 12 (dinheiro de verdade) só liga se ele passar em tudo."""
    dados = {"ms": int(agora_ms), "checklist": [{"item": a, "situacao": s, "detalhe": d} for a, s, d in itens]}
    temporario = pasta / "checklist_paper.json.tmp"
    temporario.write_text(json.dumps(dados, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporario, pasta / "checklist_paper.json")


def _registro(pasta, agora_ms, conta, eventos):
    """Uma linha por rodada em registro.txt, ao lado da conta, para conferir depois o que aconteceu."""
    partes = [f"{conta['fatias'][k]['par']}: {'; '.join(e)}" for k, e in eventos.items() if e]
    linha = (f"{datetime.fromtimestamp(agora_ms / 1000):%Y-%m-%d %H:%M} · conta {conta['rodadas'][-1]['total']:.2f} USDT"
             + (" · " + " | ".join(partes) if partes else ""))
    with open(pasta / "registro.txt", "a", encoding="utf-8") as arquivo:
        arquivo.write(linha + "\n")


# ---------------------------------------------------------------- sempre ligado

def proxima_rodada(agora_s):
    """5 minutos depois da próxima hora cheia (as velas de 4 horas e de 1 dia fecham na hora cheia)."""
    return ((int(agora_s) - 300) // 3600 + 1) * 3600 + 300


def manter_acordado(ligar):
    """No Windows, pede para o PC não entrar em suspensão enquanto o robô estiver ligado, como um player de vídeo
    faz. Não muda nenhuma configuração: quando a janela fecha, o Windows volta ao normal sozinho."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes
        continuo, sistema = 0x80000000, 0x00000001  # ES_CONTINUOUS, ES_SYSTEM_REQUIRED
        pedir = ctypes.windll.kernel32.SetThreadExecutionState
        pedir.argtypes, pedir.restype = [ctypes.c_uint32], ctypes.c_uint32
        return bool(pedir(continuo | sistema if ligar else continuo))
    except Exception:
        return False


def _primeira_frase(erro):
    texto = str(erro).strip()
    frase = texto.splitlines()[0].split(". ")[0].rstrip(".") if texto else "a rodada parou"
    return frase[:1].lower() + frase[1:]


def sempre(cfg, pasta_base=PASTA, abrir=True, criar_corretora=None, baixar=None,
           relogio=time.time, dormir=time.sleep, maximo=None, acordado=manter_acordado):
    """Uma rodada agora e outra a cada hora. Um erro numa rodada (internet caiu) não para o robô."""
    sem_sono = acordado(True)
    if sem_sono:
        print("Enquanto esta janela estiver aberta, o PC não entra em suspensão sozinho "
              "(a tela pode apagar, tudo bem; num notebook, não feche a tampa).")
    aviso = "Deixe esta janela aberta" if sem_sono else "Deixe esta janela aberta e o PC sem dormir"
    feitas = 0
    try:
        while True:
            try:
                executar(cfg, pasta_base, abrir=abrir and feitas == 0, criar_corretora=criar_corretora,
                         baixar=baixar)
            except SystemExit as erro:
                if feitas == 0:  # na primeira rodada, um problema (config, internet) para tudo, com a explicação
                    raise
                print(f"\nEsta rodada não rodou: {_primeira_frase(erro)}. Tento de novo na próxima, sozinho.")
            except Exception as erro:
                print(f"\nErro nesta rodada ({type(erro).__name__}: {erro}). Tento de novo na próxima.")
            feitas += 1
            if maximo is not None and feitas >= maximo:
                return feitas
            proxima = proxima_rodada(relogio())
            print(f"\nPróxima rodada às {datetime.fromtimestamp(proxima):%H:%M} (horário do PC). {aviso}. "
                  "Para parar, feche a janela ou aperte Ctrl+C.\n")
            while relogio() < proxima:
                dormir(max(1.0, min(30.0, proxima - relogio())))
    finally:
        acordado(False)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 5: paper trading com a carteira da etapa 4.")
    parser.add_argument("--sempre", action="store_true", help="fica ligado: uma rodada a cada hora")
    parser.add_argument("--offline", action="store_true", help="não baixa nada; só refaz o relatório")
    parser.add_argument("--recomecar", action="store_true", help="guarda a conta atual e começa uma nova")
    parser.add_argument("--nao-abrir", action="store_true", help="não abre o relatório no navegador")
    args = parser.parse_args(argv)
    import config

    try:
        if args.sempre:
            if args.recomecar:
                executar(config, PASTA, abrir=False, recomecar=True)
            sempre(config, PASTA, abrir=not args.nao_abrir)
        else:
            executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir, recomecar=args.recomecar)
    except KeyboardInterrupt:
        print("\nParado. A conta de mentira está salva; é só rodar de novo para continuar.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
