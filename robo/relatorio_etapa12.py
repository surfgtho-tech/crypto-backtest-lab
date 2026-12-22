"""A situação da etapa 12 (dinheiro de verdade) quando ela está travada: as travas e o que falta."""

import html
from datetime import datetime

from .formato import data_hora_pc, moeda
from .relatorio import CSS, _selo

e = html.escape

CSS_EXTRA = """
.checklist { list-style: none; margin: 0; padding: 0; }
.checklist li { display: flex; gap: 10px; align-items: flex-start; padding: 8px 0; border-bottom: 1px solid var(--grade); }
.checklist .detalhe { color: var(--texto-2); font-size: 13px; }
"""


def gerar_status(info, caminho):
    itens, p = info["travas"], info["parametros"]
    ok = sum(1 for x in itens if x["situacao"] == "ok")
    selos = {"ok": _selo("bom", "ok"), "falta": _selo("atencao", "ainda não"), "problema": _selo("ruim", "problema")}
    lista = "".join(f'<li>{selos[x["situacao"]]}<div><div>{e(x["item"])}</div><div class="detalhe">{e(x["detalhe"])}'
                    "</div></div></li>" for x in itens)
    abertas = sorted((info.get("conta") or {}).get("posicoes", {}))
    alerta = ""
    if abertas:
        alerta = (f'<section class="cartao aviso">{_selo("ruim", "Posições abertas")}<p>A conta de verdade tem '
                  f'{e(", ".join(abertas))} e o robô não está mandando ordens. Venda pela OKX ou crie o PARAR.txt '
                  "(opção 10p) para o robô vender tudo.</p></section>")
    titulo = "Liberado: todas as travas verdes" if info["liberado"] else f"Travado: {ok} de {len(itens)} travas verdes"
    pagina = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Dinheiro de verdade · robô cripto</title>
<style>{CSS}{CSS_EXTRA}</style>
</head>
<body>
<header class="topo">
  <div class="conteudo">
    <p class="sobretitulo">Robô cripto · Etapa 12 · dinheiro de verdade</p>
    <h1>{e(titulo)}</h1>
    <p class="subtitulo">Conferido em {e(data_hora_pc(info["agora_ms"]))}. Teto: {e(moeda(p["capital"]))} USDC; no máximo
      {e(moeda(p["ordem_maxima"]))} USDC por compra.</p>
  </div>
</header>
<main class="conteudo">
  {alerta}
  <section class="cartao aviso" aria-label="Aviso">
    {_selo("atencao", "Atenção")}
    <p>Nenhuma ordem sai com dinheiro de verdade enquanto todas as travas não estiverem verdes. Isto não é recomendação
      de investimento: é uma ferramenta com travas, e a decisão de ligar é sua.</p>
  </section>
  <section class="cartao" aria-labelledby="t-travas">
    <h2 id="t-travas">As travas</h2>
    <ul class="checklist">{lista}</ul>
  </section>
</main>
<footer class="conteudo rodape">Gerado em {e(datetime.now().strftime("%d/%m/%Y às %H:%M"))} · horários do seu PC</footer>
</body>
</html>
"""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(pagina, encoding="utf-8")
    return caminho
