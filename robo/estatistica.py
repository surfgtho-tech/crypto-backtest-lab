"""
Estatística que desconta a sorte (etapa 6).

Quem testa milhares de combinações sempre acha uma que parece genial. As ferramentas daqui medem
quanto dessa "genialidade" a sorte explica sozinha:

  * Sharpe: o resultado médio de cada dia dividido pelo quanto ele varia. Quanto maior, mais
    regular o ganho. Aqui ele é calculado por dia; para comparar com o que se lê por aí, multiplique
    pela raiz de 365 (Sharpe ao ano).
  * Sharpe probabilístico (PSR): a chance de o Sharpe verdadeiro passar de uma referência, dado o
    tamanho da amostra e o formato dos retornos (assimetria e caudas gordas).
  * Sharpe deflacionado (DSR, Bailey e López de Prado, 2014): o mesmo, mas a referência é o Sharpe
    que o MELHOR de N testes sem vantagem nenhuma teria só por sorte.
  * Teste de Hansen (SPA, 2005), a versão mais forte do Reality Check de White (2000): sorteia
    milhares de históricos alternativos (bootstrap) para ver se a melhor combinação ganha do
    benchmark mais do que a melhor de N combinações sem vantagem nenhuma ganharia.
  * Monte Carlo: milhares de anos possíveis, montados com pedaços do histórico, para medir quanto
    a conta pode cair.

O bootstrap é o "estacionário" (Politis e Romano, 1994): sorteia blocos de dias seguidos, com tamanho
médio fixo, porque no mercado um dia ruim costuma puxar outro e sortear dias soltos esconderia isso.
"""

import math
from statistics import NormalDist

import numpy as np

EULER = 0.5772156649015329  # constante de Euler-Mascheroni, usada no máximo esperado
_NORMAL = NormalDist()


def _limpos(retornos):
    r = np.asarray(retornos, dtype=float).ravel()
    return r[np.isfinite(r)]


def sharpe(retornos):
    """Sharpe por período (sem anualizar): média ÷ desvio padrão. None se não der para calcular."""
    r = _limpos(retornos)
    if len(r) < 2:
        return None
    desvio = float(r.std(ddof=1))
    if not desvio > 1e-12:
        return None
    return float(r.mean()) / desvio


def ao_ano(sr, periodos=365):
    """Sharpe por dia -> Sharpe ao ano (cripto negocia os 365 dias)."""
    return None if sr is None else sr * math.sqrt(periodos)


def assimetria_e_curtose(retornos):
    """Assimetria (0 na curva normal) e curtose (3 na curva normal; mais que 3 = caudas gordas)."""
    r = _limpos(retornos)
    if len(r) < 3:
        return 0.0, 3.0
    d = r - r.mean()
    var = float((d ** 2).mean())
    if not var > 1e-24:
        return 0.0, 3.0
    return float((d ** 3).mean() / var ** 1.5), float((d ** 4).mean() / var ** 2)


def sharpe_probabilistico(retornos, referencia=0.0):
    """PSR: chance de o Sharpe verdadeiro (por período) ser maior que `referencia`.

    Fórmula de Bailey e López de Prado (2012):
      PSR = Φ( (SR − SR*) · √(T − 1) / √(1 − γ3·SR + (γ4 − 1)/4 · SR²) )
    com T dias, γ3 a assimetria e γ4 a curtose dos retornos.
    """
    r = _limpos(retornos)
    sr = sharpe(r)
    if sr is None:
        return None
    g3, g4 = assimetria_e_curtose(r)
    variancia = 1 - g3 * sr + (g4 - 1) / 4 * sr ** 2
    z = (sr - referencia) * math.sqrt(len(r) - 1) / math.sqrt(max(variancia, 1e-12))
    return _NORMAL.cdf(z)


def maximo_esperado(n, variancia_dos_sharpes):
    """O Sharpe que o melhor de `n` testes sem vantagem nenhuma tem, em média (mesma escala dos Sharpes).

    Aproximação de Bailey e López de Prado (2014), a partir da teoria de valores extremos:
      E[máx] ≈ σ · ((1 − γ)·Φ⁻¹(1 − 1/n) + γ·Φ⁻¹(1 − 1/(n·e)))
    com σ o desvio dos Sharpes entre os testes e γ a constante de Euler-Mascheroni.
    """
    if n is None or n <= 1 or not variancia_dos_sharpes > 0:
        return 0.0
    z1 = _NORMAL.inv_cdf(1 - 1 / n)
    z2 = _NORMAL.inv_cdf(1 - 1 / (n * math.e))
    return math.sqrt(variancia_dos_sharpes) * ((1 - EULER) * z1 + EULER * z2)


