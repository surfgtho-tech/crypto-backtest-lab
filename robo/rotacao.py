"""
Estratégias de cesta da etapa 7: olham todas as moedas do universo ao mesmo tempo, em velas diárias.

  * Força relativa (momento entre moedas): todo domingo, no fechamento, escolhe as K moedas que mais
    subiram nos últimos L dias e compra na abertura de segunda, em partes iguais. Com "tendência", só
    fica com as que estão acima da própria média de 50 dias; o resto fica em caixa. Tamanho e momento
    são os efeitos mais estudados em cripto (Liu, Tsyvinski e Wu, Journal of Finance, 2022).
  * Explosão: compra a moeda que fecha na maior alta de N dias com volume X vezes acima do normal (a
    média dos 30 dias anteriores). Vende depois de H dias, ou antes, se cair 10% (stop). No máximo 5
    posições ao mesmo tempo, cada uma com até 1/5 da conta.

As duas podem ter um freio de contexto: com o VIX (o medo da bolsa americana) alto, o dólar subindo
forte ou o funding dos contratos de bitcoin muito alto (alavancagem eufórica), a força relativa vai
para o caixa e a explosão não abre posições novas.

Regras de execução, as mesmas do motor das outras etapas: decide no fechamento do dia, executa na
abertura do dia seguinte, com taxa e slippage em cada compra e venda. O stop é conferido pela mínima
do dia e sai pelo preço do stop, ou pela abertura, se o dia já abriu abaixo dele.
"""

import itertools
import json
from dataclasses import dataclass

import numpy as np
import pandas as pd

DIA = 86_400_000
FAMILIAS = ("forca_relativa", "explosao")
FREIOS = ("nenhum", "vix", "dolar", "funding")
MEDIA_DA_TENDENCIA = 50   # dias
VOLUME_NORMAL = 30        # dias para a média de volume
STOP_EXPLOSAO = 0.10
POSICOES_EXPLOSAO = 5
TOLERANCIA = 0.01         # na força relativa, ajustes menores que 1% da conta não viram ordem


@dataclass
class Cesta:
    dias: np.ndarray     # início de cada dia, em ms (UTC)
    moedas: list         # nome de cada coluna, ex.: "SOL"
    abre: np.ndarray     # dias × moedas; NaN antes da moeda existir e nos dias sem vela
    maxima: np.ndarray
    minima: np.ndarray
    fecha: np.ndarray
    volume: np.ndarray

    def mercado(self):
        """Resultado de cada dia de uma cesta com todas as moedas em partes iguais (sem custos)."""
        anterior = np.vstack([np.full((1, self.fecha.shape[1]), np.nan), self.fecha[:-1]])
        with np.errstate(invalid="ignore", divide="ignore"):
            r = self.fecha / anterior - 1
        validos = np.isfinite(r)
        soma = np.where(validos, r, 0.0).sum(axis=1)
        quantos = validos.sum(axis=1)
        return np.where(quantos > 0, soma / np.maximum(quantos, 1), 0.0)


def montar_cesta(velas_por_moeda):
    """Junta as velas diárias de cada moeda num calendário só.

    O calendário vai do primeiro dia com dados até o último dia que TODAS as moedas já fecharam,
    para nenhum dia comparar uma moeda com dados com outra sem.
    """
    if not velas_por_moeda:
        raise ValueError("sem moedas para montar a cesta")
    inicio = min(int(v["timestamp"].iloc[0]) for v in velas_por_moeda.values()) // DIA * DIA
    fim = min(int(v["timestamp"].iloc[-1]) for v in velas_por_moeda.values()) // DIA * DIA
    dias = np.arange(inicio, fim + DIA, DIA, dtype=np.int64)
    moedas = list(velas_por_moeda)
    campos = {nome: np.full((len(dias), len(moedas)), np.nan) for nome in ("open", "high", "low", "close", "volume")}
    for j, moeda in enumerate(moedas):
        v = velas_por_moeda[moeda]
        ts = v["timestamp"].to_numpy(dtype=np.int64) // DIA * DIA
        dentro = ts <= fim
        linhas = (ts[dentro] - inicio) // DIA
        for nome, matriz in campos.items():
            matriz[linhas, j] = v[nome].to_numpy(dtype=float)[dentro]
    return Cesta(dias, moedas, campos["open"], campos["high"], campos["low"], campos["close"], campos["volume"])


