"""
ETAPA 8 — RADAR: o que as estratégias em observação estão fazendo agora, com a estatística de cada uma,
avisando no Telegram (sem dinheiro de verdade).

A cada rodada:
  1. atualiza as velas diárias das moedas da etapa 7 e o contexto (VIX, dólar, funding);
  2. roda as estratégias que o robô escolheria hoje e lê o que elas têm e o que fazem na próxima abertura;
  3. junta as posições e as ordens pendentes do paper trading (etapa 5), se a conta existir;
  4. manda um aviso no Telegram quando algo muda, e um resumo por dia.

Tudo sai marcado "em observação" enquanto a auditoria (etapas 6 e 7) não passar em todos os itens.

Como rodar:
    python etapa8.py                    uma rodada (abre o relatório no fim)
    python etapa8.py --sempre           uma rodada por hora, junto com o paper trading (deixe a janela aberta)
    python etapa8.py --testar-telegram  manda uma mensagem de teste
    python etapa8.py --descobrir-chat   mostra o número da sua conversa com o bot (para o arquivo da chave)
    python etapa8.py --offline          usa só os dados já salvos e não manda nada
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

import etapa5  # noqa: E402
import etapa7  # noqa: E402
from robo import contexto, dados, navegador, paper, radar, rotacao, telegram, universo  # noqa: E402
from robo import relatorio_etapa8 as relatorio  # noqa: E402
from robo.formato import data_br, moeda, pct  # noqa: E402

ARQUIVO_ETAPA6 = Path("resultados") / "estatistica_etapa6.json"
ARQUIVO_RELATORIO = Path("resultados") / "relatorio_etapa8.html"
FRESCO_HORAS = 6  # VIX, dólar e funding só são baixados de novo se o arquivo salvo tiver mais que isso
MENSAGEM_DE_TESTE = ("<b>Robô cripto</b>\nTeste: se você recebeu isto, o radar consegue te avisar no Telegram.\n"
                     "Estatística, não recomendação de investimento.")


def _hora(x):
    return isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 23


def validar(cfg):
    hora = getattr(cfg, "RADAR_HORA_DO_RESUMO", 8)
    silencio = getattr(cfg, "RADAR_SILENCIO", (23, 7))
    chaves = getattr(cfg, "TELEGRAM_CHAVES", None)
    erros = []
    if not _hora(hora):
        erros.append("RADAR_HORA_DO_RESUMO precisa ser uma hora cheia, de 0 a 23 (ex.: 8)")
    if silencio is not None and not (isinstance(silencio, (tuple, list)) and len(silencio) == 2
                                     and all(_hora(h) for h in silencio)):
        erros.append("RADAR_SILENCIO precisa ser None ou duas horas, de 0 a 23, ex.: (23, 7)")
    if chaves is not None and not isinstance(chaves, (str, os.PathLike)):
        erros.append('TELEGRAM_CHAVES precisa ser None ou o caminho do arquivo da chave, entre aspas')
    if erros:
        raise SystemExit("Tem algo para arrumar no config.py:\n  - " + "\n  - ".join(erros))
    return {"hora_do_resumo": hora, "silencio": tuple(silencio) if silencio else None, "chaves": chaves}


def em_silencio(agora_ms, silencio):
    """Entre as duas horas (relógio do PC), o aviso chega sem som."""
    if not silencio:
        return False
    hora, (de, ate) = datetime.fromtimestamp(agora_ms / 1000).hour, silencio
    return de <= hora < ate if de < ate else (hora >= de or hora < ate)


def _fresco(caminho):
    return os.path.exists(caminho) and time.time() - os.path.getmtime(caminho) < FRESCO_HORAS * 3600


def _ler_json(caminho):
    try:
        return json.loads(Path(caminho).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def atualizar_velas(cfg, salvo, pasta_dados, inicio, offline, criar_corretora):
    """As velas diárias das moedas da etapa 7, até o último dia que já fechou."""
    corretoras = list(dict.fromkeys(c for c in [salvo.get("corretora_de_pesquisa"), *cfg.CORRETORAS] if c))
    velas = {}
    if offline:
        for m in salvo["moedas"]:
            _, v = dados.ler_salvo(corretoras, m["par_pesquisa"], "1d", inicio, pasta_dados)
            if v is not None:
                velas[m["moeda"]] = v
        return velas
    extra = {"criar": criar_corretora} if criar_corretora else {}
    ex, disponiveis = dados.conectar(corretoras, [m["par_pesquisa"] for m in salvo["moedas"]], "1d", **extra)
    for m in salvo["moedas"]:
        if m["par_pesquisa"] in disponiveis:
            velas[m["moeda"]] = dados.data_download(ex, m["par_pesquisa"], "1d", inicio, pasta_dados, mostrar=False)
    return velas


def obter_contexto(pasta_dados, inicio, offline, baixar, criar_derivativos):
    """VIX, dólar e funding: os mesmos da etapa 7, baixados de novo só quando o salvo ficou velho."""
    series = {}
    for nome in ("vix", "dolar"):
        reaproveita = offline or _fresco(os.path.join(pasta_dados, contexto.FONTES[nome][1]))
        series[nome], _ = contexto.obter(nome, pasta_dados, reaproveita, baixar, desde=f"{int(inicio[:4]) - 1}-01-01")
    reaproveita = offline or _fresco(os.path.join(pasta_dados, contexto.FONTES["funding"][1]))
    series["funding"], _ = contexto.obter_funding(pasta_dados, reaproveita, criar_derivativos, desde=inicio)
    return series


def _salvar_estado(caminho, estado):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_name(caminho.name + ".tmp")
    temporario.write_text(json.dumps(estado, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporario, caminho)


def executar(cfg, pasta_base=PASTA, offline=False, abrir=True, forcar=False, criar_corretora=None, baixar=None,
             criar_derivativos=None, abrir_url=None, agora_ms=None):
    pasta_base = Path(pasta_base)
    p = validar(cfg)
    _, pasta_paper = etapa5.validar(cfg)
    arquivo7 = pasta_base / etapa7.ARQUIVO_SAIDA
    if not arquivo7.exists():
        print("Ainda não tenho a cesta da etapa 7 nesta pasta. Vou rodar a etapa 7 primeiro...\n")
        etapa7.executar(cfg, pasta_base, offline=offline, abrir=False, criar_corretora=criar_corretora, baixar=baixar,
                        criar_derivativos=criar_derivativos)
        print()
    e7 = _ler_json(arquivo7)
    e6 = _ler_json(pasta_base / ARQUIVO_ETAPA6)
    salvo = universo.carregar(pasta_base / etapa7.ARQUIVO_UNIVERSO)
    if not e7 or not salvo:
        raise SystemExit("Não consegui ler os resultados da etapa 7. Rode a etapa 7 de novo (opção 7).")
    inicio, pasta_dados = e7["meta"]["data_inicial"], pasta_base / "dados"

    print("=" * 64)
    print(" ROBÔ CRIPTO · ETAPA 8: radar (estatística, não recomendação)")
    print("=" * 64)
    print("1/3  " + ("Lendo os preços já salvos..." if offline else "Atualizando os preços das moedas da etapa 7 "
                     "(dados públicos, sem chave de API)..."))
    velas = atualizar_velas(cfg, salvo, pasta_dados, inicio, offline, criar_corretora)
    if len(velas) < 3:
        raise SystemExit("Faltam os preços das moedas da etapa 7. Rode sem --offline para baixar.")
    series = obter_contexto(pasta_dados, inicio, offline, baixar, criar_derivativos)

    print("2/3  Lendo o que cada estratégia em observação está fazendo...")
    cesta = rotacao.montar_cesta(velas)
    freios = rotacao.freios(cesta, series, cfg.VIX_ALTO, cfg.DOLAR_SUBINDO, cfg.FUNDING_ALTO)
    chance = radar.chances(e6, e7)
    aprendizado = _ler_json(pasta_paper / "aprendizado.json")  # a etapa 9, se já rodou, diz qual é a campeã
    if aprendizado and aprendizado.get("campea") is not None:
        escolhidas = aprendizado["campea"]["estrategias"]
        origem_cesta = f"campeã da etapa 9 desde {data_br(aprendizado['campea']['desde'])}"
    else:
        escolhidas, origem_cesta = e7.get("escolhidas_agora", []), "escolhidas pela etapa 7"
    sinais = radar.sinais_da_cesta(cesta, freios, escolhidas, cfg.CAPITAL_INICIAL, cfg.TAXA,
                                   e7["meta"]["slippage"], chance)
    conta_arquivo = pasta_paper / "conta.json"
    if conta_arquivo.exists():
        sinais += radar.sinais_da_carteira(paper.carregar(str(conta_arquivo)), chance)

    agora_ms = int(agora_ms if agora_ms is not None else time.time() * 1000)
    conf = radar.confiancas(**{"6": e6, "7": e7})
    arquivo_estado = pasta_paper / "radar_estado.json"
    estado = _ler_json(arquivo_estado) or {}
    protecao = _ler_json(pasta_paper / "disjuntores_paper.json")  # a etapa 10, se já rodou
    demo = _ler_json(pasta_paper / "conta_demo.json")  # a etapa 11, se já rodou
    protecao_demo = _ler_json(pasta_paper / "disjuntores_demo.json")
    real = _ler_json(pasta_paper / "conta_real.json")  # a etapa 12, se já operou
    protecao_real = _ler_json(pasta_paper / "disjuntores_real.json")
    status_real = _ler_json(pasta_paper / "real_status.json")
    eventos = list((aprendizado or {}).get("eventos") or []) + list((demo or {}).get("eventos") or [])
    eventos += list((real or {}).get("eventos") or []) + list((status_real or {}).get("eventos") or [])
    for estado_dj, conta_nome in ((protecao, "Conta de mentira"), (protecao_demo, "Conta demo"),
                                  (protecao_real, "Conta de verdade")):
        eventos += [{"ms": h["ms"], "tipo": "disjuntor", "texto": f"{conta_nome}: {h['texto']}"}
                    for h in (estado_dj or {}).get("historico", [])]
    novidades = radar.novidades_de(sorted(eventos, key=lambda x: x["ms"]), estado)
    linhas = []
    if protecao:
        linhas.append("Conta de mentira · " + protecao_frase(protecao))
    if demo and demo.get("rodadas"):
        ultimo = demo["rodadas"][-1]["total"]
        linhas.append(f"Conta demo (OKX): {moeda(ultimo)} {demo.get('cotacao', 'USDC')} "
                      f"({pct(ultimo / demo['capital'] - 1)})" + (f" · {protecao_frase(protecao_demo)}" if protecao_demo else ""))
    if real and real.get("rodadas"):
        ultimo = real["rodadas"][-1]["total"]
        linhas.append(f"Conta de verdade (OKX): {moeda(ultimo)} {real.get('cotacao', 'USDC')} "
                      f"({pct(ultimo / real['capital'] - 1)})" + (f" · {protecao_frase(protecao_real)}" if protecao_real else ""))
    if status_real and not status_real.get("liberado"):
        verdes = sum(1 for x in status_real["travas"] if x["situacao"] == "ok")
        linhas.append(f"Dinheiro de verdade: travado ({verdes} de {len(status_real['travas'])} travas verdes)."
                      + (f" Posições abertas: {', '.join(status_real['posicoes_abertas'])}."
                         if status_real.get("posicoes_abertas") else ""))
    disjuntor = "\n".join(linhas) or None
    texto = radar.mensagem(sinais, conf, agora_ms, int(cesta.dias[-1]), origem_cesta, novidades, disjuntor)
    chaves, problema = telegram.carregar(p["chaves"])
    configurado = bool(chaves and chaves[1])
    if not configurado and chaves:
        problema = "falta o chat_id (rode com --descobrir-chat)"

    print("3/3  Avisos...")
    if offline:
        avisar, motivo = False, "modo offline não manda mensagem"
    else:
        avisar, motivo = radar.precisa_avisar(estado, sinais, agora_ms, p["hora_do_resumo"], novidades)
        if forcar:
            avisar, motivo = True, "pedido na linha de comando"
    if avisar:
        if configurado:
            extra = {"abrir_url": abrir_url} if abrir_url else {}
            enviou, frase = telegram.enviar(chaves[0], chaves[1], texto,
                                            silencioso=em_silencio(agora_ms, p["silencio"]), **extra)
        else:
            enviou, frase = False, f"Telegram não configurado: {problema}"
        radar.registrar(estado, sinais, agora_ms, p["hora_do_resumo"], motivo, enviou, configurado, frase, novidades)
        print(f"  Aviso ({motivo}): {frase}")
    else:
        print(f"  Sem aviso: {motivo}.")
    if not offline:
        estado["ultima_rodada"] = agora_ms
        _salvar_estado(arquivo_estado, estado)

    print("\n" + radar.texto_simples(texto))
    info = {"sinais": sinais, "confiancas": conf, "texto": radar.texto_simples(texto), "agora_ms": agora_ms,
            "telegram_ok": configurado, "problema_telegram": problema, "historico": estado.get("historico", []),
            "moedas": cesta.moedas, "ultimo_dia": int(cesta.dias[-1]), "tem_paper": conta_arquivo.exists(),
            "origem_cesta": origem_cesta,
            "silencio": p["silencio"], "hora_do_resumo": p["hora_do_resumo"]}
    caminho = relatorio.gerar_relatorio(info, pasta_base / ARQUIVO_RELATORIO)
    print(f"\nRelatório: {caminho}")
    if abrir:
        navegador.abrir(caminho)
    return info, caminho


def protecao_frase(estado):
    from robo.disjuntores import frase
    return frase(estado)


def rodada_completa(cfg, pasta_base, abrir, **kw):
    """O paper trading (se a conta existir), o aprendizado (uma vez por fechamento diário), os disjuntores, a conta
    demo (se a chave existir) e o radar."""
    import etapa9  # aqui dentro: as etapas 9 a 11 também usam funções desta etapa
    criar_okx = kw.pop("criar_okx", None)
    criar_okx_real = kw.pop("criar_okx_real", None)

    _, pasta_paper = etapa5.validar(cfg)
    if (pasta_paper / "conta.json").exists():
        try:
            etapa5.executar(cfg, pasta_base, abrir=False, criar_corretora=kw.get("criar_corretora"),
                            baixar=kw.get("baixar"))
        except SystemExit as erro:
            print(f"\nPaper trading nesta rodada: {etapa5._primeira_frase(erro)}.")
        print()
    if etapa9.precisa_rodar(cfg, kw.get("agora_ms")):
        try:
            etapa9.executar(cfg, pasta_base, abrir=False, criar_corretora=kw.get("criar_corretora"),
                            baixar=kw.get("baixar"), criar_derivativos=kw.get("criar_derivativos"),
                            agora_ms=kw.get("agora_ms"))
        except SystemExit as erro:
            print(f"\nAprendizado nesta rodada: {etapa5._primeira_frase(erro)}.")
        print()
    import etapa10
    try:
        estado, _ = etapa10.avaliar_agora(cfg, pasta_base, kw.get("agora_ms"))
        if estado is not None:
            print(protecao_frase(estado) + "\n")
    except SystemExit as erro:
        print(f"Disjuntores nesta rodada: {etapa5._primeira_frase(erro)}.\n")
    import etapa11
    from robo import corretora
    if corretora.carregar_chaves(etapa11.validar(cfg)["chaves"], "okx_demo.json")[0]:
        try:
            etapa11.executar(cfg, pasta_base, abrir=False, criar=criar_okx, criar_corretora=kw.get("criar_corretora"),
                             baixar=kw.get("baixar"), criar_derivativos=kw.get("criar_derivativos"),
                             agora_ms=kw.get("agora_ms"))
        except SystemExit as erro:
            print(f"\nConta demo nesta rodada: {etapa5._primeira_frase(erro)}.")
        except corretora.ErroDaCorretora as erro:
            print(f"\nConta demo nesta rodada: a corretora não respondeu ({erro}).")
        print()
    import etapa12
    if etapa12.validar(cfg)["habilitado"]:  # desligado (o normal), a etapa 12 nem é chamada
        try:
            etapa12.executar(cfg, pasta_base, abrir=False, criar=criar_okx_real, criar_corretora=kw.get("criar_corretora"),
                             baixar=kw.get("baixar"), criar_derivativos=kw.get("criar_derivativos"),
                             agora_ms=kw.get("agora_ms"))
        except SystemExit as erro:
            print(f"\nDinheiro de verdade nesta rodada: {etapa5._primeira_frase(erro)}.")
        except corretora.ErroDaCorretora as erro:
            print(f"\nDinheiro de verdade nesta rodada: a corretora não respondeu ({erro}).")
        print()
    return executar(cfg, pasta_base, abrir=abrir, **kw)


def sempre(cfg, pasta_base=PASTA, abrir=True, relogio=time.time, dormir=time.sleep, maximo=None,
           acordado=etapa5.manter_acordado, **kw):
    """Uma rodada agora e outra a cada hora (5 minutos depois da hora cheia), paper trading e radar juntos."""
    sem_sono = acordado(True)
    if sem_sono:
        print("Enquanto esta janela estiver aberta, o PC não entra em suspensão sozinho "
              "(a tela pode apagar, tudo bem; num notebook, não feche a tampa).")
    aviso = "Deixe esta janela aberta" if sem_sono else "Deixe esta janela aberta e o PC sem dormir"
    feitas = 0
    try:
        while True:
            try:
                rodada_completa(cfg, pasta_base, abrir=abrir and feitas == 0, **kw)
            except SystemExit as erro:
                if feitas == 0:  # na primeira rodada, um problema (config, internet) para tudo, com a explicação
                    raise
                print(f"\nEsta rodada não rodou: {etapa5._primeira_frase(erro)}. Tento de novo na próxima, sozinho.")
            except Exception as erro:
                print(f"\nErro nesta rodada ({type(erro).__name__}: {erro}). Tento de novo na próxima.")
            feitas += 1
            if maximo is not None and feitas >= maximo:
                return feitas
            proxima = etapa5.proxima_rodada(relogio())
            print(f"\nPróxima rodada às {datetime.fromtimestamp(proxima):%H:%M} (horário do PC). {aviso}. "
                  "Para parar, feche a janela ou aperte Ctrl+C.\n")
            while relogio() < proxima:
                dormir(max(1.0, min(30.0, proxima - relogio())))
    finally:
        acordado(False)


def _chaves_ou_sair(cfg):
    p = validar(cfg)
    chaves, problema = telegram.carregar(p["chaves"])
    if not chaves:
        raise SystemExit(f"O Telegram ainda não está configurado: {problema}.\n"
                         "O passo a passo está no LEIA-ME, na parte da etapa 8.")
    return chaves


def testar_telegram(cfg, abrir_url=None):
    token, chat = _chaves_ou_sair(cfg)
    extra = {"abrir_url": abrir_url} if abrir_url else {}
    ok, frase = telegram.enviar(token, chat, MENSAGEM_DE_TESTE, **extra)
    print(("Deu certo: " if ok else "Não deu: ") + frase + ".")
    return ok


def descobrir_chat(cfg, abrir_url=None):
    token, _ = _chaves_ou_sair(cfg)
    extra = {"abrir_url": abrir_url} if abrir_url else {}
    chats = telegram.descobrir_chats(token, **extra)
    if not chats:
        print("Nenhuma conversa ainda. Abra o Telegram, mande um 'oi' para o seu bot e rode de novo.")
        return []
    print('Conversas que falaram com o bot (copie o número para "chat_id" no arquivo da chave):')
    for numero, nome in chats:
        print(f"  {numero}  ({nome})")
    return chats


def main(argv=None):
    parser = argparse.ArgumentParser(description="Etapa 8: radar com aviso no Telegram (sem dinheiro de verdade)")
    parser.add_argument("--sempre", action="store_true", help="uma rodada por hora, junto com o paper trading")
    parser.add_argument("--offline", action="store_true", help="usar só os dados já salvos, sem mandar mensagem")
    parser.add_argument("--nao-abrir", action="store_true", help="não abrir o relatório no navegador")
    parser.add_argument("--forcar", action="store_true", help="mandar o aviso mesmo sem mudança")
    parser.add_argument("--testar-telegram", action="store_true", help="mandar uma mensagem de teste")
    parser.add_argument("--descobrir-chat", action="store_true", help="mostrar o número da sua conversa com o bot")
    args = parser.parse_args(argv)
    import config
    try:
        if args.testar_telegram:
            testar_telegram(config)
        elif args.descobrir_chat:
            descobrir_chat(config)
        elif args.sempre:
            sempre(config, PASTA, abrir=not args.nao_abrir)
        else:
            executar(config, PASTA, offline=args.offline, abrir=not args.nao_abrir, forcar=args.forcar)
    except KeyboardInterrupt:
        print("\nParado.")


if __name__ == "__main__":
    main()
