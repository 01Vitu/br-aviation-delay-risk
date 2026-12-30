# Pontualidade aérea e risco de atraso no Brasil

[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-306998)](pyproject.toml)
[![Streamlit](https://img.shields.io/badge/Painel-Streamlit-00796F)](app/Home.py)
[![Testes](https://github.com/01Vitu/br-aviation-delay-risk/actions/workflows/tests.yml/badge.svg)](https://github.com/01Vitu/br-aviation-delay-risk/actions/workflows/tests.yml)
[![Código MIT](https://img.shields.io/badge/C%C3%B3digo-MIT-525C67)](LICENSE)

**v1.0.0 · Aviação doméstica regular de passageiros · Janeiro de 2022 a dezembro de 2025**

Entre 18h e 21h, **19,10%** das chegadas atrasaram mais de 15 minutos. Entre 06h e 09h,
a proporção foi **11,12%**. A diferença de **7,98 pontos percentuais** motiva a pergunta
operacional do projeto. Com duas horas de antecedência, em quais voos vale a pena agir?

No teste de 2025, a política com LightGBM calibrado disparou alertas em **5,57%** dos voos
e identificou **17,36%** dos atrasos. Sob as hipóteses de custo adotadas, isso representa
**2,74% de economia simulada** frente à regra histórica por origem e onda. A cobertura
limitada dos atrasos é uma restrição importante para o uso operacional.

[Dashboard](app/Home.py) · [Análise estatística](reports/phase2_executive_summary.md) ·
[Avaliação de 2025](reports/phase4_modeling_report.md) · [Notas da versão](CHANGELOG.md)

## Qual é a base da análise?

| Universo | Voos | Uso |
| --- | ---: | --- |
| Malha doméstica regular | 3.048.793 | Volume nacional e cancelamentos |
| Chegadas com atraso válido | 2.966.464 | Pontualidade, taxas e percentis |
| Cancelados | 80.928 | Indicador separado |
| Origens nos 15 hubs | 2.272.069 | Análise meteorológica com 100% de correspondência horária |
| Voos elegíveis para modelagem | 2.221.850 | Previsão de atraso na chegada |

A ANAC fornece os registros mensais de voos e o cadastro de aeródromos. A Open-Meteo
fornece as séries meteorológicas históricas. O recorte usa tipo de linha N e DI 0.
Cancelamentos entram no volume programado. As taxas de atraso usam chegadas válidas
entre −120 e 1.440 minutos. A chave final não tem duplicatas.

Fontes locais de verificação — [qualidade](reports/data_quality_report.md),
[reconciliação nacional](reports/phase2_reconciliation.json) e
[auditoria da matriz](reports/phase3_feature_audit.md).

## Cinco perguntas para orientar a operação

![Taxas de atraso por horário na malha nacional e por chuva nos 15 hubs](docs/images/atrasos.svg)

| Pergunta | Resultado observado | Interpretação |
| --- | --- | --- |
| O risco aumenta à noite? | 19,10% contra 11,12% na primeira onda. IC 95% da diferença de 7,85 a 8,11 p.p. | O horário sinaliza risco. A comparação não isola o efeito de atrasos anteriores. |
| As companhias diferem? | AZU 13,72%, TAM 14,66%, GLO 16,68%, ACN 21,19% e PTB 26,98%. V de Cramér de 0,058. | O teste global não controla a composição de rotas nem identifica diferenças entre pares. |
| O clima importa? | Nos hubs, 33,79% sob chuva acima de 10 mm contra 14,68% sem chuva. Risco relativo de 2,302 e p ajustado de 9,02 × 10⁻¹¹⁷. | Associação observacional com o clima da hora prevista. O modelo usa uma janela anterior. |
| E nos feriados? | 11,54% em feriados e 13,28% nas vésperas contra 16,54% em dias úteis comuns. | Sazonalidade e composição da malha podem contribuir para a diferença. |
| Quando alertar? | Limiar empírico de 36% escolhido em 2024. Em 2025, precisão de 45,23% e recall de 17,36%. | Cada alerta consome recursos. O limiar depende da relação entre custos e da efetividade esperada. |

Os resultados descritivos usam atraso **acima de 15 minutos**. A inferência aplica
correção de Holm aos testes de horário, companhia, clima e calendário.
Consulte os [contrastes e intervalos](reports/phase2_stats_summary.json).

## Validação temporal e resultado fora da amostra

| Partição | Voos | Decisões permitidas |
| --- | ---: | --- |
| 2022–2023 | 1.079.443 | Escolha dos 15 hubs por decolagens, ajuste e validação interna no último trimestre de 2023 |
| 2024 | 555.798 | Calibração no primeiro semestre, seleção de método e limiar no segundo |
| 2025 | 586.609 | Avaliação após congelar modelos e política |

O modelo usa 65 das 67 variáveis do [contrato](app/data/modeling/feature_schema.json).
Pressão ao nível do mar e código meteorológico ficaram indisponíveis. O histórico recente
usa eventos reais em [T−5h, T−2h). As taxas históricas diárias terminam em D−2.
A programação em ±1h inclui voos posteriormente cancelados. O clima usa a última
hora histórica estritamente anterior ao corte em ambos os aeroportos.
As séries usadas não informam o instante de publicação das medições. O projeto
assume que a programação registrada já era conhecida no corte. Essas aproximações exigem validação
antes de uso em tempo real.

### Atraso acima de 15 minutos nos hubs em 2025

| Modelo | PR-AUC ↑ | ROC-AUC ↑ | Brier ↓ | ECE ↓ | Custo por voo ↓ |
| --- | ---: | ---: | ---: | ---: | ---: |
| Origem e onda | 0,1915 | 0,5934 | 0,12284 | 0,01790 | 0,7254 |
| Regressão logística | 0,3130 | 0,6909 | 0,11453 | 0,01028 | 0,7073 |
| LightGBM bruto | 0,3247 | 0,7018 | 0,11345 | 0,00325 | 0,7056 |
| LightGBM calibrado | 0,3247 | 0,7018 | 0,11358 | 0,00867 | 0,7056 |

O LightGBM calibrado superou a referência de negócio em PR-AUC, Brier e custo.
**Platt piorou Brier e ECE frente ao modelo bruto em 2025.** A escolha feita em 2024
foi mantida para preservar o teste. Para atrasos acima de 60 minutos, a PR-AUC
passou de 0,0320 na referência para 0,1030 no LightGBM calibrado.

O segundo trimestre teve PSI de 0,1751, classificado como moderado.
O atraso médio recente das partidas na origem e a taxa recente de atrasos
da companhia no aeroporto lideraram as contribuições SHAP em uma amostra de
5.000 voos. SHAP explica a pontuação bruta em log-odds. Não demonstra causalidade.

### Hipóteses de custo

Alertar custa 1 unidade. Um atraso custa 5 e uma ação evita, por hipótese,
60% desse custo. Assim, um verdadeiro positivo custa 3, um falso positivo custa 1,
um falso negativo custa 5 e um verdadeiro negativo custa zero. O limiar teórico
é 33,33%. A política histórica por origem e onda não alertou em 2025 e teve o
mesmo custo de nunca alertar. A economia simulada não representa economia financeira
já realizada. [Métricas e política completas](reports/model_metrics.json).

## Usar o painel

![Resumo executivo do painel](docs/images/resumo.png)

[Panorama nacional](docs/images/panorama.png) · [Clima e horários](docs/images/clima.png) ·
[Simulador](docs/images/simulador.png) · [Auditoria e SHAP](docs/images/auditoria.png)

| Tela | O que explorar |
| --- | --- |
| Resumo executivo | Indicadores nacionais, curva horária, cobertura e decisão de alerta |
| Panorama nacional | Série por ano, ranking de companhias e aeroportos, mediana e P90 por rota |
| Efeito cascata e clima | Ondas por ano, diferenças por hub, calendário e faixas meteorológicas |
| Simulador de risco e custo | Cenários observados por origem, onda, clima e congestionamento. A sensibilidade de custo abrange o teste inteiro. |
| Auditoria e SHAP | Modelos, alvos, calibração, segmentos, PSI e explicações individuais |

O simulador consulta grupos de voos históricos. Os percentis descrevem diferenças
entre voos. A grade de custo é exploratória e não substitui o limiar congelado.

### Executar com o pacote exportado

Em PowerShell, na raiz do repositório, use Python 3.11 ou superior.
Com `app/data/bundle_manifest.json` disponível, basta instalar as dependências leves.

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-app.txt
.\.venv\Scripts\python.exe -m streamlit run app/Home.py
```

Para o Streamlit Community Cloud, publique o código de `app/`, o pacote validado
e `.streamlit/config.toml`. Selecione `app/Home.py` como entrada. As dependências do
painel ficam em [app/requirements.txt](app/requirements.txt). O app não carrega
modelos, previsões por voo ou dados brutos.

### Gerar e validar o pacote

Com as Fases 1 a 4 já processadas, use o exportador antes do deploy.

```powershell
python -m pip install -r requirements-app.txt pytest
python -m pytest -v tests/test_phase5_app.py
python -m src.export_app_bundle
python -m pytest -v tests/test_phase5_gate.py
python -m streamlit run app/Home.py
```

O [catálogo](app/catalog.py) define os únicos arquivos aceitos. O exportador verifica
o limite estrito de 25 MB, registra linhas, bytes, SHA-256 e horário UTC e publica
o manifesto por último. Inclua `app/data/` no Git após o gate. O modo local opcional
`AVIATION_LOCAL_AGGREGATES=1` usa os mesmos itens de `data/processed/` e `reports/`
quando o manifesto não existe. Deixe essa variável desativada em produção.

## Validar um clone limpo

Com o ambiente virtual ativado e o pacote de `app/data/` versionado, execute
os testes sintéticos e as verificações do painel sem baixar os voos ou treinar modelos.

```powershell
python -m pip install -r requirements-dev.txt
python -m pip check
python -m pytest -v -m "not phase1_gate and not phase2_gate and not phase3_gate and not phase4_gate"
```

O [workflow de testes](.github/workflows/tests.yml) repete essa validação em
pushes e pull requests. O indicador no topo acompanha o status do workflow.
Para obter capturas das cinco telas, abra **Actions → Testes → Run workflow**.
Após uma execução manual bem-sucedida, baixe o artefato `telas-dashboard`.
O Playwright e o Chromium são instalados apenas nessa etapa de captura.

## Reproduzir desde a ingestão

A reprodução integral requer acesso à ANAC e à Open-Meteo, espaço para os arquivos
locais e as dependências de análise e modelagem. Com o ambiente virtual ativado,
execute cada etapa apenas se a anterior terminar sem erro.

```powershell
python -m pip install -r requirements-dev.txt
python -m pytest -v -m "not phase1_gate and not phase2_gate and not phase3_gate and not phase4_gate and not phase5_gate"
python -m src.ingestion.run_phase1
python -u -m src.analytics.run_phase2
python -u -m src.modeling.run_phase3
python -u -m src.modeling.run_phase4
python -m src.export_app_bundle
python -m pytest -v
```

[SQL analítico](sql/) · [Ingestão](src/ingestion/) · [Modelagem](src/modeling/) ·
[Testes](tests/) · [Histórico e decisões](LOG_PROJETO.md)

## Licença

O código é distribuído sob a [licença MIT](LICENSE), com crédito aos colaboradores
de br-aviation-delay-risk. Os dados de terceiros continuam sujeitos às condições
das respectivas fontes, ANAC e Open-Meteo.
