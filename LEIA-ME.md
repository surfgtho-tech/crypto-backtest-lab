# Robô cripto — laboratório de estratégias, etapa por etapa

**Até a etapa 11, nada aqui usa dinheiro de verdade.** O programa lê preços públicos e simula as compras e vendas: com o passado nas etapas 1 a 4b, 6, 7 e 10, ao vivo numa conta de mentira nas etapas 5, 8 e 9, e na conta demo da OKX (dinheiro de mentira) na etapa 11. A etapa 12 pode operar com dinheiro de verdade, mas vem desligada e só liga com sete travas verdes e teto de valor. As chaves ficam em arquivos que você mesmo cria, fora do projeto, e nunca aparecem na tela.

| Etapa | O que faz | Situação |
|---|---|---|
| 1. `data_download` + backtest | Baixa o histórico e testa uma estratégia vela por vela | ✅ Pronta |
| 2. `mine_strategies` | Testa milhares de combinações de estratégia automaticamente | ✅ Pronta |
| 3. `retest_funnel` | Testa as melhores em dados que elas nunca viram, para descartar sorte | ✅ Pronta |
| 4. `portfolio_run` | Junta as que sobreviverem numa carteira | ✅ Pronta |
| 4b. Filtros | Testa freios de sentimento e macro nessa carteira | ✅ Pronta |
| 5. `deploy_paper` | Roda ao vivo com dinheiro de mentira (paper trading) | ✅ Pronta |
| 6. Base estatística | A vantagem é real? Walk-forward, Sharpe deflacionado, teste de Hansen e Monte Carlo | ✅ Pronta |
| 7. Mais dados e ideias | Top 20 moedas da OKX, dados de derivativos e macro, novos tipos de estratégia | ✅ Pronta |
| 8. Radar | O que as estratégias em observação fazem agora, com a chance de cada uma, avisando no Telegram | ✅ Pronta |
| 9. Aprende sozinho | Refaz a mineração todo mês; a regra nova só entra com prova em dados novos | ✅ Pronta |
| 10. Disjuntores | Limites de perda por dia, semana e mês; tamanho da posição pela volatilidade | ✅ Pronta |
| 11. Conta demo | Ordens de verdade na conta demo da corretora (OKX), ainda com dinheiro de mentira | ✅ Pronta |
| 12. `exec_status` | Opera de verdade, com pouco dinheiro e limites rígidos de perda; travada atrás de sete travas | ✅ Pronta (travada) |

## Como rodar no Windows

1. **Instale o Python** (só uma vez): baixe em <https://www.python.org/downloads/>, abra o instalador e **marque "Add python.exe to PATH"** antes de clicar em *Install Now*.
2. **Extraia o zip** numa pasta, por exemplo `Documentos\robo` (botão direito no zip → *Extrair tudo*).
3. **Dê dois cliques em `rodar_windows.bat`** e digite o número da etapa (**1**, **2**, **3**, **4**, **4b**, **5**, **5s**, **6**, **7**, **8**, **8s**, **8t**, **8c**, **9**, **9v**, **10**, **10p**, **10r**, **11**, **11t**, **12**, **12s** ou **12c**).
   - Na primeira vez ele prepara tudo (1 a 2 minutos) e depois baixa os preços (mais 1 a 3 minutos).
   - No fim, o relatório abre sozinho no navegador. Se ele não aparecer na frente, procure o navegador na barra de tarefas (ou dê dois cliques no arquivo do relatório, dentro da pasta `resultados`).
   - Se aparecer "O Windows protegeu o computador", clique em *Mais informações* → *Executar assim mesmo*. É o aviso padrão para arquivos baixados da internet.

**No Mac ou no Linux:** abra o Terminal dentro da pasta e rode `sh rodar_mac_linux.sh`.

**Sem internet**, usando os dados já baixados: no Prompt de Comando, dentro da pasta, rode `rodar_windows.bat --offline` (no Mac ou no Linux: `sh rodar_mac_linux.sh --offline`).

## Etapa 1: baixar dados e testar uma estratégia

1. **Baixa o histórico de preços** (`data_download`) de BTC, ETH, SOL, BNB e DOGE, em velas de 4 horas, desde 01/01/2023. São dados públicos: não precisa de conta na corretora nem de chave de API.
2. **Testa a estratégia vela por vela** (cruzamento de médias, com stop de 8%), cobrando 0,1% de taxa e 0,05% de slippage em cada ordem, como na vida real. O sinal aparece no fechamento de uma vela e a ordem entra na abertura da seguinte, então o robô nunca "vê o futuro".
3. **Gera um relatório** (`resultados/relatorio_etapa1.html`): resultado, comparação com o buy & hold, quedas, mês a mês, onde ele comprou e vendeu, e cada operação.

Para mudar o teste, abra o `config.py` com o Bloco de Notas (botão direito → *Abrir com* → *Bloco de Notas*). Dá para trocar pares, tamanho das velas, data inicial, capital, taxas e a estratégia (tem exemplos das outras estratégias logo abaixo de `ESTRATEGIA`). Salve e rode de novo: os preços já baixados são reaproveitados.

## Etapa 2: minerar estratégias

