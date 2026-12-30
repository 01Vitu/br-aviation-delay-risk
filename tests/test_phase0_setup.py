"""Gate local da Fase 0, sem rede ou arquivos de dados."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import tomllib

import pytest

from src import config as cfg
from src import contracts as rules

ROOT = Path(__file__).resolve().parents[1]


def test_setup():
    assert cfg.PROJECT_ROOT == ROOT
    for name in ("README.md", "LOG_PROJETO.md", ".gitignore", "requirements.txt"):
        assert (ROOT / name).read_text(encoding="utf-8").strip()
    exclusions = (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert {".venv/", ".env", ".streamlit/secrets.toml"}.issubset(exclusions)
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["name"] == "br-aviation-delay-risk"
    for package in ("src", "src/ingestion", "src/analytics", "src/modeling",
                    "src/visualization", "tests"):
        assert (ROOT / package / "__init__.py").is_file()


def test_directories():
    assert cfg.DATA_DIR == ROOT / "data"
    for path, relative in (
        (cfg.RAW_DIR, "data/raw"),
        (cfg.INTERIM_DIR, "data/interim"),
        (cfg.PROCESSED_DIR, "data/processed"),
        (cfg.SQL_DIR, "sql"),
        (cfg.APP_DIR, "app"),
        (cfg.MODELS_DIR, "models"),
        (cfg.FIGURES_DIR, "reports/figures"),
    ):
        assert path == ROOT / relative
        assert (path / ".gitkeep").is_file()


def test_calendar_and_splits():
    assert cfg.TIMEZONE == "America/Sao_Paulo"
    assert (cfg.START_YEAR, cfg.END_YEAR) == (2022, 2025)
    assert len(cfg.MONTHS) == 48
    assert cfg.MONTHS == tuple((2022 + i // 12, 1 + i % 12) for i in range(48))
    assert cfg.TRAIN_YEARS == (2022, 2023)
    assert cfg.VALIDATION_YEARS == (2024,)
    assert cfg.TEST_YEARS == (2025,)


def test_scope():
    assert rules.DA_SCOPE == "100% da malha doméstica regular de passageiros do Brasil"
    assert rules.CANCELLATION_KPI_LAYER == "DA"
    assert rules.DS_ORIGINS == rules.WEATHER_ORIGINS
    assert rules.DS_ORIGINS.count == cfg.TOP_N_ORIGINS == 15
    assert rules.DS_ORIGINS.years == (2022, 2023)
    assert rules.DS_ORIGINS.metric == "volume de decolagens"
    assert rules.DS_ORIGINS.order == "decrescente"


@pytest.mark.parametrize("target,limit", [(rules.PRIMARY_TARGET, 15), (rules.SECONDARY_TARGET, 60)])
def test_targets(target, limit):
    assert target.name == f"target_delay_{limit}"
    assert target.column == "delay_arr_min"
    assert target.operated_only
    assert target.threshold_min == limit
    assert not target.exceeds_threshold(limit - 1)
    assert not target.exceeds_threshold(limit)
    assert target.exceeds_threshold(limit + 1)


def test_audit_limits():
    assert (cfg.MIN_DELAY_MIN, cfg.MAX_DELAY_MIN) == (-120, 1440)
    assert all(rules.delay_in_bounds(value) for value in (-120, 0, 1440))
    assert not rules.delay_in_bounds(-121)
    assert not rules.delay_in_bounds(1441)


@pytest.mark.parametrize("name", [
    "Partida Real", "Chegada Real", "delay_dep_min", "delay_arr_min", "situacao_voo",
    "partida_real", " CHEGADA_REAL ", "Situação Voo", "target_delay_15", "target_delay_60",
])
def test_forbidden_features(name):
    with pytest.raises(ValueError, match="Features proibidas"):
        rules.validate_feature_names(["origem", name])


def test_cutoff():
    rules.validate_feature_names(["origem", "Partida Prevista"])
    assert cfg.CUTOFF_HOURS == 2
    departure = datetime.fromisoformat("2024-01-01T01:00:00-03:00")
    cutoff = datetime(2024, 1, 1, 2, tzinfo=timezone.utc)
    tick = timedelta(microseconds=1)
    assert rules.available_before_cutoff(cutoff - tick, departure)
    assert not rules.available_before_cutoff(cutoff, departure)
    assert not rules.available_before_cutoff(cutoff + tick, departure)
    with pytest.raises(ValueError, match="fuso"):
        rules.available_before_cutoff(cutoff.replace(tzinfo=None), departure)
    with pytest.raises(ValueError, match="fuso"):
        rules.available_before_cutoff(cutoff, departure.replace(tzinfo=None))
