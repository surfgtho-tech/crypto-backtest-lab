"""
Relatório da etapa 6 (base estatística) em HTML: um arquivo só, abre em qualquer navegador.
"""

import html
import json
from datetime import datetime

import numpy as np

from .formato import data_br, milhar, moeda, num, pct
from .relatorio import CSS, JS, _dados_linhas, _figura, _legenda, _tabela
from .relatorio_etapa4 import _kpi, _selo

e = html.escape

SITUACAO = {"ok": ("bom", "Ok"), "problema": ("ruim", "Não passou")}

GLOSSARIO = [
    ("Sharpe", "O resultado médio de cada dia dividido pelo quanto ele varia, ao ano. Mede a regularidade do ganho: "
               "1 é bom, 2 é muito bom e acima de 3 costuma ser sorte ou erro."),
    ("Apostas independentes", "Combinações vizinhas (média 20/50 e 20/55) sobem e descem juntas, então testar as duas "
                              "é quase testar uma só. A conta ρ + (1 − ρ)·N, com ρ a correlação média, diz quantas "
                              "apostas diferentes os testes valem."),
    ("Sharpe que a sorte alcança", "Mesmo sem vantagem nenhuma, o melhor de muitos testes sai com Sharpe alto. Esta é a "
                                   "média que o melhor alcança só por sorte (Bailey e López de Prado, 2014)."),
    ("Chance de ser real", "Sem descontar: a chance de o Sharpe verdadeiro passar de zero, pelo tamanho da amostra e pelo "
                           "formato dos retornos (Sharpe probabilístico). Descontando os testes: a mesma chance, mas "
                           "exigindo passar do Sharpe que a sorte alcança (Sharpe deflacionado)."),
    ("Teste de Hansen", "Sorteia milhares de históricos alternativos com blocos de dias do treino (bootstrap) e vê até "
                        "onde a melhor de todas as combinações chega quando nenhuma tem vantagem. p = 0,05 quer dizer "
                        "que a sorte chega lá 1 vez em 20. A comparação é com quem fica comprado o mesmo tanto de "
                        "tempo, sem escolher hora."),
    ("Walk-forward", "O processo inteiro repetido sem olhar o futuro: escolhe com os meses anteriores, opera os meses "
                     "seguintes, anda e repete. A curva junta só os trechos de dados novos."),
    ("Escolher no sorteio", "O mesmo walk-forward, mas sorteando as combinações entre as que tinham operações "
                            "suficientes. Se escolher pela nota não ganha do sorteio, a nota não está ajudando."),
    ("Monte Carlo", "Milhares de anos possíveis, montados com blocos de dias do histórico. Mostra o que é normal "
                    "e o que é raro: a queda de 1 em cada 20 anos é a que os disjuntores vão vigiar."),
    ("Por que tão exigente", "Quanto mais combinações o robô testa, mais fácil achar uma que foi bem no passado por sorte. "
                             "Estes testes cobram uma prova maior de quem testou mais: é o que separa estatística de "
                             "acaso."),
]

# colunas de texto ficam à esquerda; números, à direita
COLUNAS_DE_TEXTO = {"t6-dsr": [2, 3, 4, 8], "t6-jan": [3, 6]}