1. **Testa 4.720 combinações** de uma vez: 3 tipos de estratégia (cruzamento de médias, rompimento e RSI), cada uma com vários números e stops, em 5 pares e 2 tamanhos de vela (4h e 1d). Leva menos de um minuto.
2. **Usa só o período de treino** (até 30/06/2025). O que vem depois fica **guardado, sem ninguém olhar**, para a etapa 3 conferir se as melhores eram boas de verdade ou só tiveram sorte.
3. **Dá uma nota para cada combinação**: retorno por ano ÷ queda máxima. Nota 1 = rende por ano o tanto que chegou a cair. E compara com a nota de quem só comprou e segurou.
4. **Desconfia dos picos isolados.** A *nota robusta* junta a nota da combinação com a das vizinhas (os mesmos números um pouco para cima ou para baixo). Estratégia boa de verdade costuma ter vizinhas boas; nota alta cercada de notas ruins quase sempre é sorte.
5. **Escolhe as 10 candidatas** para a etapa 3 e gera o relatório (`resultados/relatorio_etapa2.html`).

O que olhar no relatório:

- **Resumo**: quantas combinações lucraram e quantas tiveram nota melhor que o buy & hold, por par e tamanho de vela.
- **Candidatas**: as que vão para a etapa 3 (ficam salvas em `resultados/candidatas_etapa2.json`).
- **Ranking sem filtro**: as maiores notas, com o alerta de **pico isolado**. É aqui que dá para ver a armadilha.
- **Mapas**: cada quadrado é uma combinação de médias. Uma região azul inteira é bom sinal; um quadrado azul sozinho é sorte.

Para mudar o que é testado, edite `BUSCA` no `config.py` (cada lista é um parâmetro; o programa testa todas as misturas). A data que separa o treino do período guardado é `FIM_DO_TREINO`.

## Etapa 3: re-testar no período guardado (o funil)

1. **Pega as 10 candidatas da etapa 2** (se a etapa 2 ainda não rodou nessa pasta, ela roda antes, sozinha) e testa cada uma **só nos dados depois de 30/06/2025**, que nenhuma delas viu. A conta começa zerada na primeira vela desse período.
2. **Compara com o buy & hold** no mesmo período e com **300 robôs aleatórios** por candidata: robôs que fazem o mesmo número de operações, seguram o mesmo tempo e usam o mesmo stop, mas compram em velas sorteadas. Se a candidata não ganha da maioria deles, a "vantagem" pode ser só o mercado.
3. **Passa todas pelo funil**: lucrou no período guardado → nota melhor que a do buy & hold → não caiu mais que 35% → fez pelo menos 8 operações → ganhou de pelo menos 80% dos robôs aleatórios. Os critérios ficam em `FUNIL`, no `config.py`.
4. **Salva as sobreviventes** em `resultados/sobreviventes_etapa3.json` (é o que a etapa 4 vai usar) e gera o relatório `resultados/relatorio_etapa3.html`.

No relatório, a coluna **Nota mantida** mostra quanto da nota do treino sobrou nos dados novos. Estratégia com vantagem de verdade mantém boa parte; sorte costuma derreter. Se nenhuma sobreviver, isso também é um resultado: quer dizer que não vale arriscar dinheiro nelas.

## Etapa 4: montar a carteira

1. **Junta as sobreviventes que são a mesma ideia.** Se os resultados de cada dia de duas sobreviventes sobem e descem juntos (correlação de 0,70 ou mais), elas são a mesma regra com números parecidos. Fica uma só: a que tinha a melhor nota robusta no treino. Se a etapa 3 ainda não rodou nessa pasta, ela roda antes, sozinha.
2. **Testa cada ideia em todas as moedas**, com os mesmos números e sem reajustar nada, no período guardado. Compara com o buy & hold e com os robôs aleatórios, como na etapa 3. Se a ideia só funciona na moeda em que foi escolhida, aumenta a chance de ter sido sorte.
3. **Monta a carteira**: divide o dinheiro igual entre todas as combinações ideia × moeda (as fatias). Cada fatia é uma conta separada, sem rebalancear. Nenhuma moeda entra ou sai olhando o resultado, para a carteira não ser escolhida a dedo.
4. **Compara três contas**: a carteira, tudo na melhor sobrevivente e só segurar as mesmas moedas. Salva a carteira em `resultados/carteira_etapa4.json` (é o que a etapa 5 vai usar) e gera o relatório `resultados/relatorio_etapa4.html`.

Um cuidado que o próprio relatório mostra: a etapa 3 usou o período guardado para escolher as sobreviventes. Para a moeda em que cada uma foi escolhida, esse período já não é surpresa, então o resultado dela ali é otimista. Nas outras moedas, a regra está sendo testada pela primeira vez. A prova de verdade é a etapa 5 (paper trading).

Para mudar o que a etapa 4 faz, edite `CORRELACAO_MESMA_IDEIA` e `PARES_DA_CARTEIRA` no `config.py`.

## Etapa 4b: filtros de sentimento e macro

Testa 4 freios na carteira da etapa 4. Cada um só pode **cancelar** uma compra, nunca criar uma, e a venda continua igual:

1. **Não compra com ganância extrema:** índice de Medo e Ganância acima de 75.
2. **Não compra com medo extremo:** índice abaixo de 25.
3. **Só compra com o bitcoin em alta:** o BTC fechou o dia acima da média de 200 dias.
4. **Só compra com a Nasdaq em alta:** a bolsa americana fechou acima da média de 200 pregões.