def combinacoes(busca):
    """Todas as combinações da grade da etapa 7, como (família, parâmetros)."""
    for familia, grade in busca.items():
        if familia not in FAMILIAS:
            raise SystemExit(f"No config.py, BUSCA_ETAPA7 tem uma estratégia que não existe: {familia!r}. "
                             f"As que existem: {', '.join(FAMILIAS)}")
        nomes = list(grade)
        for valores in itertools.product(*(grade[nome] for nome in nomes)):
            params = dict(zip(nomes, valores))
            if params.get("contexto", "nenhum") not in FREIOS:
                raise SystemExit(f"No config.py, o freio {params['contexto']!r} não existe. Os que existem: "
                                 f"{', '.join(FREIOS)}")
            yield familia, params


def descrever(familia, p):
    """Nome curto, ex.: 'Força relativa 28 dias · top 3 + tendência · freio VIX'."""
    if familia == "forca_relativa":
        texto = f"Força relativa {p['janela']} dias · top {p['quantas']}" + (" + tendência" if p.get("tendencia") else "")
    else:
        texto = f"Explosão: volume {p['volume']}× e máxima de {p['rompimento']} dias · sai em {p['dias']} dias"
    freio = {"nenhum": "", "vix": " · freio VIX", "dolar": " · freio dólar", "funding": " · freio funding"}
    return texto + freio[p.get("contexto", "nenhum")]


def _historico(fecha):
    """Quantos dias com fechamento cada moeda já tinha em cada dia."""
    return np.cumsum(np.isfinite(fecha), axis=0)


def _deslocado(a, n):
    """O valor de n dias antes (NaN no começo)."""
    saida = np.full_like(a, np.nan)
    if n < len(a):
        saida[n:] = a[:-n] if n else a
    return saida


def _media_movel(a, n, incluir_hoje=True):
    """Média dos últimos n dias (com ou sem o próprio dia); NaN se faltar algum dia."""
    s = pd.DataFrame(a).rolling(n, min_periods=n).mean().to_numpy()
    return s if incluir_hoje else _deslocado(s, 1)


def _maxima_anterior(a, n):
    """A maior alta dos n dias ANTERIORES (sem contar o próprio dia)."""
    return _deslocado(pd.DataFrame(a).rolling(n, min_periods=n).max().to_numpy(), 1)