def testes_independentes(n, correlacao_media):
    """Quantas apostas independentes `n` testes parecidos valem: ρ + (1 − ρ)·n.

    Combinações vizinhas (média 20/50 e 20/55) sobem e descem juntas: testar as duas é quase testar
    uma só. Com correlação média 0, cada teste conta inteiro; com 1, todos juntos contam como um.
    """
    rho = min(max(float(correlacao_media), 0.0), 1.0)
    return max(1.0, rho + (1 - rho) * float(n))


def correlacao_media(matriz, maximo=300, semente=0):
    """Correlação média entre as colunas (combinações) de uma matriz dias × combinações.

    Com milhares de colunas, usa uma amostra sorteada (sempre a mesma) de no máximo `maximo` delas.
    Colunas paradas (sem nenhuma variação) ficam de fora.
    """
    m = np.asarray(matriz, dtype=float)
    vivas = np.flatnonzero(m.std(axis=0) > 1e-12)
    if len(vivas) < 2:
        return 0.0
    if len(vivas) > maximo:
        vivas = np.sort(np.random.default_rng(semente).choice(vivas, size=maximo, replace=False))
    c = np.corrcoef(m[:, vivas], rowvar=False)
    fora_da_diagonal = c[~np.eye(len(vivas), dtype=bool)]
    return float(np.nanmean(fora_da_diagonal))


def sharpe_deflacionado(retornos, n_testes, variancia_dos_sharpes):
    """DSR: chance de o Sharpe ser real depois de descontar a sorte de ter escolhido o melhor de n testes.

    Devolve (DSR, Sharpe que o melhor teria só por sorte). DSR de 0,95 = 95% de chance de ser real.
    """
    sr0 = maximo_esperado(n_testes, variancia_dos_sharpes)
    return sharpe_probabilistico(retornos, sr0), sr0


def indices_bootstrap(n, comprimento, amostras, bloco_medio, rng):
    """Bootstrap estacionário: `amostras` sequências de `comprimento` posições sorteadas de 0 a n − 1.

    Cada sequência começa num dia sorteado e segue dia após dia; a cada passo, com chance 1/bloco_medio,
    pula para outro dia sorteado. Os blocos têm, em média, `bloco_medio` dias. Ao chegar no fim, volta
    para o começo (assim todo dia tem a mesma chance de entrar).
    """
    if n < 1 or comprimento < 1 or amostras < 1:
        raise ValueError("bootstrap sem dados")
    chance_de_pular = 1.0 / max(float(bloco_medio), 1.0)
    idx = np.empty((amostras, comprimento), dtype=np.int64)
    idx[:, 0] = rng.integers(0, n, size=amostras)
    pula = rng.random((amostras, comprimento)) < chance_de_pular
    destinos = rng.integers(0, n, size=(amostras, comprimento))
    for t in range(1, comprimento):
        seguinte = idx[:, t - 1] + 1
        seguinte[seguinte >= n] = 0
        idx[:, t] = np.where(pula[:, t], destinos[:, t], seguinte)
    return idx


def _contagens(idx, n):
    """Quantas vezes cada dia aparece em cada amostra do bootstrap (amostras × n)."""
    amostras = idx.shape[0]
    deslocado = (idx + np.arange(amostras, dtype=np.int64)[:, None] * n).ravel()
    return np.bincount(deslocado, minlength=amostras * n).reshape(amostras, n)