CSS_EXTRA = """
.obs b { font-weight: 600; }
.cabeca-par .selo { align-self: center; }
.faixa-bloco { margin: 18px 0 6px; }
.faixa-bloco h3 { margin: 0 0 2px; font-size: 15px; }
.faixa { margin: 8px 0 4px; padding: 22px 7px 24px; }
.faixa-trilho { position: relative; height: 14px; background: var(--zero); border-radius: 7px; }
.faixa-rotulo { position: absolute; font-size: 12px; line-height: 16px; color: var(--texto-2); white-space: nowrap; }
.faixa-rotulo.acima { bottom: 19px; color: var(--texto); font-weight: 600; }
.faixa-rotulo.abaixo { top: 20px; }
.faixa-larga, .faixa-estreita { position: absolute; top: 0; bottom: 0; border-radius: 7px; background: var(--serie-neutra); }
.faixa-larga { opacity: 0.35; }
.faixa-estreita { opacity: 0.7; }
.faixa-traco { position: absolute; top: -5px; bottom: -5px; width: 2px; margin-left: -1px; background: var(--texto); }
.faixa-marca { position: absolute; top: 50%; width: 12px; height: 12px; margin: -6px 0 0 -6px; transform: rotate(45deg);
  background: var(--serie-1); border: 2px solid var(--superficie); box-sizing: content-box; }
.faixa-rotulos { display: none; flex-wrap: wrap; justify-content: space-between; gap: 2px 12px; margin-top: 8px;
  font-size: 12px; color: var(--texto-2); }
@media (max-width: 560px) {
  .faixa { padding: 6px 7px 2px; }
  .faixa-rotulo { display: none; }
  .faixa-rotulos { display: flex; }
}
.chave-marca { display: inline-block; width: 9px; height: 9px; margin-right: 6px; transform: rotate(45deg);
  background: var(--serie-1); vertical-align: middle; }
.chave-faixa { display: inline-block; width: 16px; height: 9px; margin-right: 6px; border-radius: 4px;
  background: var(--serie-neutra); opacity: 0.6; vertical-align: middle; }
.chave-traco { display: inline-block; width: 2px; height: 12px; margin: 0 7px; background: var(--texto); vertical-align: middle; }
.conclusao { font-size: 15px; }
/* nomes de estratégia longos quebram a linha em vez de alargar a tabela */
table.t6-dsr td:nth-child(3), table.t6-jan td:nth-child(3) { white-space: normal; min-width: 170px; }
""" + "".join(f"table.{classe} th:nth-child({n}), table.{classe} td:nth-child({n}) {{ text-align: left; }}\n"
              for classe, colunas in COLUNAS_DE_TEXTO.items() for n in colunas)


def _faixa(aria, larga, estreita=None, traco=None, marca=None, rotulos=()):
    """Faixa horizontal: `larga` e `estreita` são (de, até); `traco` é uma linha fina; `marca`, um losango.

    rotulos: (valor, texto, "acima" ou "abaixo"), escritos no lugar do valor. No celular, viram uma linha
    só, em ordem, porque não cabem lado a lado.
    """
    valores = [larga[0], larga[1]] + [v for v in (traco, marca) if v is not None] + [v for v, _, _ in rotulos]
    if estreita:
        valores += list(estreita)
    menor, maior = min(valores), max(valores)
    folga = (maior - menor) * 0.06 or 0.01
    menor, maior = menor - folga, maior + folga

    def onde(v):
        return (v - menor) / (maior - menor) * 100

    def trecho(classe, de, ate):
        return f'<span class="{classe}" style="left:{onde(de):.2f}%;width:{max(onde(ate) - onde(de), 0.5):.2f}%"></span>'

    partes = [trecho("faixa-larga", *larga)]
    if estreita:
        partes.append(trecho("faixa-estreita", *estreita))
    if traco is not None:
        partes.append(f'<span class="faixa-traco" style="left:{onde(traco):.2f}%"></span>')
    if marca is not None:
        partes.append(f'<span class="faixa-marca" style="left:{onde(marca):.2f}%"></span>')
    for valor, texto, lugar in rotulos:
        x = onde(valor)
        desloca = "0" if x < 15 else ("-100%" if x > 85 else "-50%")
        partes.append(f'<span class="faixa-rotulo {lugar}" style="left:{x:.2f}%;transform:translateX({desloca})">'
                      f"{e(texto)}</span>")
    em_ordem = "".join(f"<span>{e(texto)}</span>" for _, texto, _ in sorted(rotulos, key=lambda r: r[0]))
    return (f'<div class="faixa" role="img" aria-label="{e(aria)}"><div class="faixa-trilho">{"".join(partes)}</div>'
            f'<div class="faixa-rotulos" aria-hidden="true">{em_ordem}</div></div>')


def _chaves(itens):
    """Legenda das faixas: itens (tipo, texto), com tipo "marca", "faixa" ou "traco"."""
    return ('<div class="legenda">' + "".join(f'<span><span class="chave-{tipo}" aria-hidden="true"></span>{e(texto)}</span>'
                                               for tipo, texto in itens) + "</div>")