O índice vem da alternative.me e a Nasdaq vem do FRED (o banco de dados do Federal Reserve de St. Louis). As duas fontes são grátis e não pedem chave. Os dados ficam guardados na pasta `dados`, então a etapa também roda sem internet. Para o robô não olhar o futuro, o valor de um dia só vale a partir da meia-noite (UTC) do dia seguinte.

Um filtro só passa se fizer três coisas: melhorar a nota da carteira no treino, melhorar no período guardado e ganhar de 80% de 200 **filtros de mentira**. Filtro de mentira é o mesmo filtro deslocado no tempo: bloqueia a mesma quantidade de dias, só que nos dias errados. Se o de verdade não ganha deles, foi sorte de calendário.

Dos que passarem, o de melhor nota no período guardado fica salvo em `resultados/filtros_etapa4b.json` para a etapa 5. Se nenhum passar, a etapa 5 roda sem filtro. Se a etapa 4 ainda não rodou na pasta, ela roda antes, sozinha.

Para mudar os números, edite `GANANCIA_EXTREMA`, `MEDO_EXTREMO`, `MEDIA_DA_TENDENCIA`, `FILTROS_DE_MENTIRA` e `FILTRO_MELHOR_QUE_ACASO` no `config.py`.

## Etapa 5: paper trading (dinheiro de mentira, preços de verdade)

A carteira da etapa 4 (com o filtro da etapa 4b, se algum passou) roda ao vivo: o robô pega os preços de verdade, decide e compra e vende numa conta de mentira de 1.000 USDT. O objetivo não é lucro. É conferir que, ao vivo, o robô faz exatamente o que o backtest diz que ele faria, antes de qualquer corretora entrar na história.

1. **Uma rodada (opção 5):** baixa as velas que fecharam desde a última vez, decide, anota e abre o relatório `resultados/relatorio_etapa5.html`. Na primeira vez, cria a conta de mentira. Se a etapa 4 ainda não rodou na pasta, ela roda antes, sozinha.
2. **Sempre ligado (opção 5s):** uma rodada agora e outra a cada hora, 5 minutos depois da hora cheia (09:05, 10:05...). Deixe a janela aberta. No Windows e no Mac, enquanto ela estiver aberta, o computador não entra em suspensão sozinho (num notebook, não feche a tampa). Se a internet cair, ele pula aquela rodada e tenta de novo na hora seguinte. Para parar, feche a janela ou aperte Ctrl+C.
3. **Ordem ao vivo ou recuperada:** se o robô está ligado quando a vela abre, a ordem usa o preço daquele momento. Se o PC estava desligado, ele recupera a ordem quando voltar, pela abertura da vela, como o backtest. O stop é conferido com a mínima de cada vela.
4. **A conta fica fora da pasta do projeto**, em `C:\Users\<seu usuário>\robo-cripto-paper` (no Mac ou no Linux, `~/robo-cripto-paper`). Assim, baixar uma versão nova do projeto ou apagar a pasta `resultados` não apaga meses de paper trading. Cada rodada também fica anotada no `registro.txt`, na mesma pasta. Para começar do zero: `rodar_windows.bat --recomecar` (a conta antiga fica guardada, com a data no nome).
5. **Ao vivo x backtest:** a cada rodada, o backtest roda de novo nas mesmas velas, desde o primeiro dia da conta, e cada compra e venda é comparada. Tem que dar igual; se der diferente, o relatório mostra onde.

O relatório tem um checklist, **"Pronto para a conta demo da corretora?"**: pelo menos 90 dias rodando, 10 operações fechadas, ao vivo igual ao backtest, 90% das ordens saindo ao vivo (robô ligado na hora) e o preço ao vivo, em média, dentro do slippage que o backtest já conta. Esses critérios dizem se o robô funciona do jeito que foi testado; não dizem que ele dá lucro. Como as sobreviventes compram poucas vezes, isso leva meses. Os horários do relatório são os do relógio do PC.

Para mudar os números, edite `CAPITAL_DO_PAPER`, `PASTA_DO_PAPER`, `PAPER_DIAS_MINIMOS`, `PAPER_OPERACOES_MINIMAS` e `PAPER_AO_VIVO_MINIMO` no `config.py`.

## Etapa 6: base estatística (o robô se audita)

Quem testa milhares de combinações sempre acha uma que parece genial. A etapa 6 mede quanto dessa genialidade a sorte explica sozinha, se o jeito de escolher funciona em dados novos várias vezes seguidas e quanto a carteira pode perder em um ano. Roda em menos de um minuto e não usa internet além dos preços.

