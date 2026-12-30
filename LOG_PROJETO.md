# Histórico do projeto

## 2026-12-30 — Fase 0 — Concluída (18/18 testes)

- Inicializado o Git local na branch `main`. Criados diretórios, pacotes e marcadores.
- Adotado Python 3.11+ para usar `tomllib` da biblioteca padrão nos testes.
  O pytest é a única dependência direta da fase.
- Registrados calendário, recortes de DA e DS, seleção de origens pelo treino,
  contratos dos alvos, limites de auditoria e corte estrito em T−2h.
- Criado o gate de estrutura e contratos com casos sintéticos de fronteira.
- Verificado pelo Git que os marcadores aparecem para versionamento e que
  exemplos de dados, modelos, figuras e ambiente virtual são ignorados.
- Resultado local de 18/18 informado pelo responsável pelo projeto.

## 2026-12-30 — Fase 1 — Concluída

- Adicionados DuckDB e HTTPX. A CLI organiza coleta, padronização, dimensões,
  clima e auditoria. O manifesto verifica integridade a cada retomada.
- Confirmados tipo N e DI 0. O relatório registra distribuições antes dos filtros,
  perdas em cada etapa, falhas de conversão, uso do mês do arquivo e anos externos.
- A deduplicação global por chave prioriza mais timestamps preenchidos, depois
  o maior mês de origem e a última linha. Partidas previstas nulas podem agrupar
  registros com os demais componentes idênticos. Verificar o impacto no relatório.
- Atrasos ausentes ou de cancelados ficam nulos. Fora de [−120, 1440], o valor
  original permanece, a flag é falsa e somente a versão limpa recebe nulo.
- O Top 15 usa partidas reais sem cancelamento em 2022–2023, com desempate por
  ICAO crescente. As séries locais incluem temperatura, umidade, precipitação,
  pressão de superfície, cobertura de nuvens, velocidade do vento e rajadas.
- O relatório local registra 48/48 arquivos, zero duplicatas finais e
  2.272.069 de 2.272.069 voos dos hubs pareados com clima.

## 2026-12-30 — Fase 2 — Concluída

- **ADR 01 · Calendário.** Aplicar a Lei nº 14.759/2023 no calendário do
  projeto com 20/11 nacional desde 2024. Calcular Páscoa por Meeus/Butcher.
  Manter Carnaval e Corpus Christi separados. Em sobreposições, priorizar
  feriado, Carnaval, Corpus Christi, véspera, pós-feriado e fim de semana,
  nessa ordem, mantendo todas as flags independentes.
- **ADR 02 · Denominadores.** Contar cancelados no volume e na taxa de
  cancelamento. Usar apenas chegadas válidas entre −120 e 1440 minutos para
  taxas de atraso, médias e percentis. Separar extremos de horários ausentes.
- **ADR 03 · Volume.** Exigir 10.000 chegadas válidas por companhia em H2 e
  no ranking e 200 por rota para os quadrantes. Manter a malha inteira nos KPIs.
- **ADR 04 · Identificação.** Os 48 cabeçalhos contêm a sigla e o nome.
  O parser da Fase 1 prefere o nome. Recuperar a sigla na sessão analítica
  pelo mês e número de registro do CSV. Preservar a chave e os arquivos da
  Fase 1. Reconciliar diretamente com o VRA original.
- **ADR 05 · Clima.** Estimar o ponto de orvalho ausente pela fórmula de
  Magnus (17,62 e 243,12 °C). Rotular como risco a diferença de até 2 °C.
- **ADR 06 · Inferência.** Manter as proporções completas. Amostrar por ano
  até 200.000 observações por grupo nos testes contínuos, com semente 42.
  Usar 1.000 réplicas para o IC de medianas, Newcombe para diferenças de
  proporções, ε² = H/(n−1) e Holm conjunto para os 11 testes bilaterais
  ou globais. Comparar véspera e feriado separadamente com dias úteis comuns.
- A reconciliação local registra 3.048.793 voos, 2.966.464 chegadas válidas,
  80.928 cancelamentos e nenhuma divergência entre os cinco agregados e o VRA.

## 2026-12-30 — Fase 3 — Concluída

- **ADR 07 · Eventos recentes.** Usar partidas e chegadas reais com atraso
  válido na malha inteira. A janela [T−5h, T−2h) termina um microssegundo
  antes do corte. O próprio voo fica fora das estatísticas.
- **ADR 08 · Históricos.** Agregar por dia da chegada real e encerrar em D−2.
  A folga protege os voos da madrugada. As janelas de 30 e 90 dias usam
  suavização de peso 30 sobre a taxa global passada de 90 dias.
- **ADR 09 · Malha prevista.** Contar todos os eventos programados em ±1 hora,
  inclusive voos posteriormente cancelados, descontando o próprio voo. A
  programação do VRA é tratada como conhecida no corte, sem histórico de revisões.
- **ADR 10 · Clima.** Por decisão do responsável, usar a última hora observada
  estritamente anterior a T−2h nos dois aeroportos. A publicação em tempo real
  não é verificável. Manter Magnus da Fase 2 e deixar nulos os dois campos sem
  fonte, pressão ao nível do mar e código meteorológico.
- **ADR 11 · Contrato.** Fixar as partições pelo ano civil da partida prevista.
  Separar 67 campos, cinco metadados e dois alvos TINYINT. Reutilizar a
  recuperação de ICAO da Fase 2 preservando os campos operacionais necessários.