def _secao_resumo(info):
    sv, wf, mc = info["sv"], info["wf"], info["mc"]
    kpis = "".join([
        _kpi("Combinações testadas", milhar(sv["testadas"]), f"{milhar(sv['validas'])} com operações suficientes"),
        _kpi("Apostas independentes", milhar(sv["independentes"]), f"correlação média {num(sv['correlacao'], 2)}"),
        _kpi("Sharpe que a sorte alcança", num(sv["sharpe_da_sorte_ano"], 2), "o melhor de tantos testes, sem vantagem"),
        _kpi("Teste de Hansen", f"p = {num(sv['spa']['p'], 2)}", "precisa ficar abaixo de 0,05 para a sorte não explicar"),
        _kpi("Walk-forward", pct(wf["metodo"]["retorno"]), f"buy & hold das moedas: {pct(wf['buy_hold']['retorno'])}"),
        _kpi("Queda de 1 em 20 anos", pct(mc["queda"]["p5"], 0), "nos anos simulados pelo Monte Carlo"),
    ])
    itens = "".join(f'<li>{_selo(*SITUACAO[situacao])}<span><b>{e(rotulo)}:</b> {e(texto)}</span></li>'
                    for rotulo, situacao, texto in info["checklist"])
    ok = sum(1 for _, s, _ in info["checklist"] if s == "ok")
    return f"""
<section class="cartao" id="resumo" aria-labelledby="t-resumo">
  <h2 id="t-resumo">Resumo</h2>
  <div class="kpis">{kpis}</div>
  <h3 class="titulo-tabela">Confiança estatística: {ok} de {len(info["checklist"])}</h3>
  <ul class="obs">{itens}</ul>
  <p class="conclusao">{e(info["conclusao"])}</p>
  <p class="nota">Estes testes medem se a vantagem é real e quanto dá para perder. Não prometem lucro, e nada aqui é
    recomendação de investimento.</p>
</section>"""


def _secao_sorte(info):
    sv = info["sv"]
    spa, sorte = sv["spa"], sv["spa"]["sorte"]
    inicio, fim = sv["periodo"]
    faixa = _faixa(f"A sorte sozinha chega a {num(sorte['p50'], 2)} na metade das vezes e a {num(sorte['p95'], 2)} em "
                   f"1 de cada 20; a melhor combinação chegou a {num(spa['estatistica'], 2)}.",
                   (sorte["p50"], sorte["p99"]), (sorte["p50"], sorte["p95"]), traco=sorte["p95"],
                   marca=spa["estatistica"],
                   rotulos=[(sorte["p50"], f"metade das vezes: {num(sorte['p50'], 2)}", "abaixo"),
                            (sorte["p95"], f"1 em 20: {num(sorte['p95'], 2)}", "abaixo"),
                            (spa["estatistica"], f"a melhor: {num(spa['estatistica'], 2)}", "acima")])
    chaves = _chaves([("faixa", "até onde a sorte chega sozinha, da metade das vezes a 1 em 100"),
                      ("traco", "1 em 20: o limite do teste"), ("marca", "a melhor combinação de verdade")])
    linhas = []
    for c in sv["candidatas"]:
        passou = c["dsr"] is not None and c["dsr"] >= info["parametros"]["confianca"]
        sim, nao = info.get("rotulos_sobrevivente", ("Etapa 3", "sobreviveu", "reprovada"))[1:]
        linhas.append([c["par"], c["timeframe"], c["descricao"], sim if c["sobrevivente"] else nao,
                       num(c["sharpe_ano"], 2), pct(c["psr"], 0, sinal=False), pct(c["dsr"], 0, sinal=False),
                       "parece real" if passou else "pode ser sorte"])
    coluna = info.get("rotulos_sobrevivente", ("Etapa 3",))[0]
    tabela = (_tabela(["Par", "Vela", "Estratégia", coluna, "Sharpe ao ano", "Chance sem descontar",
                       "Chance descontando os testes", "Veredito"], linhas, "t6-dsr")
              if linhas else '<p class="nota">Nenhuma candidata da etapa 2 está na grade atual do config.py.</p>')
    return f"""
<section class="cartao" id="sorte" aria-labelledby="t-sorte">
  <h2 id="t-sorte">1. Sorte ou vantagem?</h2>
  <p>{e(info.get('origem', 'A etapa 2'))} testou <b>{milhar(sv['testadas'])} combinações</b> no treino ({e(data_br(inicio))} a {e(data_br(fim))}).
    Delas, {milhar(sv['validas'])} fizeram operações suficientes. Como as vizinhas andam juntas (correlação média de
    {e(num(sv['correlacao'], 2))}), elas valem umas <b>{e(milhar(sv['independentes']))} apostas independentes</b>. Com
    tantas apostas, a melhor sairia com Sharpe de <b>{e(num(sv['sharpe_da_sorte_ano'], 2))} ao ano</b> mesmo sem vantagem
    nenhuma.</p>
  <div class="faixa-bloco">
    <h3>Teste de Hansen: p = {e(num(spa['p'], 2))}</h3>
    <p class="nota">Em {milhar(spa['combinacoes'])} combinações, comparadas com quem fica comprado o mesmo tanto de tempo sem
      escolher hora. A melhor foi {e(spa['melhor'] or '—')}. Reality Check de White, mais conservador: p =
      {e(num(spa['p_white'], 2))}.</p>
    {faixa}
    {chaves}
  </div>
  <h3 class="titulo-tabela">{e(info.get('nome_candidatas', 'As candidatas da etapa 2'))}, descontando os testes</h3>
  <p class="nota">Sharpe no treino. Para parecer real, a chance descontando os testes precisa chegar a
    {e(pct(info['parametros']['confianca'], 0, sinal=False))}.</p>
  {tabela}
</section>"""