1. **Sorte ou vantagem?** As combinações testadas viram "apostas independentes": combinações vizinhas andam juntas e contam quase como uma só. Com esse número, o **Sharpe deflacionado** diz a chance de cada candidata da etapa 2 ser real depois de descontar a sorte de ter escolhido a melhor de tantas. O **teste de Hansen** sorteia 1.000 históricos alternativos, montados com blocos de dias do treino, e vê até onde a melhor combinação chega quando nenhuma tem vantagem. A comparação é com quem fica comprado o mesmo tanto de tempo, sem escolher a hora.
2. **Walk-forward:** o robô escolhe com os 12 meses anteriores, usando as mesmas regras da etapa 2, e opera os 3 meses seguintes, que ele nunca viu. Depois anda 3 meses e repete até hoje. A curva junta só esses trechos de dados novos, com o custo de trocar a carteira, e é comparada com segurar as moedas e com 500 repetições escolhendo no sorteio. É exatamente o que o robô que aprende sozinho vai fazer ao vivo.
3. **Monte Carlo:** 10.000 anos possíveis da carteira da etapa 4, montados com blocos de dias do período guardado. Mostra o resultado e a queda de um ano normal e de um ano ruim. A queda de 1 em cada 20 anos fica salva em `resultados/estatistica_etapa6.json`: é o que os disjuntores vão vigiar.

O relatório `resultados/relatorio_etapa6.html` termina num checklist de **confiança estatística** com 5 itens. Ele é exigente de propósito. Se nada passar, isso também é um resultado: quer dizer que, com os dados de hoje, não dá para separar a vantagem da sorte. O próximo bloco traz mais moedas e mais ideias, que é o que dá ao teste esse poder.

Para mudar os números, edite `WF_TREINO_MESES`, `WF_TESTE_MESES`, `WF_MINIMO_OPERACOES`, `WF_SORTEIOS`, `WF_MELHOR_QUE_SORTEIO`, `BOOTSTRAP_AMOSTRAS`, `BOOTSTRAP_BLOCO_DIAS`, `MONTE_CARLO_CAMINHOS` e `CONFIANCA_MINIMA` no `config.py`.

**Primeira rodada com dados reais (5 moedas, 22/12/2026): 2 de 5.** As 4.720 combinações valeram umas 1.421 apostas independentes, e só a sorte já daria Sharpe de 1,85 à melhor. A melhor regra (SOL 4h, médias 15/50 com filtro 200) fez 1,91: descontando os testes, 54% de chance de ser real; o teste de Hansen deu 0,80. Nos dados novos, o método fez +9,0% contra −15,4% do buy & hold, mas escolher pela nota perdeu de 87% das escolhas no sorteio: o ganho veio de ficar fora na queda, não de escolher bem. O risco passou (em 1 de cada 20 anos, a queda chega a 30%, dentro do limite de 35%). É por isso que a etapa 7 testa menos ideias em mais moedas e mais anos.

## Etapa 7: mais dados e ideias (a cesta de moedas)

A etapa 6 mostrou o que faltava. Aqui o caminho é o contrário: **poucas ideias com base em pesquisa, em mais moedas e mais anos de dados**, com a mesma auditoria.

1. **O universo:** as 20 moedas com mais volume na corretora onde o robô vai operar (a OKX da Europa, com licença MiCA), em pares USDC, sem stablecoins nem moedas "embrulhadas". O histórico vem dos pares em USDT da corretora de pesquisa, que andam junto. Se a OKX não responder, o robô usa o volume da corretora de pesquisa e avisa. As moedas ficam salvas em `resultados/universo_etapa7.json`.
2. **Os dados:** velas diárias desde 2021 e três séries de contexto, cada uma só depois de publicada: o VIX (o medo da bolsa americana, no dia seguinte), o índice do dólar do Fed (10 dias depois, porque sai com atraso) e o funding dos contratos de bitcoin (no mesmo dia).
3. **As ideias:** **força relativa** (todo domingo, as moedas que mais subiram nas últimas semanas; com "tendência", só as que estão acima da própria média de 50 dias) e **explosão** (a moeda que fecha na maior alta de N dias com volume muito acima do normal; sai em alguns dias ou com 10% de queda). Cada uma pode ter um freio de contexto: com o VIX alto, o dólar subindo forte ou o funding eufórico, a força relativa vai para o caixa e a explosão não compra. São 96 combinações, e cada uma conta como um teste.
4. **A auditoria da etapa 6, igualzinha:** sorte ou vantagem no treino (2021 a junho de 2025), cada candidata contra a cesta no período guardado, o walk-forward do robô escolhendo sozinho e o Monte Carlo. O relatório fica em `resultados/relatorio_etapa7.html`.

Escolher as maiores moedas de hoje favorece o passado: quem quebrou no caminho não aparece. Por isso a comparação justa é com a cesta dessas mesmas moedas, que tem o mesmo viés.

Para mudar os números, edite a parte "ETAPA 7" do `config.py` (universo, freios e as ideias em `BUSCA_ETAPA7`).

## Etapa 8: radar com aviso no Telegram

O radar mostra o que cada estratégia em observação está fazendo agora e o que ela faz na próxima abertura, junto com a chance de a vantagem dela ser real. Ele descreve as regras testadas; não é recomendação. Enquanto a auditoria das etapas 6 e 7 não passar em todos os itens, todo sinal sai marcado **"em observação"**.

