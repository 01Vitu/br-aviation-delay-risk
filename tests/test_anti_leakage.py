"""O SQL de produção é executado sobre tabelas locais controladas."""

from datetime import datetime, timedelta

import duckdb
import pytest

from src.analytics.calendar_br import describe
from src.contracts import FORBIDDEN_MODEL_FEATURES, validate_no_forbidden_features
from src.ingestion.common import records
from src.modeling.audit_features import collect, markdown
from src.modeling.features import (
    GROUPS, METADATA, TARGETS, execute_features, materialize, schema,
)

DAY = timedelta(days=1)
T = datetime(2024, 3, 10, 10)


def flight(key, departure=T, *, origin="SBGR", dest="SBSP", carrier="ABC",
           dep_delay=0, arr_delay=0, duration=60, cancelled=False):
    arrival = departure + timedelta(minutes=duration)
    return (key, origin, dest, carrier, departure, arrival,
            departure + timedelta(minutes=dep_delay), arrival + timedelta(minutes=arr_delay),
            cancelled, -120 <= dep_delay <= 1440, -120 <= arr_delay <= 1440,
            dep_delay, arr_delay)


def inputs(db, flights):
    db.execute("""
        CREATE TABLE vra (
            flight_key VARCHAR, origin_icao VARCHAR, dest_icao VARCHAR, airline_icao VARCHAR,
            scheduled_dep TIMESTAMP, scheduled_arr TIMESTAMP, actual_dep TIMESTAMP, actual_arr TIMESTAMP,
            is_cancelled BOOLEAN, is_valid_delay_dep BOOLEAN, is_valid_delay_arr BOOLEAN,
            delay_dep_min DOUBLE, delay_arr_min DOUBLE
        );
        CREATE VIEW dim_hubs_top15 AS SELECT * FROM (VALUES ('SBGR'), ('SBSP')) t(icao_code);
        CREATE TABLE dim_calendar (
            date DATE, year INT, month INT, day INT, iso_dow INT, is_weekend BOOLEAN,
            is_national_holiday BOOLEAN, holiday_name VARCHAR, is_holiday_eve BOOLEAN,
            is_post_holiday BOOLEAN, is_carnaval_window BOOLEAN, is_corpus_christi BOOLEAN,
            calendar_segment VARCHAR
        );
        CREATE TABLE weather_hourly AS
        SELECT icao_code, TIMESTAMP '2024-03-10' + i * INTERVAL '1 hour' AS weather_timestamp,
               20.0::DOUBLE AS temperature_2m, 100.0 AS relative_humidity_2m,
               (i + CASE WHEN icao_code='SBSP' THEN 10 ELSE 0 END)::DOUBLE AS precipitation,
               10 AS wind_speed_10m, 41 AS wind_gusts_10m, 30 AS cloud_cover
        FROM dim_hubs_top15 CROSS JOIN range(4, 13) t(i)
    """)
    db.executemany("INSERT INTO vra VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", flights)
    days = sorted({f[4].date() for f in flights})
    db.executemany("INSERT INTO dim_calendar VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   [list(describe(day).values()) for day in days])


def matrix(flights):
    with duckdb.connect() as db:
        inputs(db, flights)
        execute_features(db)
        return {r["flight_key"]: r for r in records(db, "SELECT * FROM model_matrix")}


def test_schema():
    contract = schema()
    names = contract["all_feature_columns"]
    assert [len(g) for g in GROUPS.values()] == [22, 6, 8, 20, 11]
    assert len(names) == len(set(names)) == 67
    assert set(names).isdisjoint(METADATA + TARGETS)
    validate_no_forbidden_features(names)
    validate_no_forbidden_features(METADATA + names)
    for name in FORBIDDEN_MODEL_FEATURES:
        with pytest.raises(ValueError):
            validate_no_forbidden_features([name])


def test_actual_event_boundaries_and_weather():
    def at(clock):
        return datetime.fromisoformat("2024-03-10T" + clock)

    rows = matrix([
        flight("query"),
        flight("just_before", at("07:39:59"), dep_delay=20),
        flight("equal", at("08:00:00")),
        flight("late", at("07:30:00"), dep_delay=35),
        flight("too_old", at("04:59:59")),
        flight("lower_bound", at("05:00:00"), carrier="XYZ"),
        flight("inbound", at("06:00:00"), origin="SBZZ", dest="SBGR", arr_delay=30),
        flight("inbound_equal", at("07:00:00"), origin="SBZZ", dest="SBGR"),
    ])
    q = rows["query"]
    assert q["origin_recent_dep_count_5h_2h"] == 2
    assert q["origin_recent_dep_delay15_rate_5h_2h"] == .5
    assert q["origin_recent_dep_delay_mean_5h_2h"] == 10
    assert q["origin_airline_recent_dep_count_5h_2h"] == 1
    assert q["origin_airline_recent_dep_delay15_rate_5h_2h"] == 1
    assert q["origin_recent_arr_count_5h_2h"] == 1
    assert q["origin_recent_arr_delay15_rate_5h_2h"] == 1
    assert q["origin_recent_arr_delay_mean_5h_2h"] == 30
    assert q["origin_sched_deps_pm1h"] == q["dest_sched_arrs_pm1h"] == 0
    assert q["orig_precipitation"] == 7 and q["dest_precipitation"] == 17
    assert q["orig_precip_prev_3h_sum"] == 4 + 5 + 6
    assert q["orig_dew_point_spread"] == pytest.approx(0)
    assert q["orig_is_fog_risk"] == q["orig_is_strong_gust"] == 1
    assert q["orig_pressure_msl"] is None and q["orig_weather_code"] is None
    assert rows["equal"]["orig_fog_morning_interaction"] == 1
    assert "inbound" not in rows


def test_midnight_lag_and_smoothing():
    d = T.replace(hour=0, minute=30)
    base = [flight("query", d), flight("good", d - 2*DAY),
            flight("other", d - 2*DAY, dest="SBRJ", arr_delay=90)]
    # Atrasos de 90 min com chegadas reais em D−1 às 23h30 e D às 00h10.
    added = [flight("previous", d - timedelta(minutes=210), arr_delay=90),
             flight("current", d - timedelta(minutes=170), arr_delay=90)]
    q = matrix(base + added)["query"]
    before = matrix(base)["query"]
    assert all(q[k] == before[k] for k in GROUPS["E"])
    assert q["global_past90d_delay15_rate"] == q["global_past90d_delay60_rate"] == .5
    assert q["prior_route_90d_count"] == 1
    assert q["prior_route_90d_delay15_rate"] == pytest.approx(15/31)
    assert q["prior_origin_wave_90d_delay60_rate"] == .5


def test_calendar_windows_and_cold_start():
    rows = matrix([flight("query")] + [
        flight(str(days), T-days*DAY, arr_delay=80 if days in (2, 31, 91) else 0)
        for days in (1, 2, 31, 32, 91, 92)
    ])
    q = rows["query"]
    assert rows["92"]["global_past90d_delay15_rate"] is None
    assert q["prior_route_90d_count"] == 4
    assert q["global_past90d_delay15_rate"] == .75
    assert q["prior_origin_30d_delay15_rate"] == pytest.approx((2+30*.75)/32)


def test_own_event_and_exact_hour_weather_mutation():
    with duckdb.connect() as db:
        inputs(db, [flight("query", dest="SBGR", duration=30)])
        # Mesmo registros inconsistentes não podem contribuir para a própria janela.
        db.execute("""UPDATE vra SET actual_dep = scheduled_dep - INTERVAL '3 hours',
                       actual_arr = scheduled_dep - INTERVAL '3 hours'""")
        db.execute("""UPDATE weather_hourly SET precipitation = 999
                      WHERE weather_timestamp >= TIMESTAMP '2024-03-10 08:00:00'""")
        execute_features(db)
        q = records(db, "SELECT * FROM model_matrix")[0]
        assert all(q[name] == 0 for name in GROUPS["B"])
        for name in GROUPS["C"]:
            if "count" in name:
                assert q[name] == 0
            else:
                assert q[name] is None
        assert q["orig_precipitation"] == q["dest_precipitation"] == 7


def test_population_and_scheduled_traffic():
    rows = matrix([
        flight("query", arr_delay=15),
        flight("cancel", T-timedelta(hours=1), cancelled=True),
        flight("outlier", T+timedelta(hours=1), arr_delay=1441, carrier="XYZ"),
        flight("early", T+DAY, arr_delay=-121),
        flight("other", T, origin="SBZZ", dest="SBGR", duration=30),
        flight("dest_dep", T+timedelta(hours=1), origin="SBSP", dest="SBZZ",
               arr_delay=60, duration=721),
        flight("low", T+2*DAY, arr_delay=-120),
        flight("high", T+3*DAY, arr_delay=1440),
    ])
    assert set(rows) == {"query", "dest_dep", "low", "high"}
    q = rows["query"]
    assert [q[k] for k in GROUPS["B"]] == [2, 1, 3, 1, 2, 1]
    assert q["target_delay_15"] == 0
    assert rows["dest_dep"]["target_delay_15"] == 1
    assert rows["dest_dep"]["target_delay_60"] == 0
    assert rows["high"]["target_delay_60"] == 1
    assert rows["dest_dep"]["scheduled_flight_duration_min"] is None
    assert rows["dest_dep"]["dest_has_weather"] == 0
    assert rows["dest_dep"]["dest_precipitation"] is None


def test_future_mutations_and_published_partitions(tmp_path):
    dates = [datetime(y, m, 1, h) for y in range(2022, 2026)
             for m in range(1, 13) for h in (6, 10)]
    baseline = None
    for first_changed in (2026, 2025, 2024):
        flights = [flight(str(i), d, dep_delay=300 if d.year >= first_changed else 0,
                          arr_delay=500 if d.year >= first_changed else 0)
                   for i, d in enumerate(dates)]
        with duckdb.connect() as db:
            inputs(db, flights)
            folder = tmp_path / str(first_changed)
            materialize(db, folder)
            data = collect(db, folder)
            assert not data["errors"] and "Verificações atendidas" in markdown(data)
            assert data["funnel"]["split_rows"] == len(dates)
            fields = ", ".join(schema()["all_feature_columns"])
            current = db.execute(f"SELECT {fields} FROM model_matrix ORDER BY scheduled_dep").fetchall()
            if baseline is None:
                baseline = current
            else:
                n = sum(d.year < first_changed for d in dates)
                assert current[:n] == baseline[:n]
                assert current[n:] != baseline[n:]