def _secao_walk(info, dados):
    wf, p = info["wf"], info["parametros"]
    met, bh, sorteio = wf["metodo"], wf["buy_hold"], wf["sorteio"]
    tempos = wf["dias"]
    curva, curva_bh = np.asarray(wf["curva"]) * 1000, np.asarray(wf["curva_bh"]) * 1000
    nome_bh = info.get("nome_bh", "Buy & hold das moedas")
    dados["WF"] = {"wf": _dados_linhas(tempos, [(nome_bh, "--serie-neutra", curva_bh, False),
                                                ("Escolher pela nota (o método)", "--serie-1", curva, False)], "moeda")}
    leg = _legenda([("--serie-1", "Escolher pela nota (o método)", "linha"),
                    ("--serie-neutra", nome_bh, "linha")])
    linhas = [[data_br(int(t)), moeda(a), moeda(b)] for t, a, b in zip(tempos, curva, curva_bh)]
    if len(linhas) > 60:
        linhas = linhas[:: max(1, len(linhas) // 60)] + [linhas[-1]]
    tabela = _tabela(["Dia", "Escolher pela nota (USDT)", "Buy & hold (USDT)"], linhas)
    figura = _figura("linhas", "WF", "Quanto 1.000 USDT virariam, só com dados novos",
                     f"Cada trecho de {p['teste_meses']} meses foi operado com o que o robô escolheu olhando os "
                     f"{p['treino_meses']} meses anteriores, com taxa, slippage e o custo de trocar a carteira.",
                     leg, tabela, "Ver como tabela", parte="wf")
    faixa = _faixa(f"Escolhendo no sorteio, metade termina acima de {pct(sorteio['p50'], 0)}; escolhendo pela nota, "
                   f"{pct(met['retorno'], 0)}.", (sorteio["p5"], sorteio["p95"]), (sorteio["p25"], sorteio["p75"]),
                   marca=met["retorno"],
                   rotulos=[(sorteio["p5"], f"1 em 20 piores: {pct(sorteio['p5'], 0)}", "abaixo"),
                            (sorteio["p50"], f"metade: {pct(sorteio['p50'], 0)}", "abaixo"),
                            (sorteio["p95"], f"1 em 20 melhores: {pct(sorteio['p95'], 0)}", "abaixo"),
                            (met["retorno"], f"escolher pela nota: {pct(met['retorno'], 0)}", "acima")])
    chaves = _chaves([("faixa", f"{sorteio['quantos']} escolhas no sorteio; a parte mais forte é a metade do meio"),
                      ("marca", "escolher pela nota (o método)")])
    janelas = []
    for j in wf["janelas"]:
        janelas.append([f"{data_br(j['teste'][0])} a {data_br(j['teste'][1] - 86_400_000)}", str(j["escolhidas"]),
                        j["melhor"] or "nenhuma passou (dinheiro parado)", pct(j["retorno"]), pct(j["retorno_bh"]),
                        "ganhou" if j["ganhou"] else "perdeu"])
    return f"""
<section class="cartao" id="dados-novos" aria-labelledby="t-dados-novos">
  <h2 id="t-dados-novos">2. O método funciona em dados novos?</h2>
  <p>De {e(data_br(met['inicio']))} a {e(data_br(met['fim']))}, em {len(wf['janelas'])} janelas: escolhendo pela nota,
    <b>{e(pct(met['retorno']))}</b> (queda máxima {e(pct(met['queda_maxima'], 0))}); segurando as moedas,
    <b>{e(pct(bh['retorno']))}</b> (queda máxima {e(pct(bh['queda_maxima'], 0))}). Ganhou do buy & hold em
    {wf['janelas_que_ganharam']} das {len(wf['janelas'])} janelas. Chance de o método ter Sharpe positivo de verdade:
    {e(pct(wf['psr'], 0, sinal=False))}.</p>
  {figura}
  <div class="faixa-bloco">
    <h3>Escolher pela nota ganhou de {e(pct(wf['melhor_que_sorteio'], 0, sinal=False))} das escolhas no sorteio</h3>
    <p class="nota">O mesmo processo, com as mesmas regras e custos, sorteando as combinações entre as que tinham
      operações suficientes em cada janela.</p>
    {faixa}
    {chaves}
  </div>
  <h3 class="titulo-tabela">Janela por janela</h3>
  {_tabela(["Teste", "Escolhidas", "A melhor escolhida", "Método", "Buy & hold", "Resultado"], janelas, "t6-jan")}
</section>"""


def _secao_risco(info):
    mc, limite = info["mc"], info["limite_queda"]
    r, q = mc["retorno"], mc["queda"]
    faixa_r = _faixa(f"Resultado do ano: metade termina acima de {pct(r['p50'], 0)}; 1 em 20 abaixo de {pct(r['p5'], 0)}.",
                     (r["p5"], r["p95"]), (r["p25"], r["p75"]), traco=0.0,
                     rotulos=[(r["p5"], f"1 em 20 piores: {pct(r['p5'], 0)}", "abaixo"),
                              (r["p50"], f"metade: {pct(r['p50'], 0)}", "abaixo"),
                              (r["p95"], f"1 em 20 melhores: {pct(r['p95'], 0)}", "abaixo"),
                              (0.0, "zero", "acima")])
    faixa_q = _faixa(f"Queda dentro do ano: metade cai até {pct(q['p50'], 0)}; 1 em 20 cai mais de {pct(q['p5'], 0)}.",
                     (q["p5"], q["p95"]), (q["p25"], q["p75"]), traco=-limite,
                     rotulos=[(q["p5"], f"1 em 20 piores: {pct(q['p5'], 0)}", "abaixo"),
                              (q["p50"], f"metade: {pct(q['p50'], 0)}", "abaixo"),
                              (q["p95"], f"1 em 20 melhores: {pct(q['p95'], 0)}", "abaixo"),
                              (-limite, f"limite: {pct(-limite, 0)}", "acima")])
    linhas = [["Resultado do ano"] + [pct(r[k], 0) for k in ("p5", "p25", "p50", "p75", "p95")],
              ["Queda dentro do ano"] + [pct(q[k], 0) for k in ("p5", "p25", "p50", "p75", "p95")]]
    filtro = info.get("filtro")
    aviso_filtro = (f" O filtro da etapa 4b ({filtro['nome'].lower()}) não entra nesta conta: ele só pode cancelar "
                    "compras." if filtro else "")
    return f"""
<section class="cartao" id="risco" aria-labelledby="t-risco">
  <h2 id="t-risco">3. Quanto dá para perder em um ano?</h2>
  <p>{milhar(mc['caminhos'])} anos possíveis {e(info['fonte_mc'])}, montados com blocos de dias do histórico. Chance de
    terminar o ano no prejuízo: <b>{e(pct(mc['chance_de_perder'], 0, sinal=False))}</b>. Chance de, em algum momento, cair
    20% ou mais: <b>{e(pct(mc['chance_de_cair_20'], 0, sinal=False))}</b>; 35% ou mais:
    <b>{e(pct(mc['chance_de_cair_35'], 0, sinal=False))}</b>.{e(aviso_filtro)}</p>
  <div class="faixa-bloco">
    <h3>Resultado do ano</h3>
    {faixa_r}
  </div>
  <div class="faixa-bloco">
    <h3>Queda máxima dentro do ano</h3>
    {faixa_q}
  </div>
  {_chaves([("faixa", "anos simulados; a parte mais forte é a metade do meio"),
            ("traco", f"zero no resultado; o limite de {pct(-limite, 0)} na queda")])}
  {_tabela(["Medida", "1 em 20 piores", "1 em 4 piores", "Metade", "1 em 4 melhores", "1 em 20 melhores"], linhas)}
  <p class="nota"><b>Para os disjuntores (bloco 5):</b> se a conta cair mais que {e(pct(q['p5'], 0))}, aconteceu algo que
    só aparece em 1 de cada 20 anos simulados; em 1 de cada 100, a queda passa de {e(pct(q['p1'], 0))}. Esses números
    ficam salvos em {e(info['arquivo'])}.</p>
</section>"""


def gerar_relatorio(info, caminho):
    sv, wf, p, meta = info["sv"], info["wf"], info["parametros"], info["meta"]
    dados = {"_meta": {"intradiario": False}}
    corpo = (_secao_resumo(info) + info.get("secao_extra", "") + _secao_sorte(info) + _secao_walk(info, dados)
             + _secao_risco(info))
    ok = sum(1 for _, s, _ in info["checklist"] if s == "ok")
    titulo = f"{info.get('titulo_base', 'Base estatística')}: confiança {ok} de {len(info['checklist'])}"
    subtitulo = info.get("subtitulo") or (
        f"O robô se audita: {milhar(sv['testadas'])} combinações testadas, walk-forward em "
        f"{len(wf['janelas'])} janelas e {milhar(info['mc']['caminhos'])} anos simulados.")
    config = "".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in [
        ("Corretora", meta["corretora"]),
        (info.get("nome_treino", "Treino da etapa 2"), f"{data_br(sv['periodo'][0])} a {data_br(sv['periodo'][1])}"),
        ("Walk-forward", f"escolhe com {p['treino_meses']} meses, opera {p['teste_meses']}"),
        ("Bootstrap", f"{milhar(p['amostras'])} sorteios, blocos de {num(p['bloco'], 0)} dias"),
        ("Confiança exigida", pct(p["confianca"], 0, sinal=False)),
    ])
    glossario = "".join(f"<div><dt>{e(a)}</dt><dd>{e(b)}</dd></div>" for a, b in GLOSSARIO)
    json_dados = json.dumps(dados, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    nav = ('<a href="#resumo">Resumo</a>' + info.get("nav_extra", "") + '<a href="#sorte">Sorte ou vantagem</a>'
           '<a href="#dados-novos">Dados novos</a><a href="#risco">Risco</a><a href="#glossario">Como ler</a>')
    pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titulo)}</title>