1. **De onde vêm os sinais:** a campeã da etapa 9 (antes de a etapa 9 rodar, as estratégias que a etapa 7 escolheria hoje), rodada no histórico inteiro até o último fechamento diário (o que têm, o que compram ou vendem na próxima abertura, os stops, a próxima revisão de domingo e se algum freio de contexto está ligado), e as posições e ordens pendentes do paper trading da etapa 5. Se a etapa 7 ainda não rodou na pasta, ela roda antes, sozinha.
2. **O mesmo motor, um dia à frente:** o radar lê a decisão que o próprio motor do backtest tomou no último fechamento, em vez de refazer as contas. Um teste anda pelo histórico conferindo que o que o radar anuncia para amanhã é exatamente o que o backtest faz amanhã.
3. **A chance de cada sinal:** o Sharpe deflacionado da etapa 6 ou 7, quando aquela estratégia foi auditada uma por uma ("não medida" quando não foi), e a nota da auditoria (x de 5) no começo de cada mensagem.
4. **Os avisos:** uma mensagem quando algo muda e um resumo por dia, a partir das 8h. Das 23h às 7h, a mensagem chega sem som. Se o Telegram não responder, o robô tenta de novo na rodada seguinte.
5. **Sempre ligado (opção 8s):** o paper trading, o aprendizado da etapa 9 (uma vez por fechamento diário) e o radar juntos, uma rodada por hora (09:05, 10:05...), numa janela só. Se você deixava a **5s** aberta, troque pela **8s**: ela faz as duas coisas.

O relatório fica em `resultados/relatorio_etapa8.html`: os sinais, a mensagem exata que foi para o Telegram e o histórico de avisos.

### Como ligar o aviso no Telegram (uma vez só, uns 5 minutos)

1. No Telegram do celular, procure **@BotFather** (o oficial tem o selo azul), mande `/newbot`, escolha um nome (ex.: *Robô do William*) e um usuário que termine em `bot` (ex.: `william_robo_cripto_bot`). Ele responde com um **token**, parecido com `123456789:AAE...`. O token é a chave do seu bot: não mande para ninguém nem cole em outro lugar além do arquivo do passo 2.
2. No PC, dentro da sua pasta de usuário (`C:\Users\<seu usuário>`), crie a pasta `robo-cripto-chaves` e, dentro dela, um arquivo `telegram.json` com este conteúdo, colando o seu token:
   ```json
   {"token": "COLE_AQUI_O_TOKEN", "chat_id": ""}
   ```
   No Bloco de Notas: *Salvar como* → *Tipo: Todos os arquivos* → nome `telegram.json` (confira que não ficou `telegram.json.txt`).
3. No Telegram, abra a conversa com o seu bot e mande um "oi".
4. Dê dois cliques em `rodar_windows.bat` e digite **8c**: aparece o número da sua conversa. Cole esse número entre as aspas de `"chat_id"` e salve.
5. Rode de novo e digite **8t**: chega uma mensagem de teste no celular. Pronto.

Essa pasta fica fora do projeto de propósito: baixar uma versão nova não apaga a chave, e ela nunca vai parar no GitHub (o `.gitignore` também barra esse arquivo). O robô nunca mostra o token na tela nem grava em relatório; se a internet der erro, a mensagem sai com `***` no lugar dele. Para mudar o horário do resumo ou do silêncio, edite `RADAR_HORA_DO_RESUMO` e `RADAR_SILENCIO` no `config.py`.

## Etapa 9: aprende sozinho (campeã e desafiantes)

O mercado muda, então a escolha da etapa 7 não deve ficar congelada. Mas trocar todo mês olhando só os dados recentes seria correr atrás de ruído. Na etapa 9, o robô só muda de ideia com prova em dados que ele nunca viu:

1. **Campeã e desafiantes:** a *campeã* é o conjunto de estratégias da cesta que o radar acompanha. A cada 30 dias, o robô refaz a escolha da etapa 7 com os 12 meses mais recentes. Se a escolha mudou, ela vira uma *desafiante* e passa a ser acompanhada a partir do dia seguinte, lado a lado com a campeã.
2. **Julgamentos em marcos fixos:** com 90, 120, 150 e 180 dias de dados novos. Para tomar o lugar da campeã, a desafiante precisa estar na frente no período dela, com o p (do bootstrap da diferença dia a dia) abaixo de 5% dividido pelos 4 julgamentos e pelo número de desafiantes julgadas no mesmo dia, e com a queda máxima dentro do limite da carteira (35%). Olhar várias vezes dá mais chances à sorte; por isso cada olhada vale menos. Assim, uma desafiante sem vantagem passa por sorte em no máximo 1 de cada 20 vezes (os testes conferem isso por simulação). Quem não provar até os 180 dias sai do teste.
3. **Sem olhar o futuro:** cada desafiante é escolhida só com os dias antes do começo dela e julgada só com os dias depois. Um teste troca o passado inteiro de uma desafiante e confere que o veredito não muda.
4. **Histórico e volta:** toda troca de campeã fica anotada, com o motivo. A opção **9v** põe de volta a campeã anterior (usar de novo desfaz a volta). O estado fica junto com a conta de mentira (`C:\Users\<seu usuário>\robo-cripto-paper\aprendizado.json`), então baixar uma versão nova do projeto não apaga nada.
5. **No automático:** a opção **8s** faz o paper trading, esta etapa (uma vez por fechamento diário) e o radar, a cada hora. O radar segue a campeã, e uma desafiante nova, uma troca de campeã ou uma volta chegam no Telegram.