- A auditoria local reconciliou 2.221.850 voos, sem duplicatas, sobreposição
  temporal, colunas proibidas, valores não finitos ou divergências com o VRA.

## 2026-12-30 — Fase 4 — Concluída

- **ADR 12 · Isolamento temporal.** Validar as 67 colunas e retirar os dois
  campos indisponíveis declarados pelo contrato. Usar janeiro de 2022 a
  setembro de 2023 para o ajuste interno e outubro a dezembro de 2023 para
  selecionar C por Brier e LightGBM por log loss com parada antecipada.
  Reajustar em todo o treino de 2022–2023. As categorias, medianas, escalas
  e taxas históricas são estimadas apenas no respectivo conjunto de ajuste.
- **ADR 13 · Calibração.** Ajustar Platt e isotônica em 2024 H1. Comparar com
  a probabilidade bruta em H2 por Brier e desempatar por ECE. Escolher os
  limiares em H2. Os resultados anuais de validação são descritivos e usam
  o calibrador de H1. Reajustar o vencedor em todo 2024, salvo identidade,
  sem retocar o limiar. Persistir os dois modelos e o protocolo antes da
  primeira leitura de 2025. O teste final não participa de decisões de ajuste.
- **ADR 14 · Pergunta 5.** Com alerta A = 1, atraso D = 5 e efetividade
  e = 0,60, usar TN = 0, FP = A, FN = D e TP = A + (1−e)D. O limiar de
  Bayes é A/(eD) = 0,3333 para probabilidades calibradas. Minimizar o custo
  observado em H2 de 0,05 a 0,80 em passos de 0,01. Em empate, preferir
  o ponto mais próximo do limiar teórico. A sensibilidade de 2025 é descritiva.
- **ADR 15 · Consumo leve.** Pré-computar em Parquet previsões, métricas,
  curvas, erros por hub e companhia, drift, cenários, grade de custo e SHAP.
  Congelar tercis de congestionamento no treino e quantis do PSI em 2024.
  O PSI do score usa o calibrador final nos dois períodos. Selecionar as cinco
  numéricas por ganho no treino. SHAP explica o LightGBM bruto em log-odds,
  com amostra estratificada por alvo e trimestre e quatro casos à parte.
- O relatório de 2025 registra PR-AUC de 0,3247 contra 0,1915 do baseline,
  Brier de 0,11358 contra 0,12284 e economia simulada de 2,74%. A calibração
  por Platt piorou Brier e ECE em relação ao LightGBM bruto.

## 2026-12-30 — Fase 5 — Implementada, aguardando exportação e gate local

- **ADR 16 · Pacote de publicação.** Catálogo fechado de dimensões, agregados,
  exemplos SHAP e contratos. Validar integridade, contagens e limite de 25 MB,
  incluindo o manifesto. Preservar bytes entre Windows e Linux no Git.
- **ADR 17 · Independência da aplicação.** Usar Streamlit, Plotly e tabelas
  pré-computadas. O modo padrão exige pacote. O modo local explícito permite
  os mesmos agregados sem ampliar o catálogo. Dados por voo ficam fora do
  painel, exceto os quatro exemplos SHAP selecionados pela Fase 4.
- **ADR 18 · Escopo de filtros.** Manter separados os agregados nacionais,
  os recortes dos hubs e os grupos de teste. A grade de sensibilidade abrange
  todo o teste e não contém o limiar exato de 36% da política congelada.
- **Versão v1.0.0.** README, notas e configuração preparados. Revisão estática
  com relatórios locais. Exportação, testes, inspeção visual, tag e publicação
  não foram executados nesta entrega.
- **Gate da Fase 5.** Na execução local, integridade e consistência passaram.
  Os cinco testes de renderização falharam antes de abrir as telas porque
  o AppTest procurou os scripts em `tests/app`. O gate agora usa caminhos
  absolutos para a descoberta e a abertura das telas. Reexecução pendente.
- **ADR 19 · Reprodução pública.** A Fase 0 verifica as exclusões compartilhadas
  sem exigir instruções privadas no clone. O GitHub Actions verifica o índice,
  a suíte sintética e o gate do pacote da Fase 5. Os gates das Fases 1 a 4
  dependem dos artefatos locais. A captura das telas ocorre na execução manual.
- **Preparação da publicação.** Licença MIT aprovada para o código, com crédito
  aos colaboradores. O gráfico do README usa H1_rate e H3_rain de
  `reports/phase2_stats_summary.json`. A inspeção textual dos relatórios não
  encontrou caminhos pessoais nem padrões comuns de credenciais. Testes,
  capturas, remoção do arquivo privado do índice e tag continuam pendentes.
- **Validação local da publicação.** Em 30/12/2026, o ambiente passou em
  `pip check` e nos 93 testes, com 13 avisos. As cinco telas foram capturadas
  em Edge com Playwright. Após ajustar a margem superior, a suíte passou
  novamente. O arquivo de instruções foi removido do índice e o histórico
  anterior ficou em uma branch local separada.
- **Clone público.** A suíte de publicação executada a partir de um novo
  clone do GitHub passou nos 60 testes selecionados, com 13 avisos. Os 33
  testes que usam artefatos das Fases 1 a 4 foram excluídos nesse cenário.
- **Exclusões locais.** As preferências individuais ficam em `.git/info/exclude`
  e valem apenas neste clone. O CI verifica arquivos versionados que correspondem
  às regras compartilhadas do projeto.