class _Preparo:
    """Indicadores calculados uma vez por cesta e reaproveitados por todas as combinações."""

    def __init__(self, cesta):
        self.c = cesta
        self.historico = _historico(cesta.fecha)
        self.media50 = _media_movel(cesta.fecha, MEDIA_DA_TENDENCIA)
        self.volume_normal = _media_movel(cesta.volume, VOLUME_NORMAL, incluir_hoje=False)
        self._momento, self._maximas = {}, {}
        self.domingo = ((cesta.dias // DIA + 3) % 7) == 6  # 01/01/1970 foi uma quinta

    def momento(self, janela):
        if janela not in self._momento:
            with np.errstate(invalid="ignore", divide="ignore"):
                self._momento[janela] = self.c.fecha / _deslocado(self.c.fecha, janela) - 1
        return self._momento[janela]

    def maxima_anterior(self, dias):
        if dias not in self._maximas:
            self._maximas[dias] = _maxima_anterior(self.c.fecha, dias)
        return self._maximas[dias]


def _pesos_forca_relativa(prep, t, p):
    """Pesos-alvo decididos no fechamento do dia t (uma lista de (moeda, peso))."""
    momento = prep.momento(p["janela"])[t]
    historico_minimo = max(p["janela"], MEDIA_DA_TENDENCIA) + 1
    ok = np.isfinite(momento) & (prep.historico[t] >= historico_minimo) & (np.nan_to_num(prep.c.volume[t]) > 0)
    candidatas = np.flatnonzero(ok)
    if not len(candidatas):
        return []
    ordem = candidatas[np.argsort(-momento[candidatas], kind="stable")][: p["quantas"]]
    if p.get("tendencia"):
        ordem = [j for j in ordem if prep.c.fecha[t, j] > prep.media50[t, j]]
    return [(int(j), 1.0 / p["quantas"]) for j in ordem]


def _sinais_explosao(prep, t, p):
    """Moedas que dispararam no dia t, da que mais saiu do volume normal para a que menos saiu."""
    c = prep.c
    with np.errstate(invalid="ignore", divide="ignore"):
        razao = c.volume[t] / prep.volume_normal[t]
    rompeu = c.fecha[t] > prep.maxima_anterior(p["rompimento"])[t]
    ok = (np.nan_to_num(razao) > p["volume"]) & rompeu & (prep.historico[t] >= max(p["rompimento"], VOLUME_NORMAL) + 1)
    candidatas = np.flatnonzero(ok)
    return candidatas[np.argsort(-razao[candidatas], kind="stable")].tolist()


def simular(prep, familia, p, freio, capital, taxa, slippage, estado=None):
    """Roda uma combinação no histórico inteiro da cesta.

    freio: um True/False por dia; True quer dizer que o contexto bloqueia a decisão tomada no
    fechamento daquele dia. Devolve (valor no fim de cada dia, parte investida, terminou comprado,
    dias com compra, quantidade de operações). Se `estado` for um dicionário, ele recebe o que a conta
    tem no fim e o que foi decidido no último fechamento para a abertura seguinte (o radar usa isso).
    """
    c = prep.c
    t_dias, n_moedas = c.fecha.shape
    caixa, qtd = float(capital), np.zeros(n_moedas)
    ultimo_preco = np.full(n_moedas, np.nan)
    valores = np.empty(t_dias)
    investido = np.zeros(t_dias)
    comprado = np.zeros(t_dias, dtype=bool)
    dias_com_compra, operacoes = [], 0
    pesos_pendentes, entradas_pendentes = None, []
    posicoes = {}  # explosão: moeda -> (dia em que entrou, preço do stop)

    def vender(j, preco):
        nonlocal caixa
        caixa += qtd[j] * preco * (1 - slippage) * (1 - taxa)
        qtd[j] = 0.0

    def comprar(j, gasto, preco):
        nonlocal caixa
        gasto = min(gasto, caixa)
        if gasto <= 0:
            return False
        caixa -= gasto
        qtd[j] += gasto * (1 - taxa) / (preco * (1 + slippage))
        return True

    for t in range(t_dias):
        abre, minima, fecha = c.abre[t], c.minima[t], c.fecha[t]
        tem_preco = np.isfinite(abre)
        comprou = False

        # 1) na abertura: executa o que foi decidido no fechamento de ontem
        if familia == "forca_relativa" and pesos_pendentes is not None:
            alvo = np.zeros(n_moedas)
            for j, peso in pesos_pendentes:
                alvo[j] = peso
            valor = caixa + float(np.nansum(np.where(tem_preco, qtd * abre, qtd * ultimo_preco)))
            atual = np.where(tem_preco, qtd * abre, 0.0)
            for j in np.flatnonzero((qtd > 0) & tem_preco):
                if alvo[j] == 0 or atual[j] - alvo[j] * valor > TOLERANCIA * valor:
                    if alvo[j] == 0:
                        vender(j, abre[j])
                        operacoes += 1
                    else:  # vende só o excesso
                        excesso = (atual[j] - alvo[j] * valor) / abre[j]
                        caixa += excesso * abre[j] * (1 - slippage) * (1 - taxa)
                        qtd[j] -= excesso
            faltas = {j: alvo[j] * valor - qtd[j] * abre[j] for j in np.flatnonzero((alvo > 0) & tem_preco)}
            faltas = {j: f for j, f in faltas.items() if qtd[j] == 0 or f > TOLERANCIA * valor}
            total = sum(f for f in faltas.values() if f > 0)
            escala = min(1.0, caixa / total) if total > 0 else 0.0
            for j, f in faltas.items():
                if f > 0 and comprar(j, f * escala, abre[j]):
                    comprou = True
            pesos_pendentes = None
        if familia == "explosao":
            # saídas pelo tempo, na abertura
            for j in list(posicoes):
                if tem_preco[j] and t - posicoes[j][0] >= p["dias"]:
                    vender(j, abre[j])
                    del posicoes[j]
                    operacoes += 1
            # entradas, na abertura, enquanto houver vaga e dinheiro
            valor = caixa + float(np.nansum(np.where(tem_preco, qtd * abre, qtd * ultimo_preco)))
            for j in entradas_pendentes:
                if len(posicoes) >= POSICOES_EXPLOSAO or j in posicoes or not tem_preco[j]:
                    continue
                if comprar(j, valor / POSICOES_EXPLOSAO, abre[j]):
                    posicoes[j] = (t, abre[j] * (1 + slippage) * (1 - STOP_EXPLOSAO))
                    comprou = True
            entradas_pendentes = []
            # stops pela mínima do dia (no dia da compra também)
            for j in list(posicoes):
                stop = posicoes[j][1]
                if np.isfinite(minima[j]) and minima[j] <= stop:
                    vender(j, min(abre[j], stop) if np.isfinite(abre[j]) else stop)
                    del posicoes[j]
                    operacoes += 1
        if comprou:
            dias_com_compra.append(t)

        # 2) no fechamento: marca a conta
        ultimo_preco = np.where(np.isfinite(fecha), fecha, ultimo_preco)
        em_moedas = float(np.nansum(qtd * ultimo_preco))
        valores[t] = caixa + em_moedas
        investido[t] = em_moedas / valores[t] if valores[t] > 0 else 0.0
        comprado[t] = bool((qtd > 0).any())

        # 3) decide para amanhã, só com o que se sabe agora (no último dia, fica decidido para o radar)
        if familia == "forca_relativa" and prep.domingo[t]:
            pesos_pendentes = [] if freio[t] else _pesos_forca_relativa(prep, t, p)
        elif familia == "explosao" and not freio[t]:
            entradas_pendentes = [j for j in _sinais_explosao(prep, t, p) if j not in posicoes]
    if estado is not None:
        precos = np.where(np.isfinite(ultimo_preco), ultimo_preco, 0.0)
        estado.update(qtd=qtd.copy(), caixa=caixa, valor=float(valores[-1]), precos=precos,
                      pesos_pendentes=pesos_pendentes if familia == "forca_relativa" else None,
                      entradas_pendentes=list(entradas_pendentes) if familia == "explosao" else [],
                      posicoes={int(j): (int(d), float(s)) for j, (d, s) in posicoes.items()})
    operacoes += int((qtd > 0).sum())  # o que ainda está aberto conta como operação em andamento
    return valores, investido, comprado, np.array(dias_com_compra, dtype=np.int32), operacoes


def freios(cesta, contexto, vix_alto, dolar_subindo, funding_alto, atraso_dolar=10):
    """Um True/False por dia para cada freio, usando só o que já estava publicado.

    contexto: {"vix": tabela, "dolar": tabela, "funding": tabela} (data, valor), ou None se não deu
    para baixar. VIX de um dia só entra a partir do dia seguinte; o índice do dólar do Fed sai com
    atraso de até uma semana, então só entra `atraso_dolar` dias depois. O funding sai a cada 8 horas,
    em tempo real: vale a média do próprio dia.
    """
    dias = pd.to_datetime(cesta.dias, unit="ms", utc=True)
    saida = {"nenhum": np.zeros(len(dias), dtype=bool)}

    def ate(tabela, atraso):
        """O último valor publicado até `atraso` dias antes de cada dia."""
        serie = tabela.set_index("data")["valor"].sort_index()
        return serie.reindex(dias - pd.Timedelta(days=atraso), method="ffill").to_numpy()

    if contexto.get("vix") is not None:
        saida["vix"] = np.nan_to_num(ate(contexto["vix"], 1), nan=0.0) > vix_alto
    if contexto.get("dolar") is not None:
        d = contexto["dolar"].set_index("data")["valor"].sort_index()
        variacao = (d / d.shift(20) - 1).dropna()
        tabela = pd.DataFrame({"data": variacao.index, "valor": variacao.to_numpy()})
        saida["dolar"] = np.nan_to_num(ate(tabela, atraso_dolar), nan=0.0) > dolar_subindo
    if contexto.get("funding") is not None:
        f = contexto["funding"]
        do_dia = f.groupby(f["data"].dt.normalize())["valor"].mean()
        saida["funding"] = np.nan_to_num(do_dia.reindex(dias).to_numpy(), nan=0.0) > funding_alto
    return saida


def matriz_da_cesta(cesta, busca, freios_por_nome, capital, taxa, slippage, avisar=None):
    """Roda todas as combinações e monta a mesma matriz de retornos da etapa 6.

    Combinações com um freio sem dados ficam de fora (não contam como teste). Devolve (matriz,
    nomes dos freios que ficaram de fora).
    """
    from .matriz import Matriz

    prep = _Preparo(cesta)
    lista = list(combinacoes(busca))
    faltando = sorted({p.get("contexto", "nenhum") for _, p in lista} - set(freios_por_nome))
    lista = [(f, p) for f, p in lista if p.get("contexto", "nenhum") in freios_por_nome]
    t_dias, n = len(cesta.dias), len(lista)
    retornos = np.zeros((t_dias, n))
    exposicao = np.zeros((t_dias, n), dtype=np.float32)
    comprado = np.zeros((t_dias, n), dtype=bool)
    entradas, linhas = [], []
    for k, (familia, p) in enumerate(lista):
        valores, investido, fim_comprado, compras, _ = simular(prep, familia, p, freios_por_nome[p.get("contexto", "nenhum")],
                                                              capital, taxa, slippage)
        retornos[:, k] = valores / np.r_[float(capital), valores[:-1]] - 1
        exposicao[:, k] = investido
        comprado[:, k] = fim_comprado
        entradas.append(compras)
        linhas.append({"par": "CESTA", "timeframe": "1d", "familia": familia,
                       "parametros": json.dumps(p, sort_keys=True), "descricao": descrever(familia, p)})
        if avisar:
            avisar(k + 1, n, "cesta", "1d")
    m = Matriz(cesta.dias, retornos, exposicao, comprado, entradas, pd.DataFrame(linhas), {"CESTA": cesta.mercado()})
    return m, faltando
