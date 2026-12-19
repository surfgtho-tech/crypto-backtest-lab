"""Abre o relatório no navegador e diz onde ele está se não aparecer na frente."""

import webbrowser
from pathlib import Path


def abrir(caminho):
    """Abre o arquivo HTML no navegador padrão. Devolve True se o sistema aceitou abrir."""
    caminho = Path(caminho).resolve()
    print("Abrindo o relatório no navegador...")
    # No Windows, se o navegador já estava aberto, a aba nova costuma ficar atrás desta janela.
    print("(se ele não aparecer na frente, clique no navegador na barra de tarefas)")
    try:
        abriu = webbrowser.open(caminho.as_uri())
    except Exception:
        abriu = False
    if not abriu:
        print(f"Não consegui abrir o navegador sozinho. Abra este arquivo com dois cliques:\n  {caminho}")
    return abriu
