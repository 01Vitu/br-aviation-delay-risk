"""Contrastes bilaterais H1–H4. Proporções usam todas as chegadas válidas."""

from collections.abc import Sequence

import numpy as np
from scipy import stats
from statsmodels.stats.multitest import multipletests
from statsmodels.stats.proportion import proportion_confint

from src import config as cfg
from src.ingestion.common import DB, literal, records, write_json, write_text

CAP = 200_000
BOOTSTRAPS = 1000


def chi_square(table: Sequence) -> dict:
    counts = np.asarray(table, dtype=np.int64)
    if (len(counts) < 2 or (counts < 0).any() or not counts.sum(axis=0).all()
            or not counts.sum(axis=1).all()):
        raise ValueError(f"Contingência sem variação ou grupo vazio: {counts}")
    chi, p, df, _ = stats.chi2_contingency(counts, correction=False)
    return dict(chi2=float(chi), df=int(df), p_raw=float(p),
                cramers_v=float(np.sqrt(chi / counts.sum())), n_tested=int(counts.sum()))


def contrast(a: int, n: int, b: int, m: int) -> dict:
    """Eventos e totais do grupo de interesse, seguidos pela referência."""
    result = chi_square([[a, n-a], [b, m-b]])
    # Newcombe com limites de Wilson, inclusive quando uma taxa é zero ou um.
    left, right = a/n, b/m
    low_a, high_a = proportion_confint(a, n, method="wilson")
    low_b, high_b = proportion_confint(b, m, method="wilson")
    ci = (left - right - np.hypot(left - low_a, high_b - right),
          left - right + np.hypot(high_a - left, right - low_b))
    result.update(events=[a, b], totals=[n, m], rates=[a/n, b/m],
                  delta_pp=100*(a/n - b/m), ci95_pp=[100*float(x) for x in ci],
                  risk_ratio=(a/n)/(b/m) if b else None,
                  odds_ratio=a*(m-b)/((n-a)*b) if (n-a)*b else None)
    return result


def adjust(tests: dict) -> None:
    adjusted = multipletests([r["p_raw"] for r in tests.values()], method="holm")[1]
    for row, p in zip(tests.values(), adjusted):
        row["p_adj_holm"] = float(p)


def sample(db: DB, condition: str, rng: np.random.Generator) -> np.ndarray:
    """Amostra proporcional sem reposição por ano, com alocação cumulativa."""
    data = db.execute(f"""SELECT year, arr FROM base WHERE arr IS NOT NULL AND ({condition})
                          ORDER BY year, arr""").fetchnumpy()
    x = data["arr"]
    if len(x) <= CAP:
        return x
    _, counts = np.unique(data["year"], return_counts=True)
    bounds = np.r_[0, counts.cumsum()]
    quotas = np.diff(np.rint(bounds * CAP / len(x)).astype(int))
    return np.concatenate([rng.choice(x[a:b], size=n, replace=False)
                           for a, b, n in zip(bounds[:-1], bounds[1:], quotas)])


