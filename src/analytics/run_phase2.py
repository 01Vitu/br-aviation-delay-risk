"""CLI da camada nacional de análise descritiva e inferência."""

import argparse

import duckdb

from src import config as cfg
from .calendar_br import build_calendar
from .run_sql_analytics import register, run_sql_analytics, setup_analysis_views


def main() -> None:
    parser = argparse.ArgumentParser(description="Análise de pontualidade aérea, 2022–2025")
    flags = parser.add_mutually_exclusive_group()
    flags.add_argument("--skip-figures", action="store_true", help="Executar até a inferência")
    flags.add_argument("--only-stats", action="store_true", help="Recalcular H1–H4")
    flags.add_argument("--only-figures", action="store_true", help="Redesenhar os cinco PNGs")
    args = parser.parse_args()
    if not (args.only_stats or args.only_figures):
        print("1/4 — Calendário nacional")
        build_calendar()
    if not args.only_figures:
        from .stats_tests import run_stats

        with duckdb.connect() as db:
            print("2/4 — Preparação das views" if args.only_stats else "2/4 — SQL e reconciliação")
            register(db)
            if args.only_stats:
                setup_analysis_views(db)
            else:
                run_sql_analytics(db)
            print("3/4 — Inferência e resumo executivo")
            run_stats(db)
    if not (args.skip_figures or args.only_stats):
        from src.visualization.make_figures import make_figures

        print("4/4 — Figuras executivas")
        make_figures(cfg.ANALYTICS_DIR, cfg.FIGURES_DIR)
    print(f"Relatórios em {cfg.REPORTS_DIR}")


if __name__ == "__main__":
    main()
