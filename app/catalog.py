"""Contrato de distribuição compartilhado pelo exportador e pelo painel."""

import hashlib
import json
from pathlib import Path

VERSION = "1.0.0"
LIMIT = 25_000_000
MANIFEST = "bundle_manifest.json"
ANALYTICS = """
kpi_overview kpi_monthly kpi_by_airline kpi_by_origin kpi_by_route
cascade_by_hour cascade_by_wave cascade_top15_hubs kpi_by_calendar_segment
weather_impact_overall weather_impact_by_hub weather_join_audit
routes_chronic_vs_unstable dim_calendar_br
""".split()
MODELING = """
model_comparison calibration_curves error_by_hub_2025 error_by_airline_2025
drift_quarterly_2025 simulator_scenarios cost_policy_grid shap_global_importance
shap_local_examples
""".split()
REPORTS = "data_quality_report phase2_stats_summary phase3_feature_audit model_metrics".split()
CATALOG = {
    "dim_hubs_top15": "dim_hubs_top15.parquet",
    **{name: f"analytics/{name}.parquet" for name in ANALYTICS},
    **{name: f"modeling/{name}.parquet" for name in MODELING},
    "feature_schema": "modeling/feature_schema.json",
    **{name: f"reports/{name}.json" for name in REPORTS},
}


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_inventory(root: Path) -> None:
    allowed = set(CATALOG.values()) | {MANIFEST}
    placeholders = {f"{folder}/.gitkeep" for folder in ("analytics", "modeling", "reports")}
    if root.is_symlink():
        raise ValueError("Diretório do pacote não pode ser um link")
    for path in root.rglob("*"):
        key = path.relative_to(root).as_posix()
        if path.is_symlink() or not path.resolve().is_relative_to(root.resolve()):
            raise ValueError(f"Link externo ou simbólico no pacote — {key}")
        if path.is_dir() and key in ("analytics", "modeling", "reports"):
            continue
        if key in placeholders and path.is_file() and not path.stat().st_size:
            continue
        if key not in allowed or not path.is_file():
            raise ValueError(f"Arquivo não autorizado no pacote — {key}")


def validate_bundle(root: Path) -> dict:
    check_inventory(root)
    manifest = root / MANIFEST
    info = json.loads(manifest.read_text("utf-8"))
    files = info["files"]
    if (info["version"] != VERSION or set(files) != set(CATALOG.values())
            or not info["created_utc"]):
        raise ValueError("Manifesto incompatível com a versão do painel")
    total = manifest.stat().st_size
    for key, entry in files.items():
        path = root / key
        size = path.stat().st_size
        total += size
        if total >= LIMIT or not size or size != entry["bytes"] or digest(path) != entry["sha256"]:
            raise ValueError(f"Tamanho ou integridade inválida — {key}")
        if key.endswith(".parquet") and entry["rows"] <= 0:
            raise ValueError(f"Tabela vazia — {key}")
    if total != info["total_bytes"] or info["total_mb"] != total / 1_000_000:
        raise ValueError("Tamanho total divergente")
    return info
