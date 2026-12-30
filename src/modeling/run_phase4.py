"""CLI e relatório da avaliação temporal de risco de atraso."""

import argparse
import json

from src import config as cfg
from .cost_policy import BASE, CAL, RAW, T15, T60, run_cost


def report(results):
    frozen = results["protocol"]
    matrix, policy = frozen["matrix"], results["cost_policy"]
    rows = [r for r in results["comparison"] if r["split"] == "test_2025"]
    primary = {r["model_name"]: r for r in rows if r["target"] == T15}
    baseline, raw, calibrated = primary[BASE], primary[RAW], primary[CAL]
    chosen = policy[CAL]
    winner = frozen["calibration"][T15]["winner"]
    lines = [
        "# Risco de atraso nos 15 hubs • avaliação de 2025", "",
        "## Pergunta 5 — Quando vale a pena alertar?", "",
        f"Para atrasos acima de 15 minutos, o limiar congelado do LightGBM calibrado foi "
        f"**{chosen['threshold']:.2%}**. Em 2025 ele acionou {chosen['alert_rate']:.2%} dos voos, "
        f"com precisão de {chosen['precision']:.2%} e recall de {chosen['recall']:.2%}. "
        f"O custo médio foi {chosen['avg_cost_per_flight']:.4f} por voo. "
        f"A economia simulada foi {chosen['savings_vs_baseline_pct']:+.2f}% frente à regra de origem "
        f"e onda e {chosen['savings_vs_never_alert_pct']:+.2f}% frente a nunca alertar. "
        "Economia negativa indica aumento de custo.", "",
        f"Cada alerta custa A = {matrix['alert_cost']:.2f}. Um atraso custa D = "
        f"{matrix['missed_delay_cost']:.2f} e a efetividade assumida é e = "
        f"{matrix['mitigation_effectiveness']:.0%}. TN = 0, FP = A, FN = D e TP = A + (1−e)D. "
        f"Com probabilidades bem calibradas, p* = A/(eD) = {matrix['bayes_threshold']:.4f}. "
        f"A diferença empírica foi {100*(chosen['threshold']-matrix['bayes_threshold']):+.2f} p.p. "
        "Custos e efetividade são hipóteses operacionais. Esta simulação não mede o efeito causal de alertas.",
        "", "| Política | Limiar | Alertas | Precisão | Recall | F1 | Custo/voo |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for name, r in policy.items():
        cutoff = "—" if r["threshold"] is None else f"{r['threshold']:.2f}"
        lines.append(f"| {name} | {cutoff} | {r['alert_rate']:.2%} | {r['precision']:.2%} | "
                     f"{r['recall']:.2%} | {r['f1']:.3f} | {r['avg_cost_per_flight']:.4f} |")
    lines.extend([
        "", "## Discriminação e calibração", "",
        f"Contra o baseline, o LightGBM calibrado apresentou diferença de "
        f"{calibrated['pr_auc']-baseline['pr_auc']:+.4f} em PR-AUC e "
        f"{calibrated['brier_score']-baseline['brier_score']:+.4f} em Brier. "
        f"Com o método escolhido ({winner}), Brier passou de {raw['brier_score']:.5f} para "
        f"{calibrated['brier_score']:.5f} e ECE de {raw['ece']:.5f} para {calibrated['ece']:.5f}. "
        "Valores menores de Brier e ECE indicam melhora.", "",
        "| Atraso | Modelo | PR-AUC | ROC-AUC | Brier | Log loss | ECE | Previsto | Observado |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in rows:
        lines.append(f"| >{r['target'].split('_')[-1]} min | {r['model_name']} | {r['pr_auc']:.4f} "
                     f"| {r['roc_auc']:.4f} | {r['brier_score']:.5f} | {r['log_loss']:.5f} "
                     f"| {r['ece']:.5f} | {r['mean_pred_prob']:.2%} | {r['actual_positive_rate']:.2%} |")
    lines.extend([
        "", "## Protocolo temporal", "",
        "O ajuste até setembro de 2023 e a validação no último trimestre definiram o C da "
        "logística, os parâmetros e as iterações do LightGBM. As bases foram reajustadas "
        "em 2022–2023. Platt sobre logit e isotônica foram ajustados no primeiro semestre "
        "de 2024. No segundo semestre, a escolha entre eles e a identidade usou Brier, "
        "com desempate por ECE. Os limiares minimizaram custo entre 0,05 e 0,80 em passos de 0,01.",
        "",
        f"Para atraso severo venceu {frozen['calibration'][T60]['winner']}. As métricas anuais de "
        "2024 são descritivas, pois incluem o semestre usado para calibrar. As métricas de seleção "
        "em H2 ficam separadas no JSON. Reajustamos o calibrador vencedor em todo 2024, salvo "
        "identidade, sem alterar os limiares. Só então foram abertas as linhas de 2025.",
        "", "## Principais fatores", "",
    ])
    if results["shap"]:
        top = results["shap"]["top_features"]
        cascade = [r["feature"] for r in top if r["feature_group"] == "C"
                   or r["feature"].startswith(("dep_hour", "dep_wave", "prior_origin_wave"))]
        climate = [r["feature"] for r in top if r["feature_group"] == "D"]
        lines.extend([
            f"Na amostra estratificada de {results['shap']['sample_size']} voos, as maiores médias "
            "de |SHAP| foram " + ", ".join(f"{r['feature']} ({r['mean_abs_shap']:.3f})"
                                         for r in top[:5]) + ".",
            "", "Entre as 15 primeiras, os indicadores de horário e propagação foram "
            + (", ".join(cascade) or "ausentes") + ". Indicadores climáticos foram "
            + (", ".join(climate) or "ausentes") + ". SHAP explica a pontuação bruta em log-odds. "
            "A importância não confirma causalidade.",
        ])
    else:
        lines.append("SHAP omitido nesta execução.")
    lines.extend([
        "", "## Estabilidade trimestral", "",
        "PSI do score comparado com 2024 sob o calibrador final. Os cortes de quantis são fixos. "
        "O JSON inclui também as cinco variáveis numéricas de maior ganho no treino.", "",
        "| Trimestre | Voos | Observado | Previsto | PR-AUC | Brier | ECE | PSI | Alerta |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for r in results["quarterly_drift"]:
        lines.append(f"| Q{r['quarter']} | {r['n_flights']} | {r['actual_rate']:.2%} | "
                     f"{r['mean_pred_prob']:.2%} | {r['pr_auc']:.4f} | {r['brier_score']:.4f} "
                     f"| {r['ece']:.4f} | {r['psi']:.4f} | {r['alert']} |")
    lines.extend(["", "A estabilidade é classificada como estável abaixo de 0,10, moderada a partir "
                  "de 0,10 e crítica a partir de 0,25. O clima histórico anterior a T−2h não tem "
                  "hora de publicação verificável. Os cenários agregados descrevem voos observados."])
    return "\n".join(lines) + "\n"


def save(results):
    cfg.REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    content = report(results)
    cfg.MODEL_METRICS.write_text(json.dumps(results, ensure_ascii=False, indent=2, allow_nan=False)
                                 + "\n", encoding="utf-8")
    cfg.MODELING_REPORT.write_text(content, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description="Modelagem temporal e política de alerta")
    parser.add_argument("--skip-shap", action="store_true")
    parser.add_argument("--skip-figures", action="store_true")
    only = parser.add_mutually_exclusive_group()
    only.add_argument("--only-figures", action="store_true")
    only.add_argument("--only-cost", action="store_true")
    args = parser.parse_args()
    if (args.only_figures or args.only_cost) and (args.skip_figures or args.skip_shap):
        parser.error("Use as opções --only isoladamente")
    directory = cfg.PHASE4_DATA_DIR
    if args.only_cost or args.only_figures:
        results = json.loads(cfg.MODEL_METRICS.read_text("utf-8"))
    else:
        from .train_evaluate import train_evaluate

        print("1/4 — Treino, calibração e avaliação temporal")
        results, bundle, test, pred, spec = train_evaluate(directory, cfg.PHASE4_MODELS_DIR)
    if not args.only_figures:
        print("2/4 — Política e sensibilidade com limiares congelados")
        results["cost_policy"] = run_cost(directory, results["protocol"])
        if not args.only_cost:
            results["shap"] = None
            if not args.skip_shap:
                # Preserva avaliação e política se a etapa opcional de SHAP falhar.
                save(results)
                from .explainability import explain

                print("3/4 — SHAP global e casos individuais")
                cutoff = results["protocol"]["thresholds"][T15][CAL]
                results["shap"] = explain(bundle, test, pred, spec, cutoff, directory)
        save(results)
    if not (args.only_cost or args.skip_figures):
        from src.visualization.make_model_figures import make_model_figures

        print("4/4 — Figuras executivas")
        make_model_figures(directory, cfg.FIGURES_DIR, results)
    print(f"Relatório em {cfg.MODELING_REPORT}")


if __name__ == "__main__":
    main()
