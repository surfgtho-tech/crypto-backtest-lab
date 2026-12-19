"""Abrir o relatório: o caminho certo vai para o navegador, e se ele falhar o usuário sabe qual arquivo abrir."""

import webbrowser

from robo import navegador


def test_abre_o_arquivo_certo(tmp_path, monkeypatch, capsys):
    arquivo = tmp_path / "relatorio.html"
    arquivo.write_text("<!DOCTYPE html>", encoding="utf-8")
    pedidos = []
    monkeypatch.setattr(webbrowser, "open", lambda url: pedidos.append(url) or True)

    assert navegador.abrir(arquivo) is True
    assert pedidos == [arquivo.resolve().as_uri()]
    saida = capsys.readouterr().out
    assert "barra de tarefas" in saida
    assert "Não consegui" not in saida


def test_mostra_o_arquivo_quando_o_navegador_falha(tmp_path, monkeypatch, capsys):
    arquivo = tmp_path / "relatorio.html"
    arquivo.write_text("<!DOCTYPE html>", encoding="utf-8")

    def quebra(url):
        raise OSError("sem navegador")

    monkeypatch.setattr(webbrowser, "open", quebra)
    assert navegador.abrir(arquivo) is False
    assert str(arquivo.resolve()) in capsys.readouterr().out

    monkeypatch.setattr(webbrowser, "open", lambda url: False)
    assert navegador.abrir(arquivo) is False
    assert "Não consegui abrir o navegador sozinho" in capsys.readouterr().out
