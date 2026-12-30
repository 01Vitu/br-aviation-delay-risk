"""Gate real. Recalcula as métricas diretamente dos Parquets."""

import json

import pytest

from src.ingestion.audit_quality import (
    JSON_REPORT, MD_REPORT, collect, gate_errors, markdown,
)

pytestmark = pytest.mark.phase1_gate


@pytest.fixture(scope="module")
def real():
    return collect()


def test_vra(real):
    assert real["file_count"] == real["raw_files_present"] == 48
    assert real["months"] == [100*y + m for y in range(2022, 2026) for m in range(1, 13)]
    assert real["duplicates_final"] == 0
    assert all(row["filtered"] - row["duplicates_removed"] == row["final_rows"]
               for row in real["annual"] if not row["outside_period"])


def test_hubs(real):
    hubs = real["hubs"]
    assert len(hubs) == len({h["icao_code"] for h in hubs}) == 15
    assert real["ranking_matches_train"]
    assert all(-35 <= h["latitude"] <= 6 and -75 <= h["longitude"] <= -32 for h in hubs)


def test_weather(real):
    hourly = real["weather"]["hourly"]
    assert {r["icao_code"] for r in hourly} == {h["icao_code"] for h in real["hubs"]}
    for row in hourly:
        assert row["hours"] == row["distinct_hours"] == 35064
        assert row["invalid_hours"] == 0
        assert row["first_hour"] == "2022-01-01 00:00:00"
        assert row["last_hour"] == "2025-12-31 23:00:00"
    assert real["weather"]["join"]["coverage"] >= 0.999


def test_reports(real):
    assert gate_errors(real) == []
    assert JSON_REPORT.is_file() and MD_REPORT.is_file()
    assert json.loads(JSON_REPORT.read_text("utf-8")) == real
    assert MD_REPORT.read_text("utf-8") == markdown(real)