def mann_whitney(x: np.ndarray, y: np.ndarray, rng: np.random.Generator) -> dict:
    u, p = stats.mannwhitneyu(x, y, alternative="two-sided", method="asymptotic")
    # Frequências multinomiais reproduzem o bootstrap empírico sem matriz B x n.
    def medians(values: np.ndarray) -> np.ndarray:
        levels, freq = np.unique(values, return_counts=True)
        n = len(values)
        ranks = [(n-1)//2, n//2]
        draws = []
        for _ in range(BOOTSTRAPS):
            cumulative = rng.multinomial(n, freq/n).cumsum()
            draws.append(levels[np.searchsorted(cumulative, ranks, side="right")].mean())
        return np.array(draws)

    interval = np.quantile(medians(x) - medians(y), [0.025, 0.975])
    return dict(u=float(u), p_raw=float(p), n_tested=[len(x), len(y)],
                rank_biserial=float(2*u/(len(x)*len(y))-1),
                median_difference_min=float(np.median(x)-np.median(y)),
                ci95_min=interval.tolist())


def compare(db: DB, source: str, group: str, reference: str, limit: int = 15) -> dict:
    counts = []
    for condition in (group, reference):
        counts.extend(db.execute(f"""
            SELECT count(*) FILTER (WHERE arr > {limit}), count(arr)
            FROM {source} WHERE {condition}
        """).fetchone())
    return contrast(*counts)


def infer(db: DB) -> dict:
    rng = np.random.default_rng(cfg.RANDOM_SEED)
    tests = {}
    night, morning = "hour(scheduled_dep) BETWEEN 18 AND 21", "hour(scheduled_dep) BETWEEN 6 AND 9"
    tests["H1_rate"] = compare(db, "base", night, morning)
    tests["H1_minutes"] = mann_whitney(sample(db, night, rng), sample(db, morning, rng), rng)

    airlines = records(db, f"""
        SELECT airline_icao, count(arr) AS n, count(*) FILTER (WHERE arr > 15) AS events,
               avg((arr > 15)::INT) AS delay_15_rate, median(arr) AS median_min
        FROM base WHERE airline_icao IS NOT NULL GROUP BY airline_icao
        HAVING count(arr) >= {cfg.MIN_AIRLINE_VALID} ORDER BY airline_icao
    """)
    tests["H2_rate"] = chi_square([[r["events"], r["n"]-r["events"]] for r in airlines])
    groups = [sample(db, f"airline_icao = {literal(r['airline_icao'])}", rng) for r in airlines]
    h, p = stats.kruskal(*groups)
    sizes = [len(x) for x in groups]
    tests["H2_minutes"] = dict(h=float(h), p_raw=float(p), n_tested=sizes,
                               epsilon_squared=float(h/(sum(sizes)-1)))

    # O limiar estrito >40 de H3 é diferente da faixa descritiva >=40 por hub.
    for key, exposed, ref in (
        ("rain", "precipitation > 10", "precipitation = 0"),
        ("gust", "wind_gusts_10m > 40", "wind_gusts_10m < 25"),
        ("fog", "fog_risk_flag", "NOT fog_risk_flag"),
    ):
        tests[f"H3_{key}"] = compare(db, "weather_flights", exposed, ref)
    source = "base JOIN dim_calendar c ON c.date = scheduled_dep::DATE"
    for key, segment in (("eve", "Véspera"), ("holiday", "Feriado")):
        for limit in (15, 60):
            tests[f"H4_{key}_{limit}"] = compare(
                db, source, f"calendar_segment = {literal(segment)}",
                "calendar_segment = 'Dia útil comum'", limit)
    adjust(tests)
    return dict(seed=cfg.RANDOM_SEED, sample_cap_per_group=CAP, strata="year",
                bootstrap_replicates=BOOTSTRAPS, correction="Holm", airlines=airlines,
                dew_point_method="Magnus (17.62, 243.12 °C)", tests=tests)


def executive(data: dict) -> str:
    tests = data["tests"]

    def pvalue(key: str) -> str:
        p = tests[key]["p_adj_holm"]
        return f"p ajustado {p:.3g}" if p > 0 else "p ajustado < 10⁻³⁰⁰"

    def ratio(x: float | None) -> str:
        return "indefinida" if x is None else f"{x:.3f}"

    def comparison(key: str, label: str) -> str:
        row = tests[key]
        a, b = row["rates"]
        lo, hi = row["ci95_pp"]
        return (f"**{label}** — {a:.2%} contra {b:.2%}, diferença de {row['delta_pp']:+.2f} p.p. "
                f"(IC 95% [{lo:.2f}, {hi:.2f}]). RR {ratio(row['risk_ratio'])}, "
                f"OR {ratio(row['odds_ratio'])}, V de Cramér {row['cramers_v']:.3f}, "
                f"{pvalue(key)}.")

    mw = tests["H1_minutes"]
    lo, hi = mw["ci95_min"]
    ordered = sorted(data["airlines"], key=lambda r: r["delay_15_rate"])
    airline_rates = ", ".join(f"{r['airline_icao']} {r['delay_15_rate']:.2%}" for r in ordered)
    parts = [
        "# Pontualidade aérea no Brasil • 2022–2025",
        "As taxas de atraso usam chegadas válidas. Cada contraste apresenta o grupo de "
        "interesse antes da referência. RR é o risco relativo e OR é a razão de chances.",
        "## 1. Atrasos se acumulam à noite?",
        comparison("H1_rate", "18–21h contra 06–09h, atraso acima de 15 min"),
        f"A diferença entre medianas foi {mw['median_difference_min']:+.2f} min "
        f"(IC 95% [{lo:.2f}, {hi:.2f}]). Mann–Whitney, correlação bisserial de postos "
        f"{mw['rank_biserial']:.3f}, {pvalue('H1_minutes')}.",
        "## 2. Como variam os atrasos entre as principais companhias?",
        f"Taxas acima de 15 min, em ordem crescente — {airline_rates}. "
        f"Qui-quadrado, V de Cramér {tests['H2_rate']['cramers_v']:.3f}, {pvalue('H2_rate')}. "
        f"Kruskal–Wallis, ε² {tests['H2_minutes']['epsilon_squared']:.4f}, {pvalue('H2_minutes')}. "
        "Os testes globais não identificam quais pares diferem.",
        "## 3. Como o clima se associa a atrasos acima de 15 min nos 15 hubs?",
        comparison("H3_rain", "Chuva acima de 10 mm contra 0 mm"),
        comparison("H3_gust", "Rajadas acima de 40 contra abaixo de 25 km/h"),
        comparison("H3_fog", "Temperatura menos ponto de orvalho até 2 °C contra acima de 2 °C"),
        "O ponto de orvalho é estimado por Magnus. A proximidade entre temperatura e "
        "ponto de orvalho indica risco de neblina, sem confirmar sua ocorrência.",
        "## 4. O que muda em relação a dias úteis comuns?",
    ]
    for key, label in (("eve", "Véspera"), ("holiday", "Feriado")):
        for limit in (15, 60):
            parts.append(comparison(f"H4_{key}_{limit}", f"{label}, atraso acima de {limit} min"))
    parts.extend([
        "## Como interpretar",
        "Proporções usam a base completa. Testes contínuos usam até 200 mil voos por grupo, "
        "estratificados por ano. ICs pontuais de Newcombe para diferenças de proporções e "
        "bootstrap para medianas. Holm corrige todos os testes em conjunto. "
        "São associações observacionais. Rotas e horários diferem entre grupos e voos "
        "correlacionados podem tornar os intervalos otimistas.",
        "A pergunta 5 sobre limiar de decisão e custo operacional será respondida na Fase 4.",
    ])
    return "\n\n".join(parts) + "\n"


def run_stats(db: DB) -> None:
    data = infer(db)
    write_json(cfg.REPORTS_DIR / "phase2_stats_summary.json", data)
    write_text(cfg.REPORTS_DIR / "phase2_executive_summary.md", executive(data))
