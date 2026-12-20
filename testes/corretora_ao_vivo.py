"""Uma corretora de mentira com relógio que anda e preço de agora (fetch_ticker), para o paper trading."""

from test_dados import CorretoraFalsa


class CorretoraAoVivo(CorretoraFalsa):
    """O preço de agora é a abertura da vela em andamento vezes `fator` (o robô chega uns minutos depois)."""

    def __init__(self, historicos, agora, fator=1.0003, **kw):
        super().__init__(historicos, agora, **kw)
        self.fator = fator
        self.ticker_falha = False

    def fetch_ticker(self, par):
        if self.ticker_falha:
            raise TimeoutError("sem resposta")
        historico = self.historicos.get((par, "4h")) or self.historicos.get(par)
        atual = [v for v in historico if v[0] <= self.agora][-1]
        return {"symbol": par, "last": atual[1] * self.fator}