<style>{CSS}{CSS_EXTRA}</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">{e(info.get('sobretitulo', 'Robô cripto · Etapa 6 · base estatística'))}</p>
    <h1>{e(titulo)}</h1>
    <p class="subtitulo">{e(subtitulo)}</p>
    <dl class="config">{config}</dl>
  </div>
</header>
<nav class="pares" aria-label="Seções"><div class="conteudo">{nav}</div></nav>
<main class="conteudo">
  <section class="cartao aviso" aria-label="Aviso">
    {_selo("atencao", "Atenção")}
    <p>Nada aqui usa dinheiro de verdade nem chave de API: só preços públicos e contas com o passado. Estes testes são
      exigentes de propósito, porque quem testa muita coisa acha padrões que são só sorte. Isto não é recomendação de
      investimento.</p>
  </section>
  {corpo}
  <section class="cartao" id="glossario" aria-labelledby="t-glossario">
    <h2 id="t-glossario">Como ler este relatório</h2>
    <dl class="glossario">{glossario}</dl>
  </section>
</main>
<footer class="conteudo rodape">Gerado em {e(datetime.now().strftime("%d/%m/%Y às %H:%M"))} · datas em UTC ·
  dados públicos da {e(meta["corretora"])} · resultado passado não garante resultado futuro</footer>
<script type="application/json" id="dados-graficos">{json_dados}</script>
<script>{JS}</script>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho
