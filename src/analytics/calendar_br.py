"""Calendário operacional nacional, em datas civis brasileiras."""

from datetime import date, timedelta

import duckdb

from src import config as cfg
from src.ingestion.common import export

DAY = timedelta(days=1)
FIXED = {
    (1, 1): "Confraternização Universal", (4, 21): "Tiradentes",
    (5, 1): "Dia do Trabalho", (9, 7): "Independência",
    (10, 12): "Nossa Sra. Aparecida", (11, 2): "Finados",
    (11, 15): "Proclamação da República", (12, 25): "Natal",
}


def easter(year: int) -> date:
    """Computus gregoriano de Meeus/Butcher."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19*a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2*e + 2*i - h - k) % 7
    m = (a + 11*h + 22*l) // 451
    month, offset = divmod(h + l - 7*m + 114, 31)
    return date(year, month, offset + 1)


def holiday(day: date) -> str | None:
    if day == easter(day.year) - 2*DAY:
        return "Sexta-feira Santa"
    if day.year >= 2024 and (day.month, day.day) == (11, 20):
        return "Consciência Negra"
    return FIXED.get((day.month, day.day))


def describe(day: date) -> dict:
    delta = (day - easter(day.year)).days
    name = holiday(day)
    eve = holiday(day + DAY) is not None
    post = holiday(day - DAY) is not None
    weekend = day.isoweekday() >= 6
    carnival, corpus = delta in (-48, -47), delta == 60
    labels = [(name, "Feriado"), (carnival, "Carnaval"), (corpus, "Corpus Christi"),
              (eve, "Véspera"), (post, "Pós-feriado"), (weekend, "Fim de semana")]
    return dict(date=day, year=day.year, month=day.month, day=day.day,
                iso_dow=day.isoweekday(), is_weekend=weekend, is_national_holiday=bool(name),
                holiday_name=name, is_holiday_eve=eve, is_post_holiday=post,
                is_carnaval_window=carnival, is_corpus_christi=corpus,
                calendar_segment=next((label for flag, label in labels if flag), "Dia útil comum"))


def build_calendar() -> None:
    start, stop = date(cfg.START_YEAR, 1, 1), date(cfg.END_YEAR + 1, 1, 1)
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE days (
            date DATE, year INT, month INT, day INT, iso_dow INT, is_weekend BOOLEAN,
            is_national_holiday BOOLEAN, holiday_name VARCHAR, is_holiday_eve BOOLEAN,
            is_post_holiday BOOLEAN, is_carnaval_window BOOLEAN, is_corpus_christi BOOLEAN,
            calendar_segment VARCHAR)""")
        db.executemany("INSERT INTO days VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       [list(describe(start + n*DAY).values()) for n in range((stop-start).days)])
        export(db, "SELECT * FROM days ORDER BY date", cfg.ANALYTICS_DIR / "dim_calendar_br.parquet")
