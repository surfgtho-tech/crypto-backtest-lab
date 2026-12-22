"""Números e datas no jeito brasileiro: 1.234,56 · +12,3% · 31/12/2025."""

from datetime import datetime, timezone

MENOS = "\u2212"  # sinal de menos tipográfico (−)


def num(x, casas=2, sinal=False, menos=MENOS):
    """1234.5 -> '1.234,50'. Com sinal=True, positivos ganham '+'."""
    if x is None or x != x:  # None ou NaN
        return "—"
    texto = f"{abs(x):,.{casas}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    zero = texto.strip("0,.") == ""
    if x < 0 and not zero:
        return menos + texto
    if sinal and x > 0 and not zero:
        return "+" + texto
    return texto


def moeda(x, casas=2, sinal=False, menos=MENOS):
    """Valor em dinheiro: 1234.5 -> '1.234,50' (a moeda é escrita fora, ex.: 'USDT')."""
    return num(x, casas, sinal, menos)


def pct(x, casas=1, sinal=True, menos=MENOS):
    """0.123 -> '+12,3%'."""
    if x is None or x != x:
        return "—"
    return num(x * 100, casas, sinal, menos) + "%"


def casas_preco(x):
    """Quantas casas decimais mostrar num preço (BTC tem poucas, DOGE tem muitas)."""
    a = abs(x or 0)
    if a >= 1000:
        return 0
    if a >= 100:
        return 1
    if a >= 10:
        return 2
    if a >= 1:
        return 3
    if a >= 0.1:
        return 4
    return 6


def preco(x, menos=MENOS):
    return num(x, casas_preco(x), menos=menos)


def preco_exato(x):
    """Preço de ordem, como na corretora: pelo menos 2 casas (182,40), mais nas moedas baratas (0,3215)."""
    return num(x, max(2, casas_preco(x)))


def quantidade(x, digitos=6):
    """Quantidades e taxas pequenas, com vírgula e sem notação científica: 0,0000007 · 1,23457."""
    if x is None or x != x:
        return "—"
    texto = f"{x:.{digitos}g}"
    if "e" in texto:
        texto = f"{x:.12f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def data_br(ts_ms):
    return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%d/%m/%Y")


def data_hora_br(ts_ms):
    return datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc).strftime("%d/%m/%Y %H:%M")


def milhar(n):
    """1234 -> '1.234'."""
    return f"{int(n):,}".replace(",", ".")


def data_pc(ts_ms):
    """Data no relógio do PC. A etapa 5 roda ao vivo, então mostra a mesma hora que o relógio do PC."""
    return datetime.fromtimestamp(ts_ms / 1000).strftime("%d/%m/%Y")


def data_hora_pc(ts_ms):
    return datetime.fromtimestamp(ts_ms / 1000).strftime("%d/%m/%Y %H:%M")


def duracao(horas):
    if horas is None:
        return "—"
    if horas < 48:
        return f"{num(horas, 0)} h"
    return f"{num(horas / 24, 1)} dias"
