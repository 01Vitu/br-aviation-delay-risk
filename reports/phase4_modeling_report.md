# Risco de atraso nos 15 hubs • avaliação de 2025

## Pergunta 5 — Quando vale a pena alertar?

Para atrasos acima de 15 minutos, o limiar congelado do LightGBM calibrado foi **36.00%**. Em 2025 ele acionou 5.57% dos voos, com precisão de 45.23% e recall de 17.36%. O custo médio foi 0.7056 por voo. A economia simulada foi +2.74% frente à regra de origem e onda e +2.74% frente a nunca alertar. Economia negativa indica aumento de custo.

Cada alerta custa A = 1.00. Um atraso custa D = 5.00 e a efetividade assumida é e = 60%. TN = 0, FP = A, FN = D e TP = A + (1−e)D. Com probabilidades bem calibradas, p* = A/(eD) = 0.3333. A diferença empírica foi +2.67 p.p. Custos e efetividade são hipóteses operacionais. Esta simulação não mede o efeito causal de alertas.

| Política | Limiar | Alertas | Precisão | Recall | F1 | Custo/voo |
|---|---:|---:|---:|---:|---:|---:|
| never_alert | — | 0.00% | 0.00% | 0.00% | 0.000 | 0.7254 |
| always_alert | — | 100.00% | 14.51% | 100.00% | 0.253 | 1.2902 |
| business_baseline | 0.33 | 0.00% | 0.00% | 0.00% | 0.000 | 0.7254 |
| logistic_regression | 0.33 | 6.22% | 43.07% | 18.46% | 0.258 | 0.7073 |
| lightgbm_raw | 0.34 | 5.59% | 45.15% | 17.41% | 0.251 | 0.7056 |
| lightgbm_calibrated | 0.36 | 5.57% | 45.23% | 17.36% | 0.251 | 0.7056 |

## Discriminação e calibração

Contra o baseline, o LightGBM calibrado apresentou diferença de +0.1332 em PR-AUC e -0.0093 em Brier. Com o método escolhido (platt), Brier passou de 0.11345 para 0.11358 e ECE de 0.00325 para 0.00867. Valores menores de Brier e ECE indicam melhora.

| Atraso | Modelo | PR-AUC | ROC-AUC | Brier | Log loss | ECE | Previsto | Observado |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| >15 min | business_baseline | 0.1915 | 0.5934 | 0.12284 | 0.40855 | 0.01790 | 16.30% | 14.51% |
| >15 min | logistic_regression | 0.3130 | 0.6909 | 0.11453 | 0.38194 | 0.01028 | 15.51% | 14.51% |
| >15 min | lightgbm_raw | 0.3247 | 0.7018 | 0.11345 | 0.37775 | 0.00325 | 14.73% | 14.51% |
| >15 min | lightgbm_calibrated | 0.3247 | 0.7018 | 0.11358 | 0.37807 | 0.00867 | 15.34% | 14.51% |
| >60 min | business_baseline | 0.0320 | 0.5712 | 0.02592 | 0.12226 | 0.00088 | 2.58% | 2.67% |
| >60 min | lightgbm_calibrated | 0.1030 | 0.6996 | 0.02503 | 0.11392 | 0.00070 | 2.68% | 2.67% |

## Protocolo temporal

O ajuste até setembro de 2023 e a validação no último trimestre definiram o C da logística, os parâmetros e as iterações do LightGBM. As bases foram reajustadas em 2022–2023. Platt sobre logit e isotônica foram ajustados no primeiro semestre de 2024. No segundo semestre, a escolha entre eles e a identidade usou Brier, com desempate por ECE. Os limiares minimizaram custo entre 0,05 e 0,80 em passos de 0,01.

Para atraso severo venceu platt. As métricas anuais de 2024 são descritivas, pois incluem o semestre usado para calibrar. As métricas de seleção em H2 ficam separadas no JSON. Reajustamos o calibrador vencedor em todo 2024, salvo identidade, sem alterar os limiares. Só então foram abertas as linhas de 2025.

## Principais fatores

Na amostra estratificada de 5000 voos, as maiores médias de |SHAP| foram origin_recent_dep_delay_mean_5h_2h (0.149), origin_airline_recent_dep_delay15_rate_5h_2h (0.145), day_of_year_sin (0.115), prior_route_90d_delay15_rate (0.112), origin_sched_deps_pm1h (0.112).

Entre as 15 primeiras, os indicadores de horário e propagação foram origin_recent_dep_delay_mean_5h_2h, origin_airline_recent_dep_delay15_rate_5h_2h, origin_recent_arr_delay_mean_5h_2h. Indicadores climáticos foram orig_temperature_2m. SHAP explica a pontuação bruta em log-odds. A importância não confirma causalidade.

## Estabilidade trimestral

PSI do score comparado com 2024 sob o calibrador final. Os cortes de quantis são fixos. O JSON inclui também as cinco variáveis numéricas de maior ganho no treino.

| Trimestre | Voos | Observado | Previsto | PR-AUC | Brier | ECE | PSI | Alerta |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| Q1 | 142942 | 14.10% | 14.30% | 0.2799 | 0.1134 | 0.0020 | 0.0436 | Estável |
| Q2 | 145058 | 13.03% | 12.45% | 0.2518 | 0.1075 | 0.0072 | 0.1751 | Moderado |
| Q3 | 149747 | 11.79% | 14.40% | 0.2741 | 0.0975 | 0.0264 | 0.0414 | Estável |
| Q4 | 148862 | 19.08% | 20.11% | 0.4233 | 0.1358 | 0.0121 | 0.0800 | Estável |

A estabilidade é classificada como estável abaixo de 0,10, moderada a partir de 0,10 e crítica a partir de 0,25. O clima histórico anterior a T−2h não tem hora de publicação verificável. Os cenários agregados descrevem voos observados.