O relatório fica em `resultados/relatorio_etapa9.html`: a campeã com a curva dela em dados novos contra a cesta, cada desafiante com os dias, o resultado, o último p e o próximo julgamento, as que saíram e o histórico. Para mudar os números, edite a parte "ETAPA 9" do `config.py`.

## Etapa 10: disjuntores

A estatística diz o que é provável; os disjuntores decidem o que acontece quando o improvável chega. Como as estratégias da cesta, eles olham o fechamento de cada dia (00:00 UTC) e decidem para o dia seguinte:

1. **Limites de perda por dia, semana e mês** (5%, 10% e 15%, de saída: uma cesta de cripto perde 3% num dia com frequência demais para isso querer dizer alguma coisa): sem compras novas no dia seguinte, ou até o fim da semana ou do mês. Nenhuma estratégia que está fora entra; quem já está comprado segue com os stops e as saídas de sempre, e pode trocar de moeda com o mesmo dinheiro. A pausa vale até o fim, mesmo que a conta se recupere.
2. **A parada:** se a conta cair, desde o topo, mais que a queda de 1 em 20 anos do Monte Carlo (a da etapa 6 para a conta de mentira, a da etapa 7 para a cesta), ou que o limite da carteira, o que vier primeiro, o robô vende tudo e fica parado até você religar (opção **10r**, digitando RELIGAR). Uma queda assim era improvável se a vantagem continuasse a mesma: é sinal de que algo mudou.
3. **O botão de parar:** a opção **10p** cria o arquivo `PARAR.txt` na pasta do paper, e tudo para na hora.
4. **O tamanho pela volatilidade:** cada moeda fica com o tamanho normal vezes a volatilidade alvo (60% ao ano) dividida pela dos últimos 30 dias dela, entre 25% e 100%. Mercado agitado, posições menores.
5. **No histórico:** a opção **10** roda os disjuntores dia a dia no histórico da campeã da cesta, só com o que se sabia em cada dia, contra as mesmas estratégias sem eles e só com as pausas e o tamanho. O relatório (`resultados/relatorio_etapa10.html`) diz quando uma parte não mudou nada (estratégia que fica quase sempre comprada quase não sente as pausas) e quanto custa a parada: ela protege de uma vantagem que acabou, ao preço de ficar de fora se o mercado voltar.
6. **Agora:** a **8s** confere os disjuntores na conta de mentira a cada rodada, e o radar mostra a situação e avisa no Telegram quando muda. A conta de mentira continua espelhando o backtest; quem vai obedecer aos disjuntores é a conta demo (etapa 11).

Para mudar os números, edite a parte "ETAPA 10" do `config.py`.

## Etapa 11: conta demo da OKX

O mesmo robô, agora mandando ordens de verdade para o ambiente de simulação da OKX, com dinheiro de mentira. É aqui que aparece o que o paper trading não mostra: as regras de ordem da corretora, os preços executados, as taxas e os saldos.

1. **As travas:** o robô sempre liga o modo demo da OKX (o cabeçalho `x-simulated-trading: 1`, no endereço da OKX da Europa) e confere antes de cada ordem. Uma chave demo não funciona na conta de verdade, nem o contrário. A chave fica num arquivo que você mesmo cria, na sua pasta de usuário; o robô nunca mostra a chave, e as mensagens de erro saem com `***` no lugar dela.
2. **Da campeã às ordens:** depois de cada fechamento diário, a mesma conta do radar diz o que cada estratégia da campeã quer ter. A conta demo junta as estratégias em partes iguais e põe cada moeda no tamanho pela volatilidade (etapa 10). As ordens só saem depois de um fechamento novo, num stop ou numa parada: vende primeiro, compra depois com o dinheiro que entrou de verdade, e diferenças menores que 2% da conta não viram ordem. Os mínimos e a precisão da corretora são respeitados, e a sobra minúscula depois de vender tudo fica anotada à parte.
3. **Os disjuntores na própria conta demo:** perda do dia, da semana e do mês, a parada e o `PARAR.txt`, medidos nos fechamentos da conta demo. Na pausa, as compras não passam do que foi vendido na mesma rodada; parado, o robô só vende.
4. **Tudo anotado e conferido:** cada ordem executada fica com o preço médio, a taxa e o slippage contra o preço da decisão, e a conta anotada é conferida com os saldos da corretora a cada rodada (se a corretora tiver menos, o robô acredita nela e avisa). Uma ordem recusada é tentada de novo em até 3 rodadas e fica anotada com o motivo que a corretora deu.
5. **A trava da etapa 12 ("Pronto para dinheiro de verdade?"):** pelo menos 60 dias de conta demo, 20 ordens executadas, no máximo 5% recusadas, slippage médio dentro do que o backtest conta, saldos batendo por 30 dias e a conta demo a no máximo 3 pontos do backtest das mesmas estratégias. Isso confere a máquina, não o lucro.
6. **No automático:** com o arquivo da chave criado, a **8s** também roda a conta demo a cada hora, e o radar mostra o valor, os disjuntores e as ordens dela.

O relatório fica em `resultados/relatorio_etapa11.html`. Para mudar os números, edite a parte "ETAPA 11" do `config.py`.

### Como criar a chave demo da OKX (uma vez só)

