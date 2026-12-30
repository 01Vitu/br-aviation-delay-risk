"""Caminhos e parâmetros oficiais do projeto."""

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
INTERIM_DIR = DATA_DIR / "interim"
PROCESSED_DIR = DATA_DIR / "processed"
SQL_DIR = PROJECT_ROOT / "sql"
APP_DIR = PROJECT_ROOT / "app"
MODELS_DIR = PROJECT_ROOT / "models"
FIGURES_DIR = PROJECT_ROOT / "reports" / "figures"

TIMEZONE = "America/Sao_Paulo"
START_YEAR = 2022
END_YEAR = 2025
MONTHS = tuple(
    (year, month)
    for year in range(START_YEAR, END_YEAR + 1)
    for month in range(1, 13)
)
TRAIN_YEARS = (2022, 2023)
VALIDATION_YEARS = (2024,)
TEST_YEARS = (2025,)

TOP_N_ORIGINS = 15
CUTOFF_HOURS = 2
MIN_DELAY_MIN = -120
MAX_DELAY_MIN = 1440

HUB_SELECTION_YEARS = TRAIN_YEARS
DOMESTIC_LINE_TYPE_CODES = ("N",)
REGULAR_DI_CODES = ("0",)
TOP_N_HUBS = TOP_N_ORIGINS
YEARS = tuple(range(START_YEAR, END_YEAR + 1))
REPORTS_DIR = FIGURES_DIR.parent
VRA_URL = "https://siros.anac.gov.br/siros/registros/diversos/vra/{year}/"
AIRPORTS_URL = (
    "https://sistemas.anac.gov.br/dadosabertos/Aerodromos/Aer%C3%B3dromos%20P%C3%BAblicos/"
    "Lista%20de%20aer%C3%B3dromos%20p%C3%BAblicos/AerodromosPublicos.csv"
)
WEATHER_URL = "https://archive-api.open-meteo.com/v1/archive"
VRA_DIR = INTERIM_DIR / "vra"
VRA_STATS = INTERIM_DIR / "vra_stats.json"
AIRPORTS_CSV = RAW_DIR / "aerodromos" / "AerodromosPublicos.csv"
AIRPORTS_FILE = PROCESSED_DIR / "dim_airports_br.parquet"
HUBS_FILE = PROCESSED_DIR / "dim_hubs_top15.parquet"
WEATHER_FILE = INTERIM_DIR / "weather_hourly_top15.parquet"
ANALYTICS_DIR = PROCESSED_DIR / "analytics"
RANDOM_SEED = 42
MIN_AIRLINE_VALID = 10_000
MIN_ROUTE_VALID = 200
MODELING_DIR = PROCESSED_DIR / "modeling"
DELAY_15_MIN = 15
DELAY_60_MIN = 60
SMOOTHING_M = 30.0
PRIOR_LAG_DAYS = 2

DEFAULT_ALERT_COST = 1.0
DEFAULT_MISSED_DELAY_COST = 5.0
DEFAULT_MITIGATION_EFFECTIVENESS = 0.60
CALIBRATION_N_BINS = 10
SHAP_SAMPLE_SIZE = 5000
PSI_N_BINS = 10
PHASE4_DATA_DIR = MODELING_DIR
PHASE4_MODELS_DIR = MODELS_DIR
MODEL_METRICS = REPORTS_DIR / "model_metrics.json"
MODELING_REPORT = REPORTS_DIR / "phase4_modeling_report.md"


def vra_csv(year: int, month: int) -> Path:
    return RAW_DIR / "vra" / str(year) / f"VRA_{year}_{month:02d}.csv"