def teste_spa(excessos, amostras=1000, bloco_medio=10, semente=0, rng=None, colunas_por_vez=1000):
    """Teste de Hansen (SPA): a melhor das combinações ganha do benchmark mais do que a sorte explica?

    excessos: matriz dias × combinações, com o resultado de cada combinação menos o do benchmark no
    mesmo dia. Hipótese "sem vantagem": nenhuma combinação ganha do benchmark em média.

    Estatística: a maior média de excesso, padronizada pelo quanto ela varia (√T · média / ω).
    O bootstrap mostra quanto essa estatística chega só por sorte, com o mesmo número de combinações,
    o mesmo formato dos retornos e a mesma correlação entre elas.

    Devolve um dicionário com:
      p        p-valor do SPA consistente (Hansen): abaixo de 0,05 = a sorte dificilmente explica
      p_white  p-valor do Reality Check de White (mais conservador: conta até as combinações ruins)
      estatistica, melhor (coluna da melhor), sorte (percentis da estatística que a sorte alcança)
    """
    x = np.asarray(excessos, dtype=np.float64)
    if x.ndim != 2 or x.shape[0] < 10 or x.shape[1] < 1:
        raise ValueError("o teste de Hansen precisa de uma matriz dias × combinações com pelo menos 10 dias")
    t, n = x.shape
    rng = rng or np.random.default_rng(semente)
    idx = indices_bootstrap(t, t, amostras, bloco_medio, rng)
    contagem = _contagens(idx, t).astype(np.float32)
    # Hansen: só "zera" (impõe a hipótese sem vantagem) as combinações que não são muito ruins;
    # as muito ruins ficam com a média delas, negativa, e não atrapalham o teste.
    limite = -math.sqrt(2 * math.log(max(math.log(t), 1.0000001)))
    sorte_hansen = np.zeros(amostras)
    sorte_white = np.zeros(amostras)
    melhor_t, melhor, vivas_total = -np.inf, None, 0
    for inicio in range(0, n, colunas_por_vez):  # em pedaços, para caber na memória com muitas combinações
        bloco = x[:, inicio:inicio + colunas_por_vez]
        media = bloco.mean(axis=0)
        medias = (contagem @ bloco.astype(np.float32)).astype(np.float64) / t  # amostras × combinações
        desvios = medias - media
        omega = np.sqrt(t) * np.sqrt((desvios ** 2).mean(axis=0))  # quanto √T · média varia entre as amostras
        vivas = omega > 1e-12
        if not vivas.any():
            continue
        vivas_total += int(vivas.sum())
        media, medias, desvios, omega = media[vivas], medias[:, vivas], desvios[:, vivas], omega[vivas]
        tstat = np.sqrt(t) * media / omega
        k = int(np.argmax(tstat))
        if tstat[k] > melhor_t:
            melhor_t, melhor = float(tstat[k]), inicio + int(np.flatnonzero(vivas)[k])
        centro = np.where(tstat >= limite, media, 0.0)
        sorte_hansen = np.maximum(sorte_hansen, (np.sqrt(t) * (medias - centro) / omega).max(axis=1))
        sorte_white = np.maximum(sorte_white, (np.sqrt(t) * desvios / omega).max(axis=1))
    if not vivas_total:
        return {"p": 1.0, "p_white": 1.0, "estatistica": 0.0, "melhor": None, "combinacoes": 0,
                "sorte": {"p50": 0.0, "p90": 0.0, "p95": 0.0, "p99": 0.0}}
    observada = max(melhor_t, 0.0)
    return {
        "p": float(np.mean(sorte_hansen >= observada)),
        "p_white": float(np.mean(sorte_white >= observada)),
        "estatistica": observada,
        "melhor": melhor,
        "combinacoes": vivas_total,
        "sorte": {f"p{q}": float(np.percentile(sorte_hansen, q)) for q in (50, 90, 95, 99)},
    }


def percentis(valores, quais=(1, 5, 25, 50, 75, 95, 99)):
    v = _limpos(valores)
    return {f"p{q}": float(np.percentile(v, q)) for q in quais}


def monte_carlo(retornos_diarios, dias=365, caminhos=10_000, bloco_medio=10, semente=0, rng=None):
    """Milhares de anos possíveis, montados com blocos de dias do histórico (bootstrap estacionário).

    Devolve os percentis do resultado do ano e da queda máxima dentro do ano, e algumas chances.
    """
    r = _limpos(retornos_diarios)
    if len(r) < 20:
        raise ValueError("o Monte Carlo precisa de pelo menos 20 dias de histórico")
    rng = rng or np.random.default_rng(semente)
    idx = indices_bootstrap(len(r), dias, caminhos, bloco_medio, rng)
    trajetos = np.cumprod(1 + r[idx], axis=1)
    finais = trajetos[:, -1] - 1
    topo = np.maximum(np.maximum.accumulate(trajetos, axis=1), 1.0)  # o topo conta o valor do começo
    quedas = (trajetos / topo - 1).min(axis=1)
    quedas = np.minimum(quedas, 0.0)
    return {
        "dias": int(dias),
        "caminhos": int(caminhos),
        "retorno": percentis(finais),
        "queda": percentis(quedas),
        "chance_de_perder": float(np.mean(finais < 0)),
        "chance_de_cair_20": float(np.mean(quedas <= -0.20)),
        "chance_de_cair_35": float(np.mean(quedas <= -0.35)),
    }
