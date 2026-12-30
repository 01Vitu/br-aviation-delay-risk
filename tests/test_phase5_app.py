"""Testes sintéticos de empacotamento e gráficos. Não usam o pacote de produção."""

from pathlib import Path

import pandas as pd
import pytest

from app import charts
from app.catalog import CATALOG, MANIFEST, validate_bundle
from app.data_loader import location
from src import export_app_bundle as exporter


@pytest.fixture
def folders(tmp_path):
    processed, reports, output = tmp_path/"data"/"processed", tmp_path/"reports", tmp_path/"app"/"data"
    for key in CATALOG.values():
        path = tmp_path/key if key.startswith("reports/") else processed/key
        path.parent.mkdir(exist_ok=True, parents=True)
        if path.suffix == ".json":
            path.write_text('{"ok": true}', encoding="utf-8")
        else:
            pd.DataFrame({"sample": [1, 2]}).to_parquet(path, index=False)
    return processed, reports, output


def test_allowlist_manifest_and_corruption(folders):
    processed, _, root = folders
    for extra in ("test_2025.parquet", "predictions_val_2024.parquet", "example.joblib"):
        (processed/"modeling"/extra).write_bytes(b"forbidden")
    info = exporter.export_bundle(*folders)
    assert validate_bundle(root) == info
    assert set(info["files"]) == set(CATALOG.values())
    assert info["files"]["analytics/kpi_monthly.parquet"]["rows"] == 2
    assert info["total_bytes"] == sum(p.stat().st_size for p in root.rglob("*") if p.is_file())
    assert exporter.export_bundle(*folders)["files"] == info["files"]
    path = location("feature_schema", root)
    path.write_bytes(b"x"*path.stat().st_size)
    with pytest.raises(ValueError, match="integridade"):
        validate_bundle(root)


def test_oversize_and_unknown_files(folders, monkeypatch):
    _, _, output = folders
    monkeypatch.setattr(exporter, "LIMIT", 100)
    with pytest.raises(ValueError, match="25 MB"):
        exporter.export_bundle(*folders)
    assert not (output/MANIFEST).exists()
    output.mkdir(exist_ok=True)
    (output/"predictions_test_2025.parquet").touch()
    with pytest.raises(ValueError, match="não autorizado"):
        exporter.export_bundle(*folders)


def test_loader_closed_by_default(folders, monkeypatch):
    processed, reports, root = folders
    monkeypatch.delenv("AVIATION_LOCAL_AGGREGATES", raising=False)
    with pytest.raises(FileNotFoundError):
        location("kpi_overview", root)
    monkeypatch.setenv("AVIATION_LOCAL_AGGREGATES", "1")
    assert location("kpi_overview", root) == processed/"analytics"/"kpi_overview.parquet"
    assert location("model_metrics", root) == reports/"model_metrics.json"
    for name in ("../other", "test_2025", "train_2022_2023", "predictions_test_2025"):
        with pytest.raises(ValueError):
            location(name, root)


def test_charts():
    frame = pd.DataFrame({"date": ["B", "A"], "risk": [.2, .1]})
    assert list(charts.series(frame, "date", {"risk": "Risco"}).data[0].y) == [.1, .2]
    assert list(charts.bars(frame, "date", "risk").data[0].y) == ["A", "B"]
    assert not charts.routes(pd.DataFrame(columns=["quadrant"])).data
    bins = pd.DataFrame({"model_name": ["business_baseline"]*2, "count": [50, 0],
                         "bin_idx": [0, 1], "mean_pred": [.1, None], "fraction_pos": [.08, None]})
    assert list(charts.reliability(bins).data[1].y) == [.08]
    local = {f"{key}_{i}": i for i in range(1, 9) for key in ("feature", "value", "shap")}
    assert charts.local_contributions(local).shap.tolist() == list(range(1, 9))


def test_app_imports():
    import ast

    for file in Path("app").rglob("*.py"):
        tree = ast.parse(file.read_text("utf-8"))
        modules = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                modules.add(node.module.split(".")[0])
        assert not modules.intersection({"src", "duckdb", "sklearn", "lightgbm", "shap", "joblib"})
