"""Gate real da Fase 3, recalculado dos arquivos publicados."""

import json

import duckdb
import pytest

from src import config as cfg
from src.contracts import validate_no_forbidden_features
from src.ingestion.common import parquet
from src.modeling.audit_features import collect, markdown
from src.modeling.features import SPLITS, TARGETS, register_inputs, schema, validate_columns

pytestmark = pytest.mark.phase3_gate


@pytest.fixture(scope="module")
def database():
    with duckdb.connect() as db:
        register_inputs(db, audit_only=True)
        yield db


@pytest.fixture(scope="module")
def audit(database):
    return collect(database, cfg.MODELING_DIR)


def test_schema_and_partitions(database):
    path = cfg.MODELING_DIR / "feature_schema.json"
    assert path.is_file() and path.stat().st_size
    contract = json.loads(path.read_text("utf-8"))
    assert contract == schema()
    assert contract["cutoff_hours"] == contract["prior_lag_days"] == 2
    validate_no_forbidden_features(contract["all_feature_columns"])
    assert database.execute("SELECT count(DISTINCT icao_code) FROM dim_hubs_top15").fetchone() == (15,)
    expected = {"train": [2022, 2023], "val": [2024], "test": [2025]}
    reference = None
    for key, (filename, _) in SPLITS.items():
        path = cfg.MODELING_DIR / filename
        assert path.is_file() and path.stat().st_size > 0
        source = parquet(path)
        fields = validate_columns(database, source)
        validate_no_forbidden_features(set(fields) - set(TARGETS))
        if reference is not None:
            assert fields == reference
        reference = fields
        years, primary, secondary = database.execute(f"""
            SELECT list(DISTINCT year ORDER BY year),
                   list(DISTINCT target_delay_15 ORDER BY target_delay_15),
                   list(DISTINCT target_delay_60 ORDER BY target_delay_60)
            FROM {source}
        """).fetchone()
        assert years == expected[key]
        assert primary == secondary == [0, 1]


def test_reconciliation(database, audit):
    expected = database.execute("""
        SELECT count(*) FROM vra
        WHERE origin_icao IN (SELECT icao_code FROM dim_hubs_top15)
          AND NOT is_cancelled AND is_valid_delay_arr AND delay_arr_min BETWEEN -120 AND 1440
          AND scheduled_dep IS NOT NULL AND scheduled_arr IS NOT NULL
    """).fetchone()[0]
    assert expected == sum(r["n"] for r in audit["splits"].values()) > 0
    assert not audit["errors"]
    assert all(value == 0 for value in audit["checks"].values())
    for r in audit["splits"].values():
        assert r["outside_hubs"] == r["invalid_targets"] == r["nonfinite_rows"] == 0
        assert 0 < r["prevalence_60"] <= r["prevalence_15"] < 1
        assert set(r["null_rates"]) == set(schema()["all_feature_columns"])
        assert all(0 <= rate <= 1 for rate in r["null_rates"].values())


def test_reports(audit):
    report = cfg.REPORTS_DIR / "phase3_feature_audit.json"
    summary = cfg.REPORTS_DIR / "phase3_feature_audit.md"
    assert report.is_file() and summary.is_file()
    assert json.loads(report.read_text("utf-8")) == audit
    assert summary.read_text("utf-8") == markdown(audit)
