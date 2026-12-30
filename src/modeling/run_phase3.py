"""Execute com python -u -m src.modeling.run_phase3."""

import argparse

from src import config as cfg
from .audit_features import audit_features
from .features import build_features


def main() -> None:
    parser = argparse.ArgumentParser(description="Construir e auditar as partições T−2h")
    parser.add_argument("--only-audit", action="store_true", help="Auditar os arquivos existentes")
    args = parser.parse_args()
    if not args.only_audit:
        print("Construindo a matriz T−2h e as três partições temporais")
        build_features()
    print("Conferindo os Parquets contra o VRA original")
    audit_features()
    print(f"Auditoria concluída em {cfg.REPORTS_DIR}")


if __name__ == "__main__":
    main()