1. Entre na sua conta em **my.okx.com** (a OKX da Europa) pelo computador.
2. No menu **Trade**, escolha **Demo trading**: o site passa para o modo de simulação.
3. No seu perfil (o ícone no canto de cima), procure a parte de **API do demo trading** e crie uma chave. Marque só as permissões de **ler e negociar** (Read e Trade), nunca a de saque. Escolha uma passphrase e guarde: ela não aparece de novo.
4. Crie o arquivo `C:\Users\<seu usuário>\robo-cripto-chaves\okx_demo.json` (na mesma pasta da chave do Telegram) com:
   ```json
   {"apiKey": "COLE_A_API_KEY", "secret": "COLE_A_SECRET", "password": "A_PASSPHRASE"}
   ```
5. Dê dois cliques em `rodar_windows.bat` e digite **11t**: ele confere a chave, o modo demo e o saldo de USDC da conta demo, sem mandar nenhuma ordem. Depois, a **11** faz a primeira rodada, e a **8s** passa a cuidar da conta demo sozinha.

Os menus da OKX mudam de vez em quando; se não achar, procure "demo trading API" na ajuda da OKX. **Erro 51010**: no site, no modo demo, ajuste o modo da conta para Spot. Se faltar USDC na conta demo, diminua o `DEMO_CAPITAL` no `config.py`.

## Etapa 12: dinheiro de verdade (`exec_status`), travado

O mesmo código da conta demo, numa conta de verdade, atrás de sete travas. Nenhuma ordem sai com dinheiro de verdade enquanto todas não estiverem verdes:

1. `REAL_HABILITADO = True` no `config.py` (vem `False`);
2. a auditoria da cesta (etapa 7) passou nos 5 itens;
3. o checklist do paper trading (etapa 5) passou em tudo;
4. o checklist da conta demo (etapa 11) passou em tudo;
5. a chave de verdade existe (`C:\Users\<seu usuário>\robo-cripto-chaves\okx_real.json`, criada fora do modo demo, só com as permissões de ler e negociar, **nunca** a de saque);
6. você confirmou digitando a frase com o valor do teto (opção **12c**: `EU ENTENDO O RISCO DE PERDER 100 USDC`), e de novo se o teto mudar;
7. os disjuntores da conta de verdade não estão parados e não existe o `PARAR.txt`.

Mesmo ligado, o robô nunca usa mais que `CAPITAL_MAXIMO_REAL` (100 USDC, de saída; o código não aceita mais que 1.000), nenhuma compra passa de `ORDEM_MAXIMA_REAL` (25 USDC; compras maiores saem em partes, nas rodadas seguintes), e os disjuntores valem como na conta demo, agora com o modo demo obrigatoriamente **desligado**. Sair sempre é possível: com o `PARAR.txt` (opção **10p**) ou uma parada dos disjuntores, o robô vende tudo mesmo com outra trava vermelha. Se uma trava ficar vermelha com posições abertas, o robô para de mandar ordens e avisa, na tela, na página de situação e no Telegram.

A opção **12s** mostra as travas sem mandar nada, e a **12** confere as travas e, se todas passarem, faz uma rodada. Com os resultados de hoje (a auditoria da etapa 6 deu 2 de 5), ela fica travada, como deve. Isto é uma ferramenta com travas, não uma recomendação de investimento: a decisão de ligar é sua.

## Onde fica cada coisa

| Arquivo ou pasta | O que é |
|---|---|
| `config.py` | as configurações (o único arquivo que você precisa mexer) |
| `etapa1.py`, `etapa2.py`, `etapa3.py`, `etapa4.py`, `etapa4b.py`, `etapa5.py`, `etapa6.py`, `etapa7.py`, `etapa8.py`, `etapa9.py`, `etapa10.py`, `etapa11.py`, `etapa12.py` | os programas de cada etapa |
| `robo/` | as peças: `dados.py` (download), `estrategias.py`, `backtest.py` (o motor), `mineracao.py`, `funil.py`, `carteira.py`, `contexto.py` (sentimento e Nasdaq), `filtros.py`, `paper.py` (a conta de mentira), `matriz.py`, `estatistica.py` e `walkforward.py` (a etapa 6), `universo.py` e `rotacao.py` (a etapa 7), `radar.py` e `telegram.py` (a etapa 8), `aprendizado.py` (a etapa 9), `disjuntores.py` (a etapa 10), `corretora.py` e `execucao.py` (a etapa 11), e os relatórios |
| `dados/` | os preços baixados, em CSV (abre no Excel) |
| `resultados/` | relatórios, operações de cada par, a tabela com todas as combinações da mineração, as candidatas, as sobreviventes e a carteira |
| `testes/` | testes automáticos que conferem as contas |
| `.venv/` | o ambiente do robô, criado na primeira vez (pode ignorar) |
| `robo-cripto-paper/` (na sua pasta de usuário, fora do projeto) | a conta de mentira da etapa 5, o registro de cada rodada, o que o radar já avisou, o aprendizado da etapa 9, a situação dos disjuntores, a conta demo da etapa 11, a conta de verdade e as travas da etapa 12 e o `PARAR.txt`, quando você para tudo |
| `robo-cripto-chaves/` (na sua pasta de usuário, fora do projeto) | a chave do bot do Telegram e as chaves da OKX (demo e, se um dia você quiser, a de verdade), que você mesmo cria (nunca vão para o GitHub) |

