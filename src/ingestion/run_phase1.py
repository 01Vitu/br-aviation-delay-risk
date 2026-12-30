"""Execute com python -m src.ingestion.run_phase1."""

import argparse

from src import config as cfg
from .audit_quality import audit_quality
from .build_vra_parquet import build_vra_parquet
from .download_anac import download_anac
from .fetch_weather import fetch_weather
from .select_hubs import select_hubs


def main() -> None:
    parser = argparse.ArgumentParser(description="Ingestão e auditoria da Fase 1")
    parser.add_argument("--skip-download", action="store_true", help="Usar CSVs ANAC locais")
    parser.add_argument("--skip-weather", action="store_true", help="Pular coleta do clima")
    parser.add_argument("--only-audit", action="store_true", help="Auditar artefatos locais")
    parser.add_argument("--force", action="store_true", help="Renovar downloads habilitados")
    args = parser.parse_args()
    if not args.only_audit:
        if not args.skip_download:
            print("1/5 — ANAC", flush=True)
            download_anac(args.force)
        print("2/5 — VRA", flush=True)
        build_vra_parquet()
        print("3/5 — Aeródromos e hubs", flush=True)
        select_hubs()
        if not args.skip_weather:
            print("4/5 — Open-Meteo", flush=True)
            fetch_weather(args.force)
    print("5/5 — Auditoria", flush=True)
    audit_quality(include_weather=not args.skip_weather or cfg.WEATHER_FILE.exists())
    print(f"Relatórios em {cfg.REPORTS_DIR}")


if __name__ == "__main__":
    main()
