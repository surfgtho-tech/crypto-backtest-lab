@echo off
setlocal
cd /d "%~dp0"
title Robo cripto

if not exist "etapa1.py" goto :sem_zip

rem ---- acha o Python: atalho py, PATH ou as pastas padrao de instalacao
set "PYEXE="
set "PYARGS="
call :tentar py -3
if not defined PYEXE call :tentar "%LOCALAPPDATA%\Programs\Python\Launcher\py.exe" -3
if not defined PYEXE call :tentar python
if not defined PYEXE for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*") do call :tentar "%%~D\python.exe"
if not defined PYEXE goto :sem_python
echo Usando o Python: "%PYEXE%" %PYARGS%

rem ---- ambiente do robo na pasta .venv; recria se o Python antigo foi desinstalado
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" --version >nul 2>nul || rmdir /s /q ".venv"
)
if not exist ".venv\Scripts\python.exe" (
  echo Criando o ambiente do robo - so na primeira vez...
  "%PYEXE%" %PYARGS% -m venv .venv
  if errorlevel 1 goto :sem_venv
)

echo Conferindo as bibliotecas - na primeira vez demora 1 a 2 minutos...
".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 goto :sem_bibliotecas

echo.
echo  Qual etapa voce quer rodar?
echo    1 - Etapa 1: baixar os precos e testar a estrategia do config.py
echo    2 - Etapa 2: minerar estrategias - testa milhares de combinacoes
echo    3 - Etapa 3: re-testar as candidatas nos dados que elas nunca viram
echo    4 - Etapa 4: montar a carteira com as sobreviventes
echo    4b - Etapa 4b: testar filtros de sentimento e macro na carteira
echo    5 - Etapa 5: paper trading - uma rodada agora, com dinheiro de mentira
echo    5s - Etapa 5 sempre ligada: uma rodada por hora - deixe esta janela aberta
echo    6 - Etapa 6: base estatistica - o robo se audita: sorte ou vantagem
echo    7 - Etapa 7: mais dados e ideias - a cesta das 20 moedas da OKX
echo    8 - Etapa 8: radar - o que as estrategias fazem agora, com aviso no Telegram
echo    8s - Radar sempre ligado: paper trading e radar, uma rodada por hora - deixe esta janela aberta
echo    8t - Testar o Telegram: manda uma mensagem de teste para o seu celular
echo    8c - Descobrir o numero da sua conversa com o bot - o chat_id
echo    9 - Etapa 9: aprende sozinho - campea e desafiantes, com prova em dados novos
echo    9v - Voltar para a campea anterior da etapa 9
echo    10 - Etapa 10: disjuntores - limites de perda e tamanho das compras
echo    10p - PARAR TUDO agora - o robo nao compra mais ate voce religar
echo    10r - Religar depois de uma parada
echo    11 - Etapa 11: conta demo da OKX - uma rodada, com dinheiro de mentira
echo    11t - Testar a chave demo da OKX - sem mandar nenhuma ordem
echo    12 - Etapa 12: dinheiro de verdade - TRAVADO ate todas as travas passarem
echo    12s - Ver as travas da etapa 12 - sem mandar nenhuma ordem
echo    12c - Confirmar o teto da etapa 12, digitando a frase
echo.
set "ETAPA="
set /p "ETAPA=Digite 1, 2, 3, 4, 4b, 5, 5s, 6, 7, 8, 8s, 8t, 8c, 9, 9v, 10, 10p, 10r, 11, 11t, 12, 12s ou 12c e aperte Enter: "
if not defined ETAPA set "ETAPA=1"
if "%ETAPA%"=="1" goto :rodar
if "%ETAPA%"=="2" goto :rodar
if "%ETAPA%"=="3" goto :rodar
if "%ETAPA%"=="4" goto :rodar
if /i "%ETAPA%"=="4b" goto :rodar
if "%ETAPA%"=="5" goto :rodar
if /i "%ETAPA%"=="5s" goto :sempre
if "%ETAPA%"=="6" goto :rodar
if "%ETAPA%"=="7" goto :rodar
if "%ETAPA%"=="8" goto :rodar
if /i "%ETAPA%"=="8s" goto :radar
if /i "%ETAPA%"=="8t" goto :telegram_teste
if /i "%ETAPA%"=="8c" goto :telegram_chat
if "%ETAPA%"=="9" goto :rodar
if /i "%ETAPA%"=="9v" goto :voltar
if "%ETAPA%"=="10" goto :rodar
if /i "%ETAPA%"=="10p" goto :parar
if /i "%ETAPA%"=="10r" goto :religar
if "%ETAPA%"=="11" goto :rodar
if /i "%ETAPA%"=="11t" goto :testar_demo
if "%ETAPA%"=="12" goto :rodar
if /i "%ETAPA%"=="12s" goto :status_real
if /i "%ETAPA%"=="12c" goto :confirmar_real
goto :etapa_invalida