## Como ler os resultados sem se enganar

- **Compare sempre com o buy & hold.** Se a estratégia ganhou menos que "só comprar e segurar", o robô não está ajudando.
- **Olhe a queda máxima, não só o lucro.** Ela mostra quanto a conta chegou a cair no pior momento.
- **Mais operações = mais taxas.** Os relatórios mostram quanto as taxas levaram.
- **Resultado bonito ainda não prova nada.** Quanto mais combinações você testa, mais fácil é achar uma que foi bem no passado por sorte. É por isso que existem a etapa 3 e a etapa 6, que cobra mais prova de quem testou mais.

## Se der erro

- **"Não achei o Python"**: o `rodar_windows.bat` procura o Python pelo atalho `py`, pelo PATH e nas pastas padrão de instalação (`AppData\Local\Programs\Python` e `Arquivos de Programas`). Se mesmo assim não achar, instale (passo 1) marcando *Add python.exe to PATH* e rode de novo.
- **Atualizou ou desinstalou o Python?** Sem problema: o `rodar_windows.bat` percebe e recria o ambiente do robô sozinho.
- **"Nenhuma corretora respondeu"**: confira a internet. O programa tenta Binance, Bybit e OKX, nessa ordem.
- **O robô sempre ligado parou?** Veja se o PC dormiu ou reiniciou (atualização do Windows costuma reiniciar de madrugada). É só abrir de novo com **8s** (ou **5s**): ele recupera as ordens que perdeu, e o checklist mostra se isso está acontecendo demais.
- **A conta demo deu erro?** Rode a **11t**: ela confere a chave, o modo demo e o saldo, sem mandar ordem.
- **O aviso do Telegram não chega?** Rode a **8t**: ela diz o que falta (o arquivo, o token ou o chat_id) ou o que o Telegram respondeu. *chat not found* quer dizer que o chat_id está errado ou que você ainda não mandou o "oi" para o bot; *Unauthorized* quer dizer que o token está errado.
- **"Outra rodada do paper trading está rodando agora"**: tem outra janela do robô rodando a etapa 5. Feche uma delas. Se o PC desligou no meio de uma rodada, esse aviso some sozinho em 30 minutos.
- **Algo estranho depois de mexer em tudo**: apague a pasta `.venv` e rode de novo. Para baixar os preços do zero, apague a pasta `dados`.

## Testes automáticos (opcional)

No Windows, dentro da pasta (Terminal ou Prompt de Comando):

```
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest testes
```

No Mac ou no Linux, troque `.venv\Scripts\python` por `.venv/bin/python`. São 349 testes: as regras do motor (abertura seguinte, taxa, slippage, stop, "não ver o futuro") conferidas com contas feitas à mão; as estratégias; a garantia de que a mineração não usa o período guardado; o funil da etapa 3 (conta começando zerada, robôs aleatórios que nunca se sobrepõem, critérios em ordem); a carteira da etapa 4 (a soma das fatias conferida com contas feitas à mão); os filtros da etapa 4b (nenhum valor usado antes de ser publicado, filtros que só cancelam compras e filtros de mentira que bloqueiam a mesma quantidade de dias); o paper trading da etapa 5 (a conta ao vivo tomando as mesmas decisões do backtest, ordens recuperadas depois do PC desligado e a internet caindo sem desligar o robô); a base estatística da etapa 6 (a matriz batendo com a mineração da etapa 2, o teste de Hansen quase nunca confundindo acaso com vantagem e achando uma vantagem plantada, e o walk-forward sem olhar o futuro, achando só a vantagem plantada); a cesta da etapa 7 (custos e stops conferidos com contas feitas à mão e freios que só valem depois de publicados); o radar da etapa 8 (o que ele anuncia para amanhã batendo com o que o backtest faz amanhã, avisos só quando algo muda e o token nunca aparecendo na tela, no relatório ou no que fica salvo); e o aprendizado da etapa 9 (uma vantagem plantada trocando a campeã só no primeiro julgamento, ruído saindo do teste, o veredito sem olhar o passado da desafiante e a regra inteira deixando passar sorte pura em no máximo cerca de 1 de cada 20 vezes); e os disjuntores da etapa 10 (perdas conferidas com contas feitas à mão, a pausa valendo até o fim, a parada que só sai religando, o `PARAR.txt` vencendo tudo e, no histórico, a compra barrada ficando em caixa até a próxima saída, sem olhar o futuro); e a conta demo da etapa 11, contra uma OKX de mentira (o modo demo obrigatório, a chave nunca aparecendo, nem quando a corretora devolve um erro com ela, vendas antes de compras, mínimos, pausa e parada, a mesma decisão nunca virando ordem duas vezes e os saldos conferidos); e a etapa 12 (travada por padrão, cada uma das sete travas segurando sozinha, o teto valendo mesmo com mais dinheiro na corretora, as compras em partes, o modo demo obrigatoriamente desligado e o `PARAR.txt` vendendo tudo mesmo com uma trava vermelha).

> **Para quando chegar a hora de operar da Irlanda:** as grandes corretoras na União Europeia tiraram os pares à vista em USDT (regra MiCA). Para testar, USDT é ótimo porque tem o histórico mais longo; para operar, a gente vai usar pares em USDC ou EUR.