:rodar
".venv\Scripts\python.exe" etapa%ETAPA%.py %*
:fim
echo.
rem apaga teclas apertadas enquanto o robo rodava; sem isso o pause consome a tecla e a janela fecha sozinha
powershell -NoProfile -Command "$Host.UI.RawUI.FlushInputBuffer()" >nul 2>nul
echo  Pronto. Aperte qualquer tecla para fechar esta janela.
pause >nul
exit /b 0

:sempre
title Robo cripto - paper trading ligado
".venv\Scripts\python.exe" etapa5.py --sempre %*
echo.
powershell -NoProfile -Command "$Host.UI.RawUI.FlushInputBuffer()" >nul 2>nul
echo  O robo parou. Aperte qualquer tecla para fechar esta janela.
pause >nul
exit /b 0

:radar
title Robo cripto - radar e paper trading ligados
".venv\Scripts\python.exe" etapa8.py --sempre %*
echo.
powershell -NoProfile -Command "$Host.UI.RawUI.FlushInputBuffer()" >nul 2>nul
echo  O robo parou. Aperte qualquer tecla para fechar esta janela.
pause >nul
exit /b 0

:telegram_teste
".venv\Scripts\python.exe" etapa8.py --testar-telegram
goto :fim

:telegram_chat
".venv\Scripts\python.exe" etapa8.py --descobrir-chat
goto :fim

:voltar
".venv\Scripts\python.exe" etapa9.py --voltar
goto :fim

:parar
".venv\Scripts\python.exe" etapa10.py --parar
goto :fim

:religar
".venv\Scripts\python.exe" etapa10.py --religar
goto :fim

:testar_demo
".venv\Scripts\python.exe" etapa11.py --testar
goto :fim

:status_real
".venv\Scripts\python.exe" etapa12.py --status
goto :fim

:confirmar_real
".venv\Scripts\python.exe" etapa12.py --confirmar
goto :fim

:etapa_invalida
echo.
echo  Essa etapa nao existe. Rode de novo e digite 1, 2, 3, 4, 4b, 5, 5s, 6, 7, 8, 8s, 8t, 8c, 9, 9v, 10, 10p, 10r, 11, 11t, 12, 12s ou 12c.
echo.
pause
exit /b 1

:tentar
rem testa um candidato: precisa existir e ser Python 3.10 ou mais novo
"%~1" %~2 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if not errorlevel 1 (
  set "PYEXE=%~1"
  set "PYARGS=%~2"
)
exit /b 0

:sem_zip
echo.
echo  Este arquivo precisa estar dentro da pasta do robo, junto com o etapa1.py.
echo  Extraia o zip primeiro: botao direito no zip, Extrair tudo.
echo  Depois de dois cliques no rodar_windows.bat da pasta extraida.
echo.
pause
exit /b 1

:sem_python
echo.
echo  Nao achei o Python 3.10 ou mais novo neste computador.
echo   1. Baixe em https://www.python.org/downloads/
echo   2. No instalador, marque "Add python.exe to PATH" antes de clicar em Install Now.
echo   3. Depois, de dois cliques neste arquivo de novo.
echo.
pause
exit /b 1

:sem_venv
echo.
echo  Nao consegui criar o ambiente do robo. Reinstale o Python e tente de novo.
echo.
pause
exit /b 1

:sem_bibliotecas
echo.
echo  Nao consegui instalar as bibliotecas. Confira a internet e tente de novo.
echo.
pause
exit /b 1
